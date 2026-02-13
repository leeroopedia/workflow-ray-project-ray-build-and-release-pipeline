#!/usr/bin/env python3
"""Run the Ray Build and Release Pipeline.

Main entry point for executing the full pipeline or individual stages.

Usage:
    # Run the full pipeline
    python scripts/run_pipeline.py --source-dir /path/to/ray

    # Run specific stages
    python scripts/run_pipeline.py --source-dir /path/to/ray --stages compile_deps build_wheels

    # Build wheels for a specific Python version and platform
    python scripts/run_pipeline.py --source-dir /path/to/ray \\
        --stages build_wheels \\
        --python-version 3.12 \\
        --platform linux_x86_64

    # Run with GPU Docker images
    python scripts/run_pipeline.py --source-dir /path/to/ray \\
        --stages build_docker \\
        --gpu

    # Use a custom config file
    python scripts/run_pipeline.py --source-dir /path/to/ray \\
        --config config/pipeline_config.yaml
"""

import argparse
import logging
import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.pipeline import Pipeline, PipelineResult, Stage
from src.utils.config import load_config

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

STAGE_MAP = {
    "compile_deps": Stage.COMPILE_DEPS,
    "build_wheels": Stage.BUILD_WHEELS,
    "build_jars": Stage.BUILD_JARS,
    "build_docker": Stage.BUILD_DOCKER,
    "release_tests": Stage.RELEASE_TESTS,
    "publish": Stage.PUBLISH,
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--source-dir",
        type=Path,
        required=True,
        help="Root directory of the Ray source checkout.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to pipeline configuration YAML (default: config/pipeline_config.yaml).",
    )
    parser.add_argument(
        "--stages",
        nargs="+",
        choices=list(STAGE_MAP.keys()),
        default=None,
        help="Specific stages to run (default: all stages in order).",
    )
    parser.add_argument(
        "--python-version",
        type=str,
        default=None,
        help="Python version for wheel builds (e.g., 3.12).",
    )
    parser.add_argument(
        "--platform",
        type=str,
        default=None,
        choices=["linux_x86_64", "linux_aarch64", "macos_arm64", "windows_x86_64"],
        help="Target platform (auto-detected if not specified).",
    )
    parser.add_argument(
        "--gpu",
        action="store_true",
        help="Build GPU-enabled Docker images with CUDA support.",
    )
    parser.add_argument(
        "--skip-bazel",
        action="store_true",
        help="Skip Bazel compilation (use pre-built native binaries).",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug-level logging.",
    )
    return parser.parse_args()


def print_result(result: PipelineResult) -> None:
    """Print a summary of the pipeline result."""
    print("\n" + "=" * 60)
    print("Pipeline Result Summary")
    print("=" * 60)

    for stage in result.stages_run:
        if stage in result.stages_passed:
            status = "PASSED"
        elif stage in result.stages_failed:
            status = "FAILED"
        else:
            status = "UNKNOWN"
        print(f"  {stage.name:<20} {status}")

    if result.artifacts:
        print("\nArtifacts:")
        for artifact_type, items in result.artifacts.items():
            print(f"  {artifact_type}:")
            for item in items:
                print(f"    - {item}")

    print(f"\nOverall: {'SUCCESS' if result.success else 'FAILURE'}")
    print("=" * 60)


def main() -> None:
    args = parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    if not args.source_dir.is_dir():
        logger.error("Source directory does not exist: %s", args.source_dir)
        sys.exit(1)

    config = load_config(args.config)
    pipeline = Pipeline(config, args.source_dir)

    stages = None
    if args.stages:
        stages = [STAGE_MAP[s] for s in args.stages]

    logger.info("Starting Ray Build and Release Pipeline")
    logger.info("Source directory: %s", args.source_dir)

    result = pipeline.run(
        stages=stages,
        python_version=args.python_version,
        target_platform=args.platform,
        gpu=args.gpu,
        skip_bazel=args.skip_bazel,
    )

    print_result(result)
    sys.exit(0 if result.success else 1)


if __name__ == "__main__":
    main()
