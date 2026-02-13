"""Configuration loader for the build and release pipeline.

Reads pipeline_config.yaml and provides typed access to all configuration
sections used by the pipeline stages.
"""

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config"
DEFAULT_CONFIG = CONFIG_DIR / "pipeline_config.yaml"


@dataclass
class DependencyConfig:
    """Configuration for the dependency compilation stage."""

    pip_tools_version: str = "7.4.1"
    wheel_version: str = "0.45.1"
    requirements_files: List[str] = field(default_factory=lambda: ["python/requirements.txt"])
    output_lockfile: str = "python/requirements_compiled.txt"
    unsafe_packages: List[str] = field(default_factory=lambda: ["ray", "pip", "setuptools"])
    strip_suffixes: List[str] = field(default_factory=lambda: ["+cpu", "+pt20cpu"])


@dataclass
class WheelPlatform:
    """Platform-specific wheel build configuration."""

    tag: str
    builder: str


@dataclass
class WheelConfig:
    """Configuration for the Python wheel build stage."""

    python_versions: List[str] = field(default_factory=lambda: ["3.10", "3.11", "3.12", "3.13"])
    cython_version: str = "3.0.12"
    setuptools_version: str = "80.9.0"
    platforms: Dict[str, WheelPlatform] = field(default_factory=dict)
    output_dir: str = ".whl"
    build_cpp_wheel: bool = True


@dataclass
class JarConfig:
    """Configuration for the Java JAR build stage."""

    java_version: str = "1.8"
    maven_parallel_threads: int = 16
    modules: List[str] = field(default_factory=lambda: ["api", "runtime", "serve"])
    platforms: List[str] = field(default_factory=lambda: ["linux", "darwin"])
    s3_bucket: str = "ray-wheels.s3-us-west-2.amazonaws.com"
    output_dir: str = ".jar"


@dataclass
class DockerImageSpec:
    """Specification for a single Docker image."""

    name: str
    tag: str = "dev"


@dataclass
class DockerConfig:
    """Configuration for the Docker image build stage."""

    buildkit: bool = True
    base_image_cpu: str = "ubuntu:22.04"
    base_image_gpu: str = "nvidia/cuda:12.8.1-cudnn-devel-ubuntu22.04"
    python_version: str = "3.10"
    wheel_url_base: str = "https://s3-us-west-2.amazonaws.com/ray-wheels/latest"
    images: Dict[str, DockerImageSpec] = field(default_factory=dict)


@dataclass
class ReleaseTestConfig:
    """Configuration for the release validation test stage."""

    test_script: str = "python ray_release/scripts/run_release_test.py"
    test_definitions: str = "release/release_tests.yaml"
    results_dir: str = "/tmp/artifacts"
    max_retries: int = 1
    retry_sleep_min_minutes: int = 30
    retry_sleep_max_minutes: int = 90
    time_limit_for_retry: int = 10800
    exit_codes: Dict[str, List[int]] = field(default_factory=dict)
    buildkite_retry_code: int = 79


@dataclass
class PublishingConfig:
    """Configuration for the artifact publishing stage."""

    branch_gate: str = "master"
    pypi_enabled: bool = True
    maven_enabled: bool = True
    maven_repository: str = "ossrh"
    maven_release_profile: str = "release"
    maven_gpg_signing: bool = False
    docker_hub_enabled: bool = True


@dataclass
class PipelineConfig:
    """Top-level pipeline configuration."""

    name: str = "Ray Build and Release Pipeline"
    version: str = "1.0.0"
    dependencies: DependencyConfig = field(default_factory=DependencyConfig)
    wheels: WheelConfig = field(default_factory=WheelConfig)
    jars: JarConfig = field(default_factory=JarConfig)
    docker: DockerConfig = field(default_factory=DockerConfig)
    release_tests: ReleaseTestConfig = field(default_factory=ReleaseTestConfig)
    publishing: PublishingConfig = field(default_factory=PublishingConfig)


def _parse_wheel_platforms(raw: Dict[str, Any]) -> Dict[str, WheelPlatform]:
    """Parse platform dictionaries into WheelPlatform objects."""
    result = {}
    for name, spec in raw.items():
        result[name] = WheelPlatform(tag=spec["tag"], builder=spec["builder"])
    return result


def _parse_docker_images(raw: Dict[str, Any]) -> Dict[str, DockerImageSpec]:
    """Parse Docker image dictionaries into DockerImageSpec objects."""
    result = {}
    for name, spec in raw.items():
        result[name] = DockerImageSpec(name=spec["name"], tag=spec.get("tag", "dev"))
    return result


