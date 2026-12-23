# Benchmarks

**Hardware:** TBD
**Method:** TBD (Locust, mock provider with fixed latency, N requests at concurrency C)
**Command used:** TBD

| Scenario | p50 | p95 | Notes |
|---|---|---|---|
| Gateway overhead, cache miss, mock provider | TBD | TBD | Target: under 10 ms p95 |
| Exact cache hit | TBD | TBD | |
| Semantic cache hit | TBD | TBD | |
| Cache savings (replay set) | TBD | | Percent of provider calls avoided |
| Cost accuracy vs. provider invoice | TBD | | |

Rule: fill in only numbers from a real run. Record the command and the hardware for every row.

## Commands

```powershell
uv run uvicorn tokenrelay.main:app --host 0.0.0.0 --port 8000
uv run locust -f bench/locustfile.py --host http://localhost:8000 --headless -u 10 -r 2 -t 60s
```