import hashlib
import json

from tokenrelay.core.schemas import ChatRequest


def cache_key(request: ChatRequest) -> str:
    canonical = request.model_dump(
        exclude={"stream"},
        exclude_none=True,
        mode="json",
    )
    content = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
