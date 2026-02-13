# Ray Build and Release Pipeline

> Automate the end-to-end process of building, validating, and publishing Ray framework releases across multiple platforms.

## Overview

### What is this?

This project provides a modular, scriptable pipeline for building the [Ray](https://github.com/ray-project/ray) distributed computing framework from source and producing release-ready artifacts. It handles everything from compiling Python dependencies to publishing wheels, JARs, and Docker images to their respective package repositories.

### Why use this?

Building Ray from source is a multi-platform, multi-language process involving Bazel, Maven, pip, Docker, and several CI-specific conventions (Buildkite retry codes, S3 artifact staging, platform-specific wheel tagging). Without a structured pipeline, coordinating these tools manually is error-prone and difficult to reproduce. This pipeline encodes Ray's actual build and release practices into reusable, configurable Python modules.

### When to use this?

- Preparing an official Ray release
- Validating a release candidate across platforms
- Building a custom Ray distribution with specific dependency versions
- Setting up CI/CD for a Ray fork or derivative project
- Understanding how Ray's build and release process works

**Example use cases:**
- Build Python wheels for all supported versions (3.10–3.13) on Linux x86_64
- Assemble multiplatform Java JARs bundling both Linux and macOS native binaries
- Build CPU and GPU Docker images from pre-built wheels
- Run the release validation test suite with automatic retry on infrastructure failures
- Deploy JARs to Maven Central and push Docker images to Docker Hub

---

## Quick Start

### Prerequisites

- Python 3.10+
- [Bazel](https://bazel.build/) or [Bazelisk](https://github.com/bazelbuild/bazelisk) (for native builds)
- Java 8 JDK (for JAR builds)
- Maven 3.x (for JAR builds)
- Docker with BuildKit (for image builds)
- A Ray source checkout

### Installation

```bash
git clone https://github.com/leeroopedia/workflow-ray-project-ray-build-and-release-pipeline.git
cd workflow-ray-project-ray-build-and-release-pipeline
pip install -r requirements.txt
```

### Basic Usage

```bash
# Run the full pipeline against a Ray source checkout
python scripts/run_pipeline.py --source-dir /path/to/ray

# Run only the wheel build stage for Python 3.12
python scripts/run_pipeline.py --source-dir /path/to/ray \
    --stages build_wheels \
    --python-version 3.12

# See all options
python scripts/run_pipeline.py --help
```

---

## Project Structure

```
workflow-ray-project-ray-build-and-release-pipeline/
├── README.md
├── requirements.txt
├── .gitignore
├── config/
│   └── pipeline_config.yaml        # All pipeline settings in one place
├── src/
│   ├── __init__.py
│   ├── pipeline.py                  # Orchestrator that sequences all stages
│   ├── dependencies/
│   │   ├── __init__.py
│   │   └── compiler.py              # Step 1: pip-compile lockfile generation
│   ├── wheels/
│   │   ├── __init__.py
│   │   └── builder.py               # Step 2: Platform-specific wheel builds
│   ├── jars/
│   │   ├── __init__.py
│   │   └── builder.py               # Step 3: Maven/Bazel JAR assembly
│   ├── docker/
│   │   ├── __init__.py
│   │   └── builder.py               # Step 4: Docker image construction
│   ├── release/
│   │   ├── __init__.py
│   │   └── validator.py             # Step 5: Release test runner with retry
│   ├── publishing/
│   │   ├── __init__.py
│   │   └── publisher.py             # Step 6: PyPI, Maven Central, Docker Hub
│   └── utils/
│       ├── __init__.py
│       ├── config.py                # YAML config loader with typed dataclasses
│       └── shell.py                 # Subprocess wrapper with signal handling
├── scripts/
│   ├── run_pipeline.py              # Main entry point (full or partial pipeline)
│   ├── compile_deps.py              # Standalone dependency compilation
│   ├── build_wheels.py              # Standalone wheel builder
│   └── build_docker.py              # Standalone Docker image builder
└── tests/
    ├── __init__.py
    ├── test_config.py               # Configuration loading tests
    ├── test_release_validator.py    # Exit code classification tests
    └── test_shell.py                # Shell utility tests
```

**Why this structure?** The pipeline is organized by *stage responsibility* — each subdirectory under `src/` corresponds to one of the six pipeline stages. This mirrors how CI/CD pipelines are naturally decomposed and makes it straightforward to run, test, or modify individual stages independently. The `config/` directory centralizes all tunable parameters so that platform-specific settings (Python versions, base images, Maven thread counts) can be adjusted without touching code.

---

## Configuration

All pipeline behavior is controlled through `config/pipeline_config.yaml`. The configuration is organized into sections matching the pipeline stages.

### Key Parameters

| Section | Parameter | Description | Default |
|---------|-----------|-------------|---------|
| `dependencies` | `pip_tools_version` | Version of pip-tools for lockfile compilation | `7.4.1` |
| `dependencies` | `requirements_files` | Input requirement files to compile | 5 files |
| `wheels` | `python_versions` | Python versions to build wheels for | `3.10, 3.11, 3.12, 3.13` |
| `wheels` | `cython_version` | Pinned Cython version (prevents ABI breakage) | `3.0.12` |
| `jars` | `maven_parallel_threads` | Maven build parallelism | `16` |
| `jars` | `modules` | Java SDK modules to build | `api, runtime, serve` |
| `docker` | `base_image_cpu` | CPU Docker base image | `ubuntu:22.04` |
| `docker` | `base_image_gpu` | GPU Docker base image | `nvidia/cuda:12.8.1-cudnn-devel-ubuntu22.04` |
| `release_tests` | `max_retries` | Maximum retry attempts for infra failures | `1` |
| `release_tests` | `buildkite_retry_code` | Exit code for Buildkite UI retry | `79` |
| `publishing` | `branch_gate` | Branch required for artifact publishing | `master` |

---

## Detailed Usage

### Step-by-Step Guide

The pipeline executes six stages in sequence. Each stage can also be run standalone.

#### 1. Compile Dependencies

Generates a fully pinned lockfile from multiple requirements files using pip-compile.

```bash
python scripts/compile_deps.py --source-dir /path/to/ray
```

#### 2. Build Python Wheels

Builds platform-specific `.whl` files for Ray and Ray C++.

```bash
python scripts/build_wheels.py --source-dir /path/to/ray --python-version 3.12
```

#### 3. Build Java JARs

Compiles Java SDK JARs via Maven with Bazel-generated native dependencies.

```bash
python scripts/run_pipeline.py --source-dir /path/to/ray --stages build_jars
```

#### 4. Build Docker Images

Constructs two-layer Docker images (base-deps + ray) for CPU or GPU.

```bash
python scripts/build_docker.py --source-dir /path/to/ray --gpu
```

#### 5. Run Release Validation Tests

Executes the release test suite with retry logic for infrastructure failures.

```bash
python scripts/run_pipeline.py --source-dir /path/to/ray --stages release_tests
```

#### 6. Publish Artifacts

Deploys to PyPI, Maven Central, and Docker Hub (master branch only).

```bash
python scripts/run_pipeline.py --source-dir /path/to/ray --stages publish
```

### Advanced Options

```bash
# Run multiple specific stages
python scripts/run_pipeline.py --source-dir /path/to/ray \
    --stages compile_deps build_wheels build_docker

# Skip Bazel compilation (use pre-built native binaries)
python scripts/run_pipeline.py --source-dir /path/to/ray \
    --stages build_wheels --skip-bazel

# Enable debug logging
python scripts/run_pipeline.py --source-dir /path/to/ray --verbose
```

### Environment Variables

| Variable | Used By | Description |
|----------|---------|-------------|
| `BUILDKITE_COMMIT` | Wheel builder | Git commit SHA for version stamping |
| `TRAVIS_COMMIT` | Wheel builder | Fallback commit SHA |
| `RAY_COMMIT_OF_WHEEL` | Release tests | Expected wheel commit for verification |
| `OSSRH_TOKEN_USERNAME` | Publisher | Maven Central credentials |
| `OSSRH_TOKEN_PASSWORD` | Publisher | Maven Central credentials |
| `OVERRIDE_SLEEP_TIME` | Release tests | Override retry sleep (seconds) |

---

## Development

### Running Tests

```bash
pytest tests/ -v
```

### Code Style

The project follows standard Python conventions with type hints on all public interfaces. Run type checking with:

```bash
pip install mypy
mypy src/
```

---

## Pipeline Architecture

```
Compile Dependencies ──┬──> Build Python Wheels ──┬──> Build Docker Images ──┐
                       │                          │                          │
                       └──> Build Java JARs ──────┴──────────────────────────┤
                                                                             │
                                                      Run Release Tests <────┘
                                                             │
                                                      Publish Artifacts
```

Each stage is independent and communicates through file-system artifacts (wheels, JARs, lockfiles). The orchestrator (`src/pipeline.py`) passes artifact paths between stages automatically.

---

## References

- [Ray GitHub Repository](https://github.com/ray-project/ray)
- [Ray Contributing Guide](https://docs.ray.io/en/latest/ray-contribute/getting-involved.html)
- [pip-tools Documentation](https://pip-tools.readthedocs.io/)
- [Bazel Build System](https://bazel.build/)
- [Buildkite CI](https://buildkite.com/)

---

## License

This project is provided for educational and reference purposes. See the [Ray project](https://github.com/ray-project/ray) for the original Apache 2.0 licensed source code.
