"""Shell command execution utilities.

Provides a thin wrapper around subprocess for running shell commands with
logging, timeout handling, and signal propagation — the core operations
needed by every pipeline stage.
"""

import logging
import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


class CommandError(Exception):
    """Raised when a shell command exits with a non-zero status."""

    def __init__(self, command: str, returncode: int, stderr: str = ""):
        self.command = command
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(
            f"Command failed (exit {returncode}): {command}"
            + (f"\nstderr: {stderr}" if stderr else "")
        )


def run(
    command: List[str],
    *,
    cwd: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
    timeout: Optional[int] = None,
    check: bool = True,
    capture_output: bool = False,
) -> subprocess.CompletedProcess:
    """Execute a shell command with logging and error handling.

    Args:
        command: Command and arguments as a list of strings.
        cwd: Working directory for the command.
        env: Environment variables (merged with current environment).
        timeout: Timeout in seconds.
        check: If True, raise CommandError on non-zero exit.
        capture_output: If True, capture stdout and stderr.

    Returns:
        CompletedProcess instance with return code and optional output.

    Raises:
        CommandError: If check=True and the command exits non-zero.
        subprocess.TimeoutExpired: If the command exceeds the timeout.
    """
    cmd_str = " ".join(command)
    logger.info("Running: %s", cmd_str)
    if cwd:
        logger.debug("  cwd: %s", cwd)

    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)

    try:
        result = subprocess.run(
            command,
            cwd=cwd,
            env=merged_env,
            timeout=timeout,
            capture_output=capture_output,
            text=True,
        )
    except subprocess.TimeoutExpired:
        logger.error("Command timed out after %ds: %s", timeout, cmd_str)
        raise

    if check and result.returncode != 0:
        stderr = result.stderr if capture_output else ""
        raise CommandError(cmd_str, result.returncode, stderr)

    logger.debug("Command completed (exit %d): %s", result.returncode, cmd_str)
    return result


def run_shell(
    script: str,
    *,
    cwd: Optional[Path] = None,
    env: Optional[Dict[str, str]] = None,
    timeout: Optional[int] = None,
    check: bool = True,
) -> subprocess.CompletedProcess:
    """Execute a shell script string via bash.

    Args:
        script: Shell script content to execute.
        cwd: Working directory.
        env: Environment variables (merged with current environment).
        timeout: Timeout in seconds.
        check: If True, raise CommandError on non-zero exit.

    Returns:
        CompletedProcess instance.
    """
    logger.info("Running shell script (%d chars)", len(script))
    logger.debug("Script:\n%s", script)

    merged_env = os.environ.copy()
    if env:
        merged_env.update(env)

    try:
        result = subprocess.run(
            ["bash", "-e", "-o", "pipefail", "-c", script],
            cwd=cwd,
            env=merged_env,
            timeout=timeout,
            text=True,
        )
    except subprocess.TimeoutExpired:
        logger.error("Shell script timed out after %ds", timeout)
        raise

    if check and result.returncode != 0:
        raise CommandError(f"bash -c '{script[:80]}...'", result.returncode)

    return result


def setup_signal_forwarding(child_pid: int) -> None:
    """Forward SIGTERM and SIGINT to a child process.

    Used by the release test runner to ensure clean shutdown of test
    processes when the pipeline receives termination signals.

    Args:
        child_pid: PID of the child process to forward signals to.
    """

    def handler(signum: int, frame: object) -> None:
        sig_name = signal.Signals(signum).name
        logger.warning("Received %s, forwarding to child PID %d", sig_name, child_pid)
        try:
            os.kill(child_pid, signum)
        except ProcessLookupError:
            logger.debug("Child process %d already exited", child_pid)

    signal.signal(signal.SIGTERM, handler)
    signal.signal(signal.SIGINT, handler)
