"""Tests for pipeline configuration loading."""

from pathlib import Path

import pytest

from src.utils.config import load_config


def test_load_default_config():
    """Test that the default configuration loads without errors."""
    config = load_config()
    assert config.name == "Ray Build and Release Pipeline"
    assert config.version == "1.0.0"


def test_dependency_config():
    """Test that dependency configuration is parsed correctly."""
    config = load_config()
    assert config.dependencies.pip_tools_version == "7.4.1"
    assert "ray" in config.dependencies.unsafe_packages
    assert len(config.dependencies.requirements_files) > 0


def test_wheel_config():
    """Test that wheel configuration includes expected Python versions."""
    config = load_config()
    assert "3.10" in config.wheels.python_versions
    assert "3.12" in config.wheels.python_versions
    assert config.wheels.cython_version == "3.0.12"
    assert len(config.wheels.platforms) > 0


def test_jar_config():
    """Test that JAR configuration lists expected modules."""
    config = load_config()
    assert "api" in config.jars.modules
    assert "runtime" in config.jars.modules
    assert "serve" in config.jars.modules
    assert config.jars.maven_parallel_threads == 16


def test_docker_config():
    """Test that Docker configuration specifies base images."""
    config = load_config()
    assert "ubuntu" in config.docker.base_image_cpu
    assert "cuda" in config.docker.base_image_gpu
    assert config.docker.buildkit is True


def test_release_test_config():
    """Test that release test configuration has retry settings."""
    config = load_config()
    assert config.release_tests.max_retries >= 0
    assert config.release_tests.buildkite_retry_code == 79
    assert config.release_tests.time_limit_for_retry > 0


def test_publishing_config():
    """Test that publishing configuration has branch gate."""
    config = load_config()
    assert config.publishing.branch_gate == "master"
    assert config.publishing.maven_repository == "ossrh"


def test_missing_config_file():
    """Test that a missing config file raises FileNotFoundError."""
    with pytest.raises(FileNotFoundError):
        load_config(Path("/nonexistent/config.yaml"))
