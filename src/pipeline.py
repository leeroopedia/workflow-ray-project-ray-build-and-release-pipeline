"""Pipeline orchestrator.

Coordinates the six stages of the Ray build and release pipeline:
1. Compile Dependencies
2. Build Python Wheels
3. Build Java JARs
4. Build Docker Images
5. Run Release Validation Tests
6. Publish Release Artifacts

Stages can be run individually or as a full end-to-end pipeline.
"""

import logging
import os
import sys
from dataclasses import dataclass, field
from enum import Enum, auto
from pathlib import Path
from typing import Dict, List, Optional

from src.dependencies.compiler import DependencyCompiler
from src.docker.builder import DockerBuilder
from src.jars.builder import JarBuilder
from src.publishing.publisher import Publisher
from src.release.validator import ExitReason, ReleaseValidator
from src.utils.config import PipelineConfig, load_config
from src.wheels.builder import WheelBuilder

logger = logging.getLogger(__name__)


class Stage(Enum):
    """Pipeline stages in execution order."""

    COMPILE_DEPS = auto()
    BUILD_WHEELS = auto()
    BUILD_JARS = auto()
    BUILD_DOCKER = auto()
    RELEASE_TESTS = auto()
    PUBLISH = auto()


@dataclass
class PipelineResult:
    """Result of a full or partial pipeline run."""

    stages_run: List[Stage] = field(default_factory=list)
    stages_passed: List[Stage] = field(default_factory=list)
    stages_failed: List[Stage] = field(default_factory=list)
    artifacts: Dict[str, list] = field(default_factory=dict)

    @property
    def success(self) -> bool:
        """Whether all executed stages passed."""
        return len(self.stages_failed) == 0


class Pipeline:
    """Orchestrates the Ray build and release pipeline.

    Each stage is implemented as a separate module and can be run
    independently or as part of the full pipeline. Stage outputs
    (wheel paths, JAR paths, image tags) are passed forward to
    downstream stages automatically.

    Args:
        config: Pipeline configuration.
        source_dir: Root of the Ray source checkout.
    """

    def __init__(self, config: PipelineConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir

        # Initialize stage implementations
        self.dep_compiler = DependencyCompiler(config.dependencies, source_dir)
        self.wheel_builder = WheelBuilder(config.wheels, source_dir)
        self.jar_builder = JarBuilder(config.jars, source_dir)
        self.docker_builder = DockerBuilder(config.docker, source_dir)
        self.release_validator = ReleaseValidator(config.release_tests, source_dir)
        self.publisher = Publisher(config.publishing, source_dir)

    def run(
        self,
        stages: Optional[List[Stage]] = None,
        python_version: Optional[str] = None,
        target_platform: Optional[str] = None,
        gpu: bool = False,
        skip_bazel: bool = False,
    ) -> PipelineResult:
        """Execute the pipeline stages.

        Args:
            stages: Specific stages to run. If None, runs all stages
                in order.
            python_version: Python version to target for wheel builds.
            target_platform: Platform to target (auto-detected if None).
            gpu: Whether to build GPU Docker images.
            skip_bazel: Whether to skip Bazel compilation.

        Returns:
            PipelineResult with details of each stage outcome.
        """
        stages = stages or list(Stage)
        result = PipelineResult()

        logger.info(
            "Starting pipeline: %s (%d stages)",
            self.config.name,
            len(stages),
        )

        wheel_paths: List[Path] = []
        jar_paths: List[Path] = []
        docker_images: Dict[str, str] = {}

        for stage in stages:
            logger.info("=" * 60)
            logger.info("Stage: %s", stage.name)
            logger.info("=" * 60)
            result.stages_run.append(stage)

            try:
                if stage == Stage.COMPILE_DEPS:
                    lockfile = self.dep_compiler.compile()
                    result.artifacts["lockfile"] = [str(lockfile)]

                elif stage == Stage.BUILD_WHEELS:
                    wheel_paths = self.wheel_builder.build(
                        python_version=python_version,
                        target_platform=target_platform,
                        skip_bazel=skip_bazel,
                    )
                    result.artifacts["wheels"] = [str(p) for p in wheel_paths]

                elif stage == Stage.BUILD_JARS:
                    jar_platform = "multiplatform" if not target_platform else target_platform.split("_")[0]
                    jar_paths = self.jar_builder.build(target_platform=jar_platform)
                    result.artifacts["jars"] = [str(p) for p in jar_paths]

                elif stage == Stage.BUILD_DOCKER:
                    docker_images = self.docker_builder.build(gpu=gpu)
                    result.artifacts["docker_images"] = list(docker_images.values())

                elif stage == Stage.RELEASE_TESTS:
                    exit_code, reason = self.release_validator.run_tests()
                    if reason != ExitReason.SUCCESS:
                        raise RuntimeError(
                            f"Release tests failed: exit_code={exit_code}, "
                            f"reason={reason.value}"
                        )

                elif stage == Stage.PUBLISH:
                    branch = os.environ.get("TRAVIS_BRANCH", os.environ.get("BUILDKITE_BRANCH", ""))
                    is_pr = os.environ.get("TRAVIS_PULL_REQUEST", "false") != "false"
                    publish_results = self.publisher.publish_all(
                        branch=branch,
                        is_pull_request=is_pr,
                        jar_paths=jar_paths,
                        wheel_paths=wheel_paths,
                        docker_images=docker_images,
                    )
                    result.artifacts["publish"] = [
                        f"{k}: {'ok' if v else 'failed'}"
                        for k, v in publish_results.items()
                    ]

                result.stages_passed.append(stage)
                logger.info("Stage %s: PASSED", stage.name)

            except Exception as e:
                result.stages_failed.append(stage)
                logger.error("Stage %s: FAILED - %s", stage.name, e)
                # Stop pipeline on failure
                break

        if result.success:
            logger.info("Pipeline completed successfully (%d stages)", len(result.stages_run))
        else:
            logger.error(
                "Pipeline failed at stage(s): %s",
                [s.name for s in result.stages_failed],
            )

        return result
