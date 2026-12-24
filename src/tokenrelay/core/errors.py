class TokenRelayError(Exception):
    """Base class for errors raised by TokenRelay."""


class StorageError(TokenRelayError):
    """The governance database could not be reached or rejected an operation."""


class ProviderError(TokenRelayError):
    """A provider call failed. Retry and fallback decisions use `retryable`."""

    def __init__(self, provider: str, status_code: int | None, message: str) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.status_code = status_code

    @property
    def retryable(self) -> bool:
        # No status code means a connection failure or timeout, which is retryable.
        return self.status_code is None or self.status_code == 429 or self.status_code >= 500
