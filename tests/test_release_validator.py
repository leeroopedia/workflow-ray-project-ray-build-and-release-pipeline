"""Tests for release validation exit code classification."""

import pytest

from src.release.validator import ExitReason, classify_exit_code, is_retryable


EXIT_CODE_MAP = {
    "success": [0],
    "runtime_error": [1, 2, 3, 4, 5, 6, 7, 8, 9],
    "infra_error": [10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
    "infra_timeout": [30, 31, 32, 33, 34, 35, 36, 37, 38, 39],
    "command_timeout": [42],
    "command_error": [40, 41, 43, 44, 45, 46, 47, 48, 49],
}


def test_success_classification():
    """Exit code 0 should be classified as SUCCESS."""
    assert classify_exit_code(0, EXIT_CODE_MAP) == ExitReason.SUCCESS


def test_runtime_error_classification():
    """Exit codes 1-9 should be classified as RUNTIME_ERROR."""
    for code in range(1, 10):
        assert classify_exit_code(code, EXIT_CODE_MAP) == ExitReason.RUNTIME_ERROR


def test_infra_timeout_classification():
    """Exit codes 30-39 should be classified as INFRA_TIMEOUT."""
    for code in range(30, 40):
        assert classify_exit_code(code, EXIT_CODE_MAP) == ExitReason.INFRA_TIMEOUT


def test_command_timeout_classification():
    """Exit code 42 should be classified as COMMAND_TIMEOUT."""
    assert classify_exit_code(42, EXIT_CODE_MAP) == ExitReason.COMMAND_TIMEOUT


def test_unknown_classification():
    """Exit codes outside defined ranges should be UNKNOWN."""
    assert classify_exit_code(255, EXIT_CODE_MAP) == ExitReason.UNKNOWN
    assert classify_exit_code(100, EXIT_CODE_MAP) == ExitReason.UNKNOWN


def test_retryable_only_infra_timeout():
    """Only INFRA_TIMEOUT should be retryable."""
    assert is_retryable(ExitReason.INFRA_TIMEOUT) is True
    assert is_retryable(ExitReason.SUCCESS) is False
    assert is_retryable(ExitReason.RUNTIME_ERROR) is False
    assert is_retryable(ExitReason.INFRA_ERROR) is False
    assert is_retryable(ExitReason.COMMAND_TIMEOUT) is False
    assert is_retryable(ExitReason.UNKNOWN) is False
