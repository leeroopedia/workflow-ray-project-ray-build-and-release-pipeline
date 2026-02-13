#!/usr/bin/env python3
"""Build Python wheel packages for Ray.

Standalone entry point for the wheel build stage. Builds wheels for one
or all configured Python versions on the current or specified platform.

Usage:
    # Build for all Python versions on the current platform
    python scripts/build_wheels.py --source-dir /path/to/ray

    # Build for a specific version
    python scripts/build_wheels.py --source-dir /path/to/ray --python-version 3.12

    # Build without Bazel (use pre-built binaries)
    python scripts/build_wheels.py --source-dir /path/to/ray --skip-bazel
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.utils.config import load_config
from src.wheels.builder import WheelBuilder

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


def main() -> None:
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
        help="Path to pipeline configuration YAML.",
    )
    parser.add_argument(
        "--python-version",
        type=str,
        default=None,
        help="Python version to build for (e.g., 3.12). Omit for all versions.",
    )
    parser.add_argument(
        "--platform",
        type=str,
        default=None,
        choices=["linux_x86_64", "linux_aarch64", "macos_arm64", "windows_x86_64"],
        help="Target platform (auto-detected if omitted).",
    )
    parser.add_argument(
        "--skip-bazel",
        action="store_true",
        help="Skip Bazel build (use pre-built native binaries).",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    builder = WheelBuilder(config.wheels, args.source_dir)

    logger.info("Building wheels from %s", args.source_dir)
    wheels = builder.build(
        python_version=args.python_version,
        target_platform=args.platform,
        skip_bazel=args.skip_bazel,
    )

    print(f"\nBuilt {len(wheels)} wheel(s):")
    for whl in wheels:
        print(f"  {whl}")


if __name__ == "__main__":
    main()
