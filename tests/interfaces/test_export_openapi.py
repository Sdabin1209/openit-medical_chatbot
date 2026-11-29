"""The committed web/openapi.json is the app's schema plus the SSE event shapes (phase 6)."""

import json
from pathlib import Path

from openit.interfaces.export_openapi import build_schema, main, render

COMMITTED = Path(__file__).resolve().parents[2] / "web" / "openapi.json"


def test_committed_openapi_equals_a_fresh_export(tmp_path: Path) -> None:
    fresh = tmp_path / "openapi.json"
    main([str(fresh)])

    assert COMMITTED.read_text() == fresh.read_text()


def test_the_export_carries_the_four_event_components_and_sorted_keys() -> None:
    schema = build_schema()

    assert {"WaitingData", "TokenData", "DoneData", "ErrorData"} <= set(
        schema["components"]["schemas"]
    )
    text = render()
    assert text == json.dumps(json.loads(text), sort_keys=True, indent=2, ensure_ascii=False) + "\n"
