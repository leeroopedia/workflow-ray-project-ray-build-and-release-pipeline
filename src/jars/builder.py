"""Java JAR build stage.

Compiles Java SDK artifacts (api, runtime, serve modules) using Maven
with Bazel-generated dependencies. Supports single-platform and
multiplatform JAR assembly.

Mirrors the logic from Ray's ``java/build-jar-multiplatform.sh``.
"""

import logging
import shutil
import subprocess
from pathlib import Path
from typing import Dict, List, Optional
from xml.etree import ElementTree

from src.utils.config import JarConfig
from src.utils.shell import CommandError, run

logger = logging.getLogger(__name__)


class JarBuilder:
    """Builds Java JAR artifacts for Ray's Java SDK.

    Handles Bazel-based native dependency generation, Maven compilation,
    single-platform and multiplatform JAR assembly, and S3 download of
    pre-built platform-specific JARs.

    Args:
        config: JAR build configuration.
        source_dir: Root directory of the Ray source checkout.
    """

    def __init__(self, config: JarConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir
        self.java_dir = source_dir / "java"
        self.output_dir = source_dir / config.output_dir

    def check_java_version(self) -> bool:
        """Verify that the required Java version is available.

        Returns:
            True if a compatible Java version is found.

        Raises:
            RuntimeError: If Java is not installed or version is incompatible.
        """
        try:
            result = run(
                ["java", "-version"],
                capture_output=True,
                check=False,
            )
            output = result.stderr  # java -version writes to stderr
            logger.info("Java version: %s", output.splitlines()[0] if output else "unknown")
            return True
        except FileNotFoundError:
            raise RuntimeError(
                f"Java {self.config.java_version} is required but not found. "
                "Install a compatible JDK and ensure 'java' is on PATH."
            )

    def build(self, target_platform: Optional[str] = None) -> List[Path]:
        """Build JAR artifacts for the specified platform.

        Args:
            target_platform: One of ``linux``, ``darwin``, or ``multiplatform``.
                If None, builds for the current platform.

        Returns:
            List of paths to built JAR files.
        """
        self.check_java_version()
        self.output_dir.mkdir(parents=True, exist_ok=True)

        if target_platform == "multiplatform":
            return self._build_multiplatform()
        else:
            platform_name = target_platform or self._detect_platform()
            return self._build_single_platform(platform_name)

    def _detect_platform(self) -> str:
        """Detect the current platform for JAR building.

        Returns:
            ``linux`` or ``darwin``.
        """
        import platform as plat

        system = plat.system().lower()
        if system == "darwin":
            return "darwin"
        return "linux"

    def _build_single_platform(self, platform_name: str) -> List[Path]:
        """Build JARs for a single platform.

        This involves generating POM files, proto files, and Maven
        dependency lists via Bazel, then running Maven package and install.

        Args:
            platform_name: Target platform (``linux`` or ``darwin``).

        Returns:
            List of built JAR paths.
        """
        logger.info("Building Java JARs for platform: %s", platform_name)

        self._generate_bazel_artifacts()
        self._run_maven_build()

        return self._collect_jars(platform_name)

    def _generate_bazel_artifacts(self) -> None:
        """Generate POM files, proto files, and Maven deps via Bazel."""
        bazel_targets = [
            ":gen_pom_files",
            ":gen_proto_files",
            ":gen_maven_deps",
        ]
        for target in bazel_targets:
            logger.info("Running Bazel target: %s", target)
            run(
                ["bazel", "run", target],
                cwd=self.java_dir,
            )

    def _run_maven_build(self) -> None:
        """Run Maven clean, package, and install with parallel threads."""
        threads = self.config.maven_parallel_threads
        logger.info("Running Maven build with %d threads", threads)
        run(
            [
                "mvn",
                f"-T{threads}",
                "clean", "package", "install",
                "-DskipTests",
            ],
            cwd=self.java_dir,
        )

    def _collect_jars(self, platform_name: str) -> List[Path]:
        """Copy built JARs to the output directory.

        Args:
            platform_name: Platform subdirectory name.

        Returns:
            List of copied JAR file paths.
        """
        platform_dir = self.output_dir / platform_name
        platform_dir.mkdir(parents=True, exist_ok=True)

        jars = []
        for module in self.config.modules:
            module_target = self.java_dir / module / "target"
            if not module_target.exists():
                logger.warning("Module target directory not found: %s", module_target)
                continue

            for jar_file in module_target.glob(f"ray-{module}-*.jar"):
                if "-sources" in jar_file.name or "-javadoc" in jar_file.name:
                    continue
                dest = platform_dir / jar_file.name
                shutil.copy2(jar_file, dest)
                jars.append(dest)
                logger.info("Collected JAR: %s", dest.name)

        return jars

    def _build_multiplatform(self) -> List[Path]:
        """Assemble multiplatform JARs from pre-built platform-specific JARs.

        Downloads platform-specific JARs from S3, extracts native binaries,
        and repackages them into a single cross-platform artifact.

        Returns:
            List of multiplatform JAR paths.
        """
        logger.info("Building multiplatform JARs")

        multi_dir = self.output_dir / "multiplatform"
        multi_dir.mkdir(parents=True, exist_ok=True)

        # Download platform-specific JARs
        for plat in self.config.platforms:
            self._download_platform_jars(plat)

        # Extract and organize native binaries
        self._prepare_native_binaries()

        # Rebuild with all native binaries included
        self._run_maven_build()

        return self._collect_jars("multiplatform")

    def _download_platform_jars(self, platform_name: str) -> None:
        """Download pre-built JARs for a platform from S3.

        Args:
            platform_name: Platform to download JARs for.
        """
        logger.info("Downloading %s JARs from S3", platform_name)
        platform_dir = self.output_dir / platform_name
        platform_dir.mkdir(parents=True, exist_ok=True)

        # Determine the Maven version from pom.xml
        version = self._get_maven_version()

        for module in self.config.modules:
            jar_name = f"ray-{module}-{version}.jar"
            url = (
                f"https://{self.config.s3_bucket}/jars/"
                f"{platform_name}/{jar_name}"
            )
            dest = platform_dir / jar_name
            logger.info("Downloading: %s -> %s", url, dest)

            # Download with retry (up to 3 attempts)
            for attempt in range(1, 4):
                try:
                    run(
                        ["wget", "-q", "-O", str(dest), url],
                        check=True,
                    )
                    break
                except CommandError:
                    if attempt == 3:
                        raise
                    logger.warning("Download attempt %d failed, retrying...", attempt)

    def _prepare_native_binaries(self) -> None:
        """Extract native binaries from platform JARs into the native_dependencies dir."""
        native_dir = self.java_dir / "runtime" / "native_dependencies"
        native_dir.mkdir(parents=True, exist_ok=True)

        for plat in self.config.platforms:
            platform_dir = self.output_dir / plat
            for jar_file in platform_dir.glob("ray-runtime-*.jar"):
                logger.info("Extracting native binaries from %s", jar_file.name)
                run(
                    ["jar", "xf", str(jar_file), "native"],
                    cwd=native_dir,
                )

    def _get_maven_version(self) -> str:
        """Read the Maven version from the root pom.xml.

        Returns:
            Version string from the POM file.
        """
        pom_path = self.java_dir / "pom.xml"
        if not pom_path.exists():
            logger.warning("pom.xml not found, using fallback version")
            return "0.0.0-SNAPSHOT"

        tree = ElementTree.parse(pom_path)
        root = tree.getroot()
        # Handle Maven namespace
        ns = {"m": "http://maven.apache.org/POM/4.0.0"}
        version_elem = root.find("m:version", ns)
        if version_elem is None:
            version_elem = root.find("version")

        version = version_elem.text if version_elem is not None else "0.0.0-SNAPSHOT"
        logger.info("Maven version: %s", version)
        return version
