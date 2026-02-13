"""Release validation test stage.

Executes the comprehensive release test suite against built artifacts,
with intelligent retry logic for infrastructure failures and random
backoff between attempts.

Mirrors the logic from Ray's ``release/run_release_test.sh``.
"""

import logging
import os
import random
import shutil
import subprocess
import time
from enum import Enum
from pathlib import Path
from typing import List, Optional, Tuple

from src.utils.config import ReleaseTestConfig
from src.utils.shell import CommandError, run, setup_signal_forwarding

logger = logging.getLogger(__name__)


class ExitReason(Enum):
    """Classification of test exit codes."""

    SUCCESS = "success"
    RUNTIME_ERROR = "runtime_error"
    INFRA_ERROR = "infra_error"
    INFRA_TIMEOUT = "infra_timeout"
    COMMAND_TIMEOUT = "command_timeout"
    COMMAND_ERROR = "command_error"
    UNKNOWN = "unknown"


def classify_exit_code(code: int, exit_code_map: dict) -> ExitReason:
    """Classify a test exit code into a reason category.

    Args:
        code: The process exit code.
        exit_code_map: Mapping from reason name to list of exit codes.

    Returns:
        The classified exit reason.
    """
    for reason_name, codes in exit_code_map.items():
        if code in codes:
            try:
                return ExitReason(reason_name)
            except ValueError:
                return ExitReason.UNKNOWN
    return ExitReason.UNKNOWN


def is_retryable(reason: ExitReason) -> bool:
    """Check whether a given exit reason warrants a retry.

    Only infrastructure timeouts are retried, following the same policy
    as Ray's release test runner.

    Args:
        reason: The classified exit reason.

    Returns:
        True if the test should be retried.
    """
    return reason == ExitReason.INFRA_TIMEOUT


class ReleaseValidator:
    """Runs release validation tests with retry logic.

    Installs the built wheel, runs the test script, and implements
    intelligent retry with random backoff for transient infrastructure
    failures.

    Args:
        config: Release test configuration.
        source_dir: Root directory of the Ray source checkout.
    """

    def __init__(self, config: ReleaseTestConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir
        self.results_dir = Path(config.results_dir)

    def run_tests(
        self,
        test_name: Optional[str] = None,
        wheel_commit: Optional[str] = None,
    ) -> Tuple[int, ExitReason]:
        """Execute release validation tests with retry logic.

        Args:
            test_name: Specific test to run from release_tests.yaml.
                If None, runs the default test suite.
            wheel_commit: Expected commit SHA of the wheel being tested.
                Used for commit verification.

        Returns:
            Tuple of (final exit code, exit reason classification).
        """
        self.results_dir.mkdir(parents=True, exist_ok=True)

        if wheel_commit:
            self._verify_wheel_commit(wheel_commit)

        start_time = time.time()
        attempts: List[Tuple[int, ExitReason]] = []

        for attempt in range(1, self.config.max_retries + 2):  # +2 for initial + retries
            logger.info("Test attempt %d/%d", attempt, self.config.max_retries + 1)

            exit_code = self._execute_test(test_name)
            reason = classify_exit_code(exit_code, self.config.exit_codes)
            attempts.append((exit_code, reason))

            logger.info(
                "Attempt %d result: exit_code=%d, reason=%s",
                attempt, exit_code, reason.value,
            )

            if reason == ExitReason.SUCCESS:
                logger.info("Test passed on attempt %d", attempt)
                self._collect_artifacts()
                return exit_code, reason

            if not is_retryable(reason):
                logger.error(
                    "Non-retryable failure (exit %d, reason=%s)",
                    exit_code, reason.value,
                )
                self._collect_artifacts()
                return exit_code, reason

            # Check time limit before retrying
            elapsed = time.time() - start_time
            if elapsed >= self.config.time_limit_for_retry:
                logger.warning(
                    "Time limit exceeded (%.0fs >= %ds), not retrying",
                    elapsed, self.config.time_limit_for_retry,
                )
                self._collect_artifacts()
                return exit_code, reason

            if attempt <= self.config.max_retries:
                sleep_time = self._calculate_sleep_time()
                logger.info("Sleeping %d minutes before retry...", sleep_time // 60)
                time.sleep(sleep_time)

        # All retries exhausted
        final_code, final_reason = attempts[-1]
        logger.error(
            "All attempts exhausted. Final: exit_code=%d, reason=%s",
            final_code, final_reason.value,
        )

        # Exit with Buildkite retry code if the last failure was retryable
        if is_retryable(final_reason):
            logger.info(
                "Exiting with Buildkite retry code %d for UI retry",
                self.config.buildkite_retry_code,
            )
            self._collect_artifacts()
            return self.config.buildkite_retry_code, final_reason

        self._collect_artifacts()
        return final_code, final_reason

    def _verify_wheel_commit(self, expected_commit: str) -> None:
        """Verify that the installed wheel matches the expected commit.

        Args:
            expected_commit: Expected commit SHA.
        """
        logger.info("Verifying wheel commit: %s", expected_commit)
        # In a real implementation, this would import ray and check ray.__commit__
        env_commit = os.environ.get("RAY_COMMIT_OF_WHEEL", "")
        if env_commit and env_commit != expected_commit:
            logger.warning(
                "Wheel commit mismatch: expected=%s, got=%s",
                expected_commit, env_commit,
            )

    def _execute_test(self, test_name: Optional[str] = None) -> int:
        """Execute the release test script.

        Args:
            test_name: Specific test name to run.

        Returns:
            Process exit code.
        """
        cmd_parts = self.config.test_script.split()
        if test_name:
            cmd_parts.extend(["--test-name", test_name])

        logger.info("Executing: %s", " ".join(cmd_parts))

        try:
            proc = subprocess.Popen(
                cmd_parts,
                cwd=self.source_dir,
            )
            setup_signal_forwarding(proc.pid)
            exit_code = proc.wait()
        except Exception as e:
            logger.error("Test execution failed: %s", e)
            exit_code = 1

        return exit_code

    def _calculate_sleep_time(self) -> int:
        """Calculate random sleep time between retry attempts.

        Returns:
            Sleep duration in seconds.
        """
        override = os.environ.get("OVERRIDE_SLEEP_TIME")
        if override:
            return int(override)

        min_seconds = self.config.retry_sleep_min_minutes * 60
        max_seconds = self.config.retry_sleep_max_minutes * 60
        return random.randint(min_seconds, max_seconds)

    def _collect_artifacts(self) -> None:
        """Copy test artifacts to the results directory."""
        artifact_source = Path("/tmp/ray_release_test_artifacts")
        if not artifact_source.exists():
            logger.debug("No test artifacts to collect")
            return

        logger.info("Collecting test artifacts to %s", self.results_dir)
        for item in artifact_source.iterdir():
            dest = self.results_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)
