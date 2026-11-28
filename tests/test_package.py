import importlib

import openit


def test_version_is_exposed() -> None:
    assert isinstance(openit.__version__, str)
    assert openit.__version__ != ""


def test_layer_packages_are_importable() -> None:
    for layer in ("domain", "application", "adapters", "interfaces"):
        importlib.import_module(f"openit.{layer}")
