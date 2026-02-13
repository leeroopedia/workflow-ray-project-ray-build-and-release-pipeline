"""Python wheel build stage.

Produces platform-specific Python wheel packages for Ray. Supports
manylinux2014 (x86_64, aarch64), macOS (arm64), and Windows (x86_64)
targets.

Mirrors the logic from Ray's ``build-wheel.sh``, ``python/build-wheel-macos.sh``,
``python/build-wheel-manylinux2014.sh``, and ``python/build-wheel-windows.sh``.
"""

import logging
import os
import platform
import shutil
from pathlib import Path
from typing import List, Optional

from src.utils.config import WheelConfig
from src.utils.shell import run, run_shell

logger = logging.getLogger(__name__)


def detect_platform() -> str:
    """Detect the current build platform.

    Returns:
        Platform identifier string: ``linux_x86_64``, ``linux_aarch64``,
        ``macos_arm64``, or ``windows_x86_64``.

    Raises:
        RuntimeError: If the platform is not recognized.
    """
    system = platform.system().lower()
    machine = platform.machine().lower()

    if system == "linux":
        if machine in ("x86_64", "amd64"):
            return "linux_x86_64"
        elif machine == "aarch64":
            return "linux_aarch64"
    elif system == "darwin":
        return "macos_arm64"
    elif system == "windows":
        return "windows_x86_64"

    raise RuntimeError(f"Unsupported platform: {system}-{machine}")


class WheelBuilder:
    """Builds Python wheel packages for Ray.

    Handles the complete wheel build lifecycle: environment setup, version
    stamping, Bazel-based compilation, wheel packaging, and output collection.

    Args:
        config: Wheel build configuration.
        source_dir: Root directory of the Ray source checkout.
    """

    def __init__(self, config: WheelConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir
        self.output_dir = source_dir / config.output_dir

    def build(
        self,
        python_version: Optional[str] = None,
        target_platform: Optional[str] = None,
        skip_bazel: bool = False,
    ) -> List[Path]:
        """Build wheel packages for the specified Python version and platform.

        Args:
            python_version: Python version to build for (e.g., ``3.12``).
                If None, builds for all configured versions.
            target_platform: Platform to build for (e.g., ``linux_x86_64``).
                If None, auto-detected from the current system.
            skip_bazel: If True, skip the Bazel compilation step
                (assumes native binaries are already built).

        Returns:
            List of paths to built wheel files.
        """
        target_platform = target_platform or detect_platform()
        versions = [python_version] if python_version else self.config.python_versions

        logger.info(
            "Building wheels for platform=%s, versions=%s",
            target_platform,
            versions,
        )

        self.output_dir.mkdir(parents=True, exist_ok=True)
        built_wheels: List[Path] = []

        for version in versions:
            logger.info("Building wheel for Python %s on %s", version, target_platform)
            wheels = self._build_single(version, target_platform, skip_bazel)
            built_wheels.extend(wheels)

        logger.info("Built %d wheel(s) total", len(built_wheels))
        return built_wheels

    def _build_single(
        self,
        python_version: str,
        target_platform: str,
        skip_bazel: bool,
    ) -> List[Path]:
        """Build wheels for a single Python version.

        Args:
            python_version: Python version string.
            target_platform: Target platform identifier.
            skip_bazel: Whether to skip Bazel compilation.

        Returns:
            List of built wheel paths.
        """
        wheels = []

        self._stamp_version()
        self._install_build_deps(python_version)

        if not skip_bazel:
            self._run_bazel_build(target_platform)

        # Build the main ray wheel
        ray_wheel = self._build_wheel(python_version, cpp=False)
        if ray_wheel:
            wheels.append(ray_wheel)

        # Build the ray-cpp wheel if configured
        if self.config.build_cpp_wheel:
            cpp_wheel = self._build_wheel(python_version, cpp=True)
            if cpp_wheel:
                wheels.append(cpp_wheel)

        return wheels

    def _stamp_version(self) -> None:
        """Write the current git commit SHA into ray/_version.py.

        The commit SHA is used to identify the exact source that built
        a given wheel, enabling version verification during testing.
        """
        commit = os.environ.get(
            "BUILDKITE_COMMIT",
            os.environ.get("TRAVIS_COMMIT", ""),
        )

        if not commit:
            result = run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.source_dir,
                capture_output=True,
            )
            commit = result.stdout.strip()

        if not commit:
            logger.warning("Could not determine git commit SHA for version stamp")
            return

        version_file = self.source_dir / "python" / "ray" / "_version.py"
        if version_file.exists():
            content = version_file.read_text()
            # Replace the commit placeholder with the actual SHA
            updated = content.replace("{{RAY_COMMIT_SHA}}", commit[:8])
            version_file.write_text(updated)
            logger.info("Stamped version file with commit %s", commit[:8])

    def _install_build_deps(self, python_version: str) -> None:
        """Install Python build dependencies for wheel compilation.

        Args:
            python_version: Python version for compatibility checking.
        """
        logger.info("Installing build dependencies for Python %s", python_version)
        run(
            [
                "pip", "install", "--quiet",
                f"setuptools=={self.config.setuptools_version}",
                f"cython=={self.config.cython_version}",
                "wheel",
            ]
        )

    def _run_bazel_build(self, target_platform: str) -> None:
        """Run the Bazel build to compile Ray's native components.

        Args:
            target_platform: Platform identifier for Bazel configuration.
        """
        logger.info("Running Bazel build for platform %s", target_platform)
        run(
            ["bazel", "build", "//:gen_ray_pkg"],
            cwd=self.source_dir,
        )

    def _build_wheel(self, python_version: str, cpp: bool = False) -> Optional[Path]:
        """Build a single wheel package.

        Args:
            python_version: Target Python version.
            cpp: If True, build the ray-cpp wheel instead of the main ray wheel.

        Returns:
            Path to the built wheel, or None on failure.
        """
        pkg_name = "ray-cpp" if cpp else "ray"
        logger.info("Building %s wheel for Python %s", pkg_name, python_version)

        env = {}
        if cpp:
            env["RAY_INSTALL_CPP"] = "1"

        dist_dir = self.source_dir / "python" / "dist"
        dist_dir.mkdir(parents=True, exist_ok=True)

        try:
            run(
                [
                    "pip", "wheel",
                    "-v" if not cpp else "-q",
                    "-w", str(dist_dir),
                    ".",
                    "--no-deps",
                ],
                cwd=self.source_dir / "python",
                env=env,
            )
        except Exception as e:
            logger.error("Failed to build %s wheel: %s", pkg_name, e)
            return None

        # Find the built wheel
        prefix = "ray_cpp-" if cpp else "ray-"
        for whl in sorted(dist_dir.glob(f"{prefix}*.whl"), reverse=True):
            dest = self.output_dir / whl.name
            shutil.copy2(whl, dest)
            logger.info("Built wheel: %s", dest.name)
            return dest

        logger.warning("No %s wheel found in %s", pkg_name, dist_dir)
        return None
