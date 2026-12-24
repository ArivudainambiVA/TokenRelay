import hashlib
import json
import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher

from tokenrelay.core.schemas import ChatRequest, ChatResponse, TextContentPart

_TOKEN = re.compile(r"\w+|[^\w\s]")
_IGNORED = frozenset(".,?'\u2019\"")
_NEGATIONS = frozenset({"cannot", "never", "no", "non", "not", "t", "without"})

# A one-word difference matters less to the score as the message grows, so long
# messages (for example, a question pasted under its context) are not matched.
_MAX_WORDS = 50


@dataclass(frozen=True)
class _Query:
    scope: str
    words: list[str]
    must_match: list[str]


@dataclass(frozen=True)
class _Entry:
    query: _Query
    expires_at: float
    response: ChatResponse


class LocalSemanticCache:
    """Dependency-free cache that tolerates small wording changes in the final user message.

    Everything else in the request must be identical. See docs/adr/0003.
    """

    def __init__(self, threshold: float = 0.92, max_entries: int = 1000) -> None:
        self.threshold = threshold
        self.max_entries = max_entries
        self._entries: list[_Entry] = []

    async def get(self, request: ChatRequest) -> ChatResponse | None:
        query = _parse(request)
        if query is None:
            return None
        now = time.monotonic()
        self._entries = [entry for entry in self._entries if entry.expires_at > now]
        best: ChatResponse | None = None
        best_score = 0.0
        for entry in self._entries:
            score = self._score(query, entry.query)
            if score > best_score:
                best_score = score
                best = entry.response
        return best if best_score >= self.threshold else None

    async def set(
        self,
        request: ChatRequest,
        response: ChatResponse,
        ttl_seconds: int = 3600,
    ) -> None:
        query = _parse(request)
        if query is None:
            return
        if len(self._entries) >= self.max_entries:
            self._entries.pop(0)
        self._entries.append(_Entry(query, time.monotonic() + ttl_seconds, response))

    def _score(self, query: _Query, stored: _Query) -> float:
        if query.scope != stored.scope or query.must_match != stored.must_match:
            return 0.0
        shorter, longer = sorted((len(query.words), len(stored.words)))
        if 2 * shorter / (shorter + longer) < self.threshold:
            return 0.0
        return SequenceMatcher(None, query.words, stored.words, autojunk=False).ratio()


def _parse(request: ChatRequest) -> _Query | None:
    """Split a request into the part that must match exactly and the part compared fuzzily."""
    final = request.messages[-1]
    if final.role != "user" or final.content is None:
        return None

    payload = request.model_dump(mode="json", exclude={"stream"})
    if isinstance(final.content, str):
        text = final.content
        payload["messages"][-1]["content"] = ""
    else:
        text = "\n".join(part.text for part in final.content if isinstance(part, TextContentPart))
        for part in payload["messages"][-1]["content"]:
            if part["type"] == "text":
                part["text"] = ""

    tokens = [token for token in _TOKEN.findall(text.lower()) if token not in _IGNORED]
    if not tokens or len(tokens) > _MAX_WORDS:
        return None
    scope = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return _Query(
        scope=hashlib.sha256(scope.encode("utf-8")).hexdigest(),
        words=[_singular(token) for token in tokens],
        must_match=[token for token in tokens if token in _NEGATIONS or not token.isalpha()],
    )


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 4 and word.endswith("s") else word
