import time


class RetryBudget:
    def __init__(self, max_retry_ratio: float = 0.10) -> None:
        if not 0 < max_retry_ratio < 1:
            raise ValueError("max_retry_ratio must be between 0 and 1")
        self.max_retry_ratio = max_retry_ratio
        self._requests = 0
        self._retries = 0
        self._window_started = time.monotonic()

    def record_request(self) -> None:
        self._reset_if_needed()
        self._requests += 1

    def can_retry(self) -> bool:
        self._reset_if_needed()
        if self._requests == 0:
            return True
        return (self._retries + 1) / self._requests <= self.max_retry_ratio

    def record_retry(self) -> None:
        self._reset_if_needed()
        self._retries += 1

    def _reset_if_needed(self) -> None:
        if time.monotonic() - self._window_started >= 60:
            self._requests = 0
            self._retries = 0
            self._window_started = time.monotonic()
