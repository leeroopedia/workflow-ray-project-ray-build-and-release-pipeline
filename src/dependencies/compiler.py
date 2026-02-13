"""Dependency compilation stage.

Resolves and pins all Python dependencies using pip-tools, producing a
single fully-pinned lockfile (requirements_compiled.txt). This ensures
reproducible builds across all environments and platforms.

Mirrors the logic from Ray's ``ci/ci.sh:compile_pip_dependencies()``.
"""

import logging
import platform
import re
import shutil
from pathlib import Path
from typing import List, Optional

from src.utils.config import DependencyConfig
from src.utils.shell import CommandError, run

logger = logging.getLogger(__name__)


class DependencyCompiler:
    """Compiles Python dependency specifications into a pinned lockfile.

    This stage processes multiple requirements files (test, cloud, ML,
    Docker, tune) and generates a fully pinned lockfile via pip-compile.

    Args:
        config: Dependency compilation configuration.
        source_dir: Root directory of the Ray source checkout.
    """

    def __init__(self, config: DependencyConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir

    def compile(self, output_path: Optional[Path] = None) -> Path:
        """Run the full dependency compilation pipeline.

        Args:
            output_path: Override for the output lockfile path.
                Defaults to config.output_lockfile relative to source_dir.

        Returns:
            Path to the generated lockfile.

        Raises:
            RuntimeError: If compilation fails or is skipped (e.g., aarch64).
        """
        if platform.machine() == "aarch64":
            logger.warning(
                "Dependency compilation is not supported on aarch64. "
                "Use a pre-compiled lockfile instead."
            )
            raise RuntimeError("pip-compile is unavailable on aarch64")

        output = output_path or (self.source_dir / self.config.output_lockfile)
        logger.info("Compiling dependencies to %s", output)

        self._install_tooling()
        self._install_build_prerequisites()

        req_files = self._collect_requirements_files()
        if not req_files:
            raise RuntimeError("No requirements files found to compile")

        self._run_pip_compile(req_files, output)
        self._postprocess_lockfile(output)

        logger.info("Dependency compilation complete: %s", output)
        return output

    def _install_tooling(self) -> None:
        """Install pip-tools and wheel at the required versions."""
        logger.info("Installing pip-tools==%s", self.config.pip_tools_version)
        run(
            [
                "pip", "install", "--quiet",
                f"pip-tools=={self.config.pip_tools_version}",
                f"wheel=={self.config.wheel_version}",
            ]
        )

    def _install_build_prerequisites(self) -> None:
        """Install numpy and torch ahead of compilation for resolution context.

        pip-compile needs these installed so it can resolve their transitive
        dependencies correctly.
        """
        logger.info("Installing build prerequisites (numpy)")
        run(["pip", "install", "--quiet", "numpy"])

    def _collect_requirements_files(self) -> List[Path]:
        """Resolve configured requirement file paths to actual files.

        Returns:
            List of existing requirement file paths.
        """
        found = []
        for rel_path in self.config.requirements_files:
            full_path = self.source_dir / rel_path
            if full_path.exists():
                found.append(full_path)
                logger.debug("Found requirements file: %s", full_path)
            else:
                logger.warning("Requirements file not found: %s", full_path)
        return found

    def _run_pip_compile(self, req_files: List[Path], output: Path) -> None:
        """Execute pip-compile to produce the pinned lockfile.

        Args:
            req_files: Input requirement files to compile.
            output: Output lockfile path.
        """
        output.parent.mkdir(parents=True, exist_ok=True)

        cmd = ["pip-compile", "--quiet", "--resolver=backtracking"]

        for pkg in self.config.unsafe_packages:
            cmd.extend(["--unsafe-package", pkg])

        cmd.extend(["-o", str(output)])
        cmd.extend(str(f) for f in req_files)

        logger.info("Running pip-compile with %d input files", len(req_files))
        run(cmd, cwd=self.source_dir)

    def _postprocess_lockfile(self, lockfile: Path) -> None:
        """Clean up the compiled lockfile.

        Removes local install references and strips device-specific
        suffixes from torch packages (e.g., ``+cpu``, ``+pt20cpu``).

        Args:
            lockfile: Path to the compiled lockfile to process in-place.
        """
        logger.info("Post-processing lockfile: %s", lockfile)
        content = lockfile.read_text()

        # Remove lines with file:// references (local installs)
        lines = content.splitlines()
        cleaned = [line for line in lines if "file://" not in line]

        # Strip device-specific suffixes from torch packages
        text = "\n".join(cleaned)
        for suffix in self.config.strip_suffixes:
            escaped = re.escape(suffix)
            text = re.sub(escaped, "", text)

        lockfile.write_text(text + "\n")
        logger.info(
            "Post-processing complete: %d lines -> %d lines",
            len(lines),
            len(text.splitlines()),
        )
