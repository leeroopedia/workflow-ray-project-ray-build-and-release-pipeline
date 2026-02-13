"""Docker image build stage.

Constructs Docker images in two layers: a base-deps image with all Python
dependencies, and a ray image that installs the pre-built wheel. Supports
both CPU and GPU (CUDA) variants.

Mirrors the logic from Ray's ``build-docker.sh``.
"""

import logging
import os
from pathlib import Path
from typing import Dict, List, Optional

from src.utils.config import DockerConfig
from src.utils.shell import run

logger = logging.getLogger(__name__)


class DockerBuilder:
    """Builds Docker images for Ray distribution.

    Produces two image layers:
    - **base-deps**: OS + Python dependencies from the compiled lockfile.
    - **ray**: Full Ray installation on top of base-deps.

    Both layers have CPU and GPU variants.

    Args:
        config: Docker build configuration.
        source_dir: Root directory of the Ray source checkout.
    """

    def __init__(self, config: DockerConfig, source_dir: Path):
        self.config = config
        self.source_dir = source_dir

    def build(
        self,
        gpu: bool = False,
        no_cache: bool = False,
        python_version: Optional[str] = None,
        base_image_override: Optional[str] = None,
    ) -> Dict[str, str]:
        """Build Docker images for Ray.

        Args:
            gpu: If True, build GPU-enabled images with CUDA support.
            no_cache: If True, disable Docker layer caching.
            python_version: Python version for the image (default from config).
            base_image_override: Override for the base OS image.

        Returns:
            Dictionary mapping image role to image tag (e.g.,
            ``{"base_deps": "rayproject/base-deps:dev"}``).
        """
        py_ver = python_version or self.config.python_version
        base_image = base_image_override or self._select_base_image(gpu)
        gpu_suffix = "-gpu" if gpu else ""

        logger.info(
            "Building Docker images (gpu=%s, python=%s, base=%s)",
            gpu, py_ver, base_image,
        )

        env = {"DOCKER_BUILDKIT": "1"} if self.config.buildkit else {}
        built_images = {}

        # Build base-deps image
        base_deps_tag = self._build_base_deps(
            base_image=base_image,
            python_version=py_ver,
            gpu_suffix=gpu_suffix,
            no_cache=no_cache,
            env=env,
        )
        built_images["base_deps"] = base_deps_tag

        # Build ray image
        ray_tag = self._build_ray(
            base_deps_tag=base_deps_tag,
            python_version=py_ver,
            gpu_suffix=gpu_suffix,
            no_cache=no_cache,
            env=env,
        )
        built_images["ray"] = ray_tag

        logger.info("Docker build complete: %s", built_images)
        return built_images

    def _select_base_image(self, gpu: bool) -> str:
        """Select the appropriate base image for CPU or GPU builds.

        Args:
            gpu: Whether to select the GPU base image.

        Returns:
            Base image name string.
        """
        if gpu:
            return self.config.base_image_gpu
        return self.config.base_image_cpu

    def _build_base_deps(
        self,
        base_image: str,
        python_version: str,
        gpu_suffix: str,
        no_cache: bool,
        env: Dict[str, str],
    ) -> str:
        """Build the base-deps Docker image.

        This image installs all Python dependencies from the compiled
        lockfile onto the base OS image.

        Args:
            base_image: Base OS image to build from.
            python_version: Python version to install.
            gpu_suffix: Suffix for GPU image tags (e.g., ``-gpu``).
            no_cache: Whether to disable Docker caching.
            env: Additional environment variables for the build.

        Returns:
            Full image tag for the built base-deps image.
        """
        image_spec = self.config.images.get("base_deps")
        tag = f"{image_spec.name}:{image_spec.tag}{gpu_suffix}" if image_spec else f"rayproject/base-deps:dev{gpu_suffix}"

        logger.info("Building base-deps image: %s", tag)

        dockerfile = self.source_dir / "docker" / "base-deps" / "Dockerfile"
        if not dockerfile.exists():
            logger.warning("Dockerfile not found at %s, using default context", dockerfile)
            dockerfile = None

        cmd = ["docker", "build"]
        if no_cache:
            cmd.append("--no-cache")

        cmd.extend([
            "--build-arg", f"BASE_IMAGE={base_image}",
            "--build-arg", f"PYTHON_VERSION={python_version}",
            "-t", tag,
        ])

        if dockerfile:
            cmd.extend(["-f", str(dockerfile)])

        cmd.append(str(self.source_dir))

        run(cmd, env=env)
        return tag

    def _build_ray(
        self,
        base_deps_tag: str,
        python_version: str,
        gpu_suffix: str,
        no_cache: bool,
        env: Dict[str, str],
    ) -> str:
        """Build the ray Docker image.

        Installs the pre-built Ray wheel onto the base-deps image.

        Args:
            base_deps_tag: Tag of the base-deps image to build from.
            python_version: Python version for wheel selection.
            gpu_suffix: Suffix for GPU image tags.
            no_cache: Whether to disable Docker caching.
            env: Additional environment variables for the build.

        Returns:
            Full image tag for the built ray image.
        """
        image_spec = self.config.images.get("ray")
        tag = f"{image_spec.name}:{image_spec.tag}{gpu_suffix}" if image_spec else f"rayproject/ray:dev{gpu_suffix}"

        logger.info("Building ray image: %s", tag)

        dockerfile = self.source_dir / "docker" / "ray" / "Dockerfile"
        wheel_url = f"{self.config.wheel_url_base}/ray-latest-cp{python_version.replace('.', '')}-cp{python_version.replace('.', '')}-manylinux2014_x86_64.whl"

        cmd = ["docker", "build"]
        if no_cache:
            cmd.append("--no-cache")

        cmd.extend([
            "--build-arg", f"BASE_IMAGE={base_deps_tag}",
            "--build-arg", f"WHEEL_URL={wheel_url}",
            "-t", tag,
        ])

        if dockerfile and dockerfile.exists():
            cmd.extend(["-f", str(dockerfile)])

        cmd.append(str(self.source_dir))

        run(cmd, env=env)
        return tag

    def get_image_shas(self, images: Dict[str, str]) -> Dict[str, str]:
        """Get the SHA digests of built Docker images.

        Args:
            images: Dictionary mapping role to image tag.

        Returns:
            Dictionary mapping role to image SHA digest.
        """
        shas = {}
        for role, tag in images.items():
            result = run(
                ["docker", "inspect", "--format={{.Id}}", tag],
                capture_output=True,
            )
            shas[role] = result.stdout.strip()
        return shas
