"""The real-model test sends the models' key (OPENIT_VLLM_API_KEY), no server needed."""

import importlib

import pytest

from tests.e2e import test_real_vllm


def test_the_key_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENIT_VLLM_API_KEY", "a-key-for-the-test")
    try:
        assert importlib.reload(test_real_vllm).API_KEY == "a-key-for-the-test"
    finally:
        monkeypatch.undo()
        importlib.reload(test_real_vllm)


def test_the_key_defaults_to_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENIT_VLLM_API_KEY", raising=False)
    try:
        assert importlib.reload(test_real_vllm).API_KEY == "EMPTY"
    finally:
        monkeypatch.undo()
        importlib.reload(test_real_vllm)
