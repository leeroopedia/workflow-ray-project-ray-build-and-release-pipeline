#!/usr/bin/env python3
"""Build Docker images for Ray.

Standalone entry point for the Docker image build stage. Produces
base-deps and ray images with optional GPU support.

Usage:
    # Build CPU images
    python scripts/build_docker.py --source-dir /path/to/ray

    # Build GPU images
    python scripts/build_docker.py --source-dir /path/to/ray --gpu

    # Build without cache
    python scripts/build_docker.py --source-dir /path/to/ray --no-cache
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.docker.builder import DockerBuilder
from src.utils.config import load_config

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
        "--gpu",
        action="store_true",
        help="Build GPU-enabled images with CUDA support.",
    )
    parser.add_argument(
        "--no-cache",
        action="store_true",
        help="Disable Docker layer caching.",
    )
    parser.add_argument(
        "--python-version",
        type=str,
        default=None,
        help="Python version for the image (default from config).",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    builder = DockerBuilder(config.docker, args.source_dir)

    logger.info("Building Docker images from %s", args.source_dir)
    images = builder.build(
        gpu=args.gpu,
        no_cache=args.no_cache,
        python_version=args.python_version,
    )

    print("\nBuilt images:")
    for role, tag in images.items():
        print(f"  {role}: {tag}")


if __name__ == "__main__":
    main()
