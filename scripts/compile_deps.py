#!/usr/bin/env python3
"""Compile Python dependencies into a pinned lockfile.

Standalone entry point for the dependency compilation stage. Useful for
regenerating the lockfile without running the full pipeline.

Usage:
    python scripts/compile_deps.py --source-dir /path/to/ray
    python scripts/compile_deps.py --source-dir /path/to/ray --output /tmp/lockfile.txt
"""

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.dependencies.compiler import DependencyCompiler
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
        "--output",
        type=Path,
        default=None,
        help="Output path for the compiled lockfile (overrides config).",
    )
    args = parser.parse_args()

    config = load_config(args.config)
    compiler = DependencyCompiler(config.dependencies, args.source_dir)

    logger.info("Compiling dependencies from %s", args.source_dir)
    lockfile = compiler.compile(output_path=args.output)
    logger.info("Lockfile written to: %s", lockfile)


if __name__ == "__main__":
    main()
