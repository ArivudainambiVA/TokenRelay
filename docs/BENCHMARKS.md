# Benchmarks

**Date:** 2026-12-24
**Hardware:** laptop, 13th Gen Intel Core i5-1345U (10 cores, 12 threads), 32 GB RAM, Windows 11 Enterprise, Python 3.11.9
**Method:** Locust 2.48.0 on the same machine, 10 users at about 90 requests per second in total, 60 seconds per run, three runs per scenario. One Uvicorn worker.

| Scenario | p50 (3 runs) | p95 (3 runs) | Requests per run | Notes |
|---|---|---|---|---|
| Gateway overhead, cache miss, mock provider | 2.96 / 3.52 / 3.41 ms | 6.32 / 6.92 / 7.82 ms | 5,187 to 5,355 | Meets the target of under 10 ms p95 |
| Exact cache hit | 3.03 / 3.48 / 2.92 ms | 6.76 / 6.94 / 7.12 ms | 5,237 to 5,438 | In-process cache, not Redis |
| Baseline: `GET /health` | 1.36 / 1.37 / 1.90 ms | 2.88 / 2.77 / 4.04 ms | 5,204 to 5,408 | HTTP round trip through the same server and client |
| Semantic cache hit | TBD | TBD | | |
| Cache savings (replay set) | TBD | | | Percent of provider calls avoided |
| Cost accuracy vs. provider invoice | TBD | | | |

Rule: fill in only numbers from a real run. Record the command and the hardware for every row.

## How to read these numbers

- The mock provider answers instantly, so the client-side latency is the gateway overhead plus one HTTP round trip on localhost. It is an upper bound on the overhead.
- An exact hit is no faster than a miss here only because the mock provider takes no time. With a real provider, a hit avoids the whole provider call.
- The runs used no Redis and no PostgreSQL, because neither was available: the cache and rate limiter were in process, and keys came from the environment. Both services would add network round trips.
- The mock provider skips the HTTP client that real providers use, so its cost is not included.
- Authentication, rate limiting, and PII redaction were on. Each prompt had about 100 words and one email address.
- Other programs were using the CPU during the runs, so expect some noise.
- The server's own counters matched the expected hits and misses.

## Commands

Start the gateway:

```powershell
$env:STORAGE_BACKEND = "memory"
$env:REDIS_URL = "memory://"
$env:RATE_LIMIT_REQUESTS = "1000000"
$env:RATE_LIMIT_WINDOW_SECONDS = "1"
$env:VIRTUAL_KEYS_JSON = '{"bench-local-only":"bench"}'
.\.venv\Scripts\python.exe -m uvicorn tokenrelay.main:app --host 127.0.0.1 --port 8010 --no-access-log --log-level warning
```

In a second terminal, run each scenario (`CacheMissUser`, `ExactHitUser`, `HealthUser`):

```powershell
$env:BENCH_API_KEY = "bench-local-only"
.\.venv\Scripts\locust.exe -f bench\locustfile.py CacheMissUser --host http://127.0.0.1:8010 --headless -u 10 -r 10 -t 60s --only-summary
```

The percentiles in the table come from the last line, which starts with `n=`.
