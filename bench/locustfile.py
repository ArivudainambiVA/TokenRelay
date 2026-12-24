"""Gateway latency benchmark. Pick one scenario by class name.

The mock provider answers instantly, so the measured time is the gateway's own work plus
one HTTP round trip on localhost. See docs/BENCHMARKS.md for the full commands.
"""

import os
from uuid import uuid4

from locust import FastHttpUser, between, events, task
from locust.env import Environment

WARM_UP = "warm-up"
INSTRUCTIONS = "Answer from the policy below and quote it exactly. " * 10
API_KEY = os.getenv("BENCH_API_KEY", "")

latencies_ms: list[float] = []


class GatewayUser(FastHttpUser):
    abstract = True
    # Random gaps at a rate below saturation, so users do not queue behind each other in bursts.
    wait_time = between(0.05, 0.15)

    def ask(self, question: str, *, expect_cached: bool, name: str) -> None:
        messages = [
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": f"{question} Reply to demo.user@example.com."},
        ]
        with self.client.post(
            "/v1/chat/completions",
            json={"model": "mock-model", "messages": messages},
            headers={"Authorization": f"Bearer {API_KEY}"} if API_KEY else {},
            name=name,
            catch_response=True,
        ) as response:
            if response.status_code != 200:
                response.failure(f"HTTP {response.status_code}")
            elif name != WARM_UP and response.json()["cached"] is not expect_cached:
                response.failure("Unexpected cache state")


class CacheMissUser(GatewayUser):
    @task
    def unique_question(self) -> None:
        self.ask(f"Question {uuid4()}?", expect_cached=False, name="cache miss")


class ExactHitUser(GatewayUser):
    def on_start(self) -> None:
        self.ask("What is the limit?", expect_cached=True, name=WARM_UP)

    @task
    def repeated_question(self) -> None:
        self.ask("What is the limit?", expect_cached=True, name="exact hit")


class HealthUser(GatewayUser):
    """Baseline: the cost of an HTTP round trip through the same server and client."""

    @task
    def health(self) -> None:
        self.client.get("/health", name="health")


@events.request.add_listener
def collect(name: str, response_time: float, exception: object, **_: object) -> None:
    if name != WARM_UP and exception is None:
        latencies_ms.append(response_time)


@events.quitting.add_listener
def report(environment: Environment, **_: object) -> None:
    """Print percentiles with sub-millisecond precision, which Locust's own table rounds away."""
    if latencies_ms:
        ordered = sorted(latencies_ms)
        p50, p95, p99 = (ordered[int(len(ordered) * q)] for q in (0.50, 0.95, 0.99))
        failures = environment.stats.total.num_failures
        print(
            f"n={len(ordered)} failures={failures} p50={p50:.2f}ms p95={p95:.2f}ms p99={p99:.2f}ms"
        )
