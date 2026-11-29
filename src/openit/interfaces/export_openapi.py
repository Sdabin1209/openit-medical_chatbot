"""`python -m openit.interfaces.export_openapi <path>`: write the schema for the web types.

The app's own schema plus the four SSE event data shapes (FastAPI does not put stream
event data into the schema). Keys are sorted and the file ends with a newline, so a
regenerated file differs only when the schema does."""

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from openit.interfaces.api.app import create_api
from openit.interfaces.api.turns import EVENT_DATA_MODELS


def build_schema() -> dict[str, Any]:
    schema: dict[str, Any] = create_api().openapi()
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    for model in EVENT_DATA_MODELS:
        definition = model.model_json_schema(ref_template="#/components/schemas/{model}")
        for name, nested in definition.pop("$defs", {}).items():
            components.setdefault(name, nested)
        components[model.__name__] = definition
    return schema


def render() -> str:
    return json.dumps(build_schema(), sort_keys=True, indent=2, ensure_ascii=False) + "\n"


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="export_openapi")
    parser.add_argument("path", type=Path)
    args = parser.parse_args(argv)
    args.path.write_text(render(), encoding="utf-8")


if __name__ == "__main__":
    main()
