"""Tests for shell utility functions."""

import pytest

from src.utils.shell import CommandError, run


def test_run_simple_command():
    """A basic command like 'echo' should succeed."""
    result = run(["echo", "hello"], capture_output=True)
    assert result.returncode == 0
    assert "hello" in result.stdout


def test_run_failure_raises():
    """A failing command should raise CommandError when check=True."""
    with pytest.raises(CommandError) as exc_info:
        run(["false"], check=True)
    assert exc_info.value.returncode != 0


def test_run_failure_no_check():
    """A failing command should not raise when check=False."""
    result = run(["false"], check=False)
    assert result.returncode != 0


def test_run_with_env(tmp_path):
    """Environment variables should be passed to the child process."""
    result = run(
        ["bash", "-c", "echo $MY_TEST_VAR"],
        env={"MY_TEST_VAR": "test_value"},
        capture_output=True,
    )
    assert "test_value" in result.stdout
