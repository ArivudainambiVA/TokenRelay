import math
import re
import time
from collections import Counter

from tokenrelay.core.schemas import ChatRequest, ChatResponse


class LocalSemanticCache:
    """Dependency-free local semantic cache using normalized token vectors."""

    def __init__(self, threshold: float = 0.92) -> None:
        self.threshold = threshold
        self._entries: list[tuple[str, str, float, Counter[str], ChatResponse]] = []

    def _vector(self, request: ChatRequest) -> Counter[str]:
        text = " ".join(str(message.content) for message in request.messages)
        words = re.findall(r"[a-z0-9]+", text.lower())
        normalized = [word[:-1] if len(word) > 4 and word.endswith("s") else word for word in words]
        return Counter(normalized)

    async def get(self, request: ChatRequest) -> ChatResponse | None:
        vector = self._vector(request)
        best: ChatResponse | None = None
        best_score = 0.0
        tenant_id = request.user or "anonymous"
        now = time.monotonic()
        self._entries = [entry for entry in self._entries if entry[2] > now]
        for stored_tenant, stored_model, _expires_at, stored, response in self._entries:
            if stored_tenant != tenant_id or stored_model != request.model:
                continue
            shared = sum((vector & stored).values())
            norm = math.sqrt(sum(value * value for value in vector.values()))
            stored_norm = math.sqrt(sum(value * value for value in stored.values()))
            score = shared / (norm * stored_norm) if norm and stored_norm else 0.0
            if score > best_score:
                best_score = score
                best = response
        return best if best_score >= self.threshold else None

    async def set(
        self,
        request: ChatRequest,
        response: ChatResponse,
        ttl_seconds: int = 3600,
    ) -> None:
        if len(self._entries) >= 1000:
            self._entries.pop(0)
        self._entries.append(
            (
                request.user or "anonymous",
                request.model,
                time.monotonic() + ttl_seconds,
                self._vector(request),
                response,
            )
        )
