"""Model input as text: the user message is sorted-key JSON without ASCII escaping."""

import json
from collections.abc import Mapping

from pydantic import BaseModel


def dump_model_input(data: BaseModel | Mapping[str, object]) -> str:
    payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else dict(data)
    return json.dumps(payload, sort_keys=True, ensure_ascii=False)
