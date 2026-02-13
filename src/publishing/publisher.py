"""Artifact publishing stage.

Deploys validated artifacts to their respective package repositories:
- Python wheels to PyPI
- Java JARs to Maven Central via OSSRH
- Docker images to Docker Hub

Publishing is gated to the master branch and occurs only after all
validation tests pass.

Mirrors the logic from Ray's ``java/build-jar-multiplatform.sh:deploy_jars()``.
"""

import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

from src.utils.config import PublishingConfig
from src.utils.shell import CommandError, run

logger = logging.getLogger(__name__)


class Publisher:
    """Publishes release artifacts to package repositories.

    Handles Maven deployment to OSSRH/Maven Central, Docker Hub image
    pushing, and PyPI wheel upload orchestration.

    Args:
        config: Publishing configuration.
        source_dir: Root directory of the Ray source checkout.
    """

    def __init__(self, config: PublishingConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir

    def publish_all(
        self,
        branch: str,
        is_pull_request: bool = False,
        jar_paths: Optional[List[Path]] = None,
        wheel_paths: Optional[List[Path]] = None,
        docker_images: Optional[Dict[str, str]] = None,
    ) -> Dict[str, bool]:
        """Publish all artifact types, subject to branch gating.

        Args:
            branch: Current git branch name.
            is_pull_request: Whether this is a PR build.
            jar_paths: Paths to JAR files to publish.
            wheel_paths: Paths to wheel files to publish.
            docker_images: Docker image tags to push.

        Returns:
            Dictionary mapping artifact type to success status.
        """
        results = {}

        if not self._should_publish(branch, is_pull_request):
            logger.info(
                "Skipping publish: branch=%s, is_pr=%s (gate=%s)",
                branch, is_pull_request, self.config.branch_gate,
            )
            return {"maven": False, "pypi": False, "docker": False}

        if self.config.maven_enabled and jar_paths:
            results["maven"] = self.publish_jars()

        if self.config.pypi_enabled and wheel_paths:
            results["pypi"] = self.publish_wheels(wheel_paths)

        if self.config.docker_hub_enabled and docker_images:
            results["docker"] = self.publish_docker(docker_images)

        return results

    def _should_publish(self, branch: str, is_pull_request: bool) -> bool:
        """Check whether publishing should proceed.

        Args:
            branch: Current git branch.
            is_pull_request: Whether this is a PR build.

        Returns:
            True if publishing is allowed.
        """
        if is_pull_request:
            logger.info("Skipping publish for pull request build")
            return False

        if branch != self.config.branch_gate:
            logger.info(
                "Skipping publish: branch '%s' != gate '%s'",
                branch, self.config.branch_gate,
            )
            return False

        return True

    def publish_jars(self) -> bool:
        """Deploy Java JARs to Maven Central via OSSRH.

        Writes Maven settings.xml with OSSRH credentials from environment
        variables, then runs ``mvn deploy`` with the release profile.

        Returns:
            True if deployment succeeds.
        """
        logger.info("Publishing Java JARs to Maven Central")

        username = os.environ.get("OSSRH_TOKEN_USERNAME")
        password = os.environ.get("OSSRH_TOKEN_PASSWORD")

        if not username or not password:
            logger.error(
                "OSSRH credentials not found. Set OSSRH_TOKEN_USERNAME "
                "and OSSRH_TOKEN_PASSWORD environment variables."
            )
            return False

        self._write_maven_settings(username, password)

        java_dir = self.source_dir / "java"
        try:
            cmd = [
                "mvn",
                f"-T{16}",
                "install", "deploy",
                f"-P{self.config.maven_release_profile}",
                "-DskipTests",
            ]

            if not self.config.maven_gpg_signing:
                cmd.append("-Dgpg.skip=true")

            run(cmd, cwd=java_dir)
            logger.info("Maven deployment complete")
            return True
        except CommandError as e:
            logger.error("Maven deployment failed: %s", e)
            return False

    def _write_maven_settings(self, username: str, password: str) -> None:
        """Write Maven settings.xml with OSSRH credentials.

        Args:
            username: OSSRH username/token.
            password: OSSRH password/token.
        """
        settings_dir = Path.home() / ".m2"
        settings_dir.mkdir(parents=True, exist_ok=True)
        settings_file = settings_dir / "settings.xml"

        settings_xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<settings xmlns="http://maven.apache.org/SETTINGS/1.0.0"
          xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
          xsi:schemaLocation="http://maven.apache.org/SETTINGS/1.0.0
                              http://maven.apache.org/xsd/settings-1.0.0.xsd">
  <servers>
    <server>
      <id>{self.config.maven_repository}</id>
      <username>{username}</username>
      <password>{password}</password>
    </server>
  </servers>
</settings>
"""
        settings_file.write_text(settings_xml)
        logger.info("Wrote Maven settings to %s", settings_file)

    def publish_wheels(self, wheel_paths: List[Path]) -> bool:
        """Upload Python wheels to PyPI.

        Args:
            wheel_paths: Paths to wheel files to upload.

        Returns:
            True if upload succeeds.
        """
        logger.info("Publishing %d wheel(s) to PyPI", len(wheel_paths))

        try:
            run(
                ["twine", "upload", "--skip-existing"]
                + [str(p) for p in wheel_paths],
            )
            logger.info("PyPI upload complete")
            return True
        except CommandError as e:
            logger.error("PyPI upload failed: %s", e)
            return False

    def publish_docker(self, images: Dict[str, str]) -> bool:
        """Push Docker images to Docker Hub.

        Args:
            images: Dictionary mapping role to image tag.

        Returns:
            True if all pushes succeed.
        """
        logger.info("Publishing Docker images to Docker Hub")
        all_ok = True

        for role, tag in images.items():
            try:
                run(["docker", "push", tag])
                logger.info("Pushed: %s", tag)
            except CommandError as e:
                logger.error("Docker push failed for %s: %s", tag, e)
                all_ok = False

        return all_ok