def load_config(config_path: Optional[Path] = None) -> PipelineConfig:
    """Load and parse the pipeline configuration file.

    Args:
        config_path: Path to the YAML configuration file.
            Defaults to config/pipeline_config.yaml.

    Returns:
        Parsed PipelineConfig instance.

    Raises:
        FileNotFoundError: If the config file does not exist.
        yaml.YAMLError: If the YAML is malformed.
    """
    path = config_path or DEFAULT_CONFIG
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    logger.info("Loading configuration from %s", path)
    with open(path) as f:
        raw = yaml.safe_load(f)

    pipeline_raw = raw.get("pipeline", {})
    dep_raw = raw.get("dependencies", {})
    wheel_raw = raw.get("wheels", {})
    jar_raw = raw.get("jars", {})
    docker_raw = raw.get("docker", {})
    test_raw = raw.get("release_tests", {})
    pub_raw = raw.get("publishing", {})

    config = PipelineConfig(
        name=pipeline_raw.get("name", "Ray Build and Release Pipeline"),
        version=pipeline_raw.get("version", "1.0.0"),
        dependencies=DependencyConfig(
            pip_tools_version=dep_raw.get("pip_tools_version", "7.4.1"),
            wheel_version=dep_raw.get("wheel_version", "0.45.1"),
            requirements_files=dep_raw.get("requirements_files", []),
            output_lockfile=dep_raw.get("output_lockfile", "python/requirements_compiled.txt"),
            unsafe_packages=dep_raw.get("unsafe_packages", []),
            strip_suffixes=dep_raw.get("strip_suffixes", []),
        ),
        wheels=WheelConfig(
            python_versions=wheel_raw.get("python_versions", []),
            cython_version=wheel_raw.get("cython_version", "3.0.12"),
            setuptools_version=wheel_raw.get("setuptools_version", "80.9.0"),
            platforms=_parse_wheel_platforms(wheel_raw.get("platforms", {})),
            output_dir=wheel_raw.get("output_dir", ".whl"),
            build_cpp_wheel=wheel_raw.get("build_cpp_wheel", True),
        ),
        jars=JarConfig(
            java_version=jar_raw.get("java_version", "1.8"),
            maven_parallel_threads=jar_raw.get("maven_parallel_threads", 16),
            modules=jar_raw.get("modules", []),
            platforms=jar_raw.get("platforms", []),
            s3_bucket=jar_raw.get("s3_bucket", ""),
            output_dir=jar_raw.get("output_dir", ".jar"),
        ),
        docker=DockerConfig(
            buildkit=docker_raw.get("buildkit", True),
            base_image_cpu=docker_raw.get("base_image_cpu", "ubuntu:22.04"),
            base_image_gpu=docker_raw.get("base_image_gpu", ""),
            python_version=docker_raw.get("python_version", "3.10"),
            wheel_url_base=docker_raw.get("wheel_url_base", ""),
            images=_parse_docker_images(docker_raw.get("images", {})),
        ),
        release_tests=ReleaseTestConfig(
            test_script=test_raw.get("test_script", ""),
            test_definitions=test_raw.get("test_definitions", ""),
            results_dir=test_raw.get("results_dir", "/tmp/artifacts"),
            max_retries=test_raw.get("max_retries", 1),
            retry_sleep_min_minutes=test_raw.get("retry_sleep_min_minutes", 30),
            retry_sleep_max_minutes=test_raw.get("retry_sleep_max_minutes", 90),
            time_limit_for_retry=test_raw.get("time_limit_for_retry", 10800),
            exit_codes=test_raw.get("exit_codes", {}),
            buildkite_retry_code=test_raw.get("buildkite_retry_code", 79),
        ),
        publishing=PublishingConfig(
            branch_gate=pub_raw.get("branch_gate", "master"),
            pypi_enabled=pub_raw.get("pypi", {}).get("enabled", True),
            maven_enabled=pub_raw.get("maven", {}).get("enabled", True),
            maven_repository=pub_raw.get("maven", {}).get("repository", "ossrh"),
            maven_release_profile=pub_raw.get("maven", {}).get("release_profile", "release"),
            maven_gpg_signing=pub_raw.get("maven", {}).get("gpg_signing", False),
            docker_hub_enabled=pub_raw.get("docker_hub", {}).get("enabled", True),
        ),
    )

    logger.info("Configuration loaded: %s v%s", config.name, config.version)
    return config
