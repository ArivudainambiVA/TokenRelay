from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/metrics")
async def metrics(request: Request) -> dict[str, int]:
    gateway_metrics = getattr(request.app.state, "metrics", None)
    if gateway_metrics is None:
        return {
            "cache_hits": 0,
            "cache_misses": 0,
            "provider_calls": 0,
            "provider_failures": 0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
        }
    return {
        "cache_hits": gateway_metrics.cache_hits,
        "cache_misses": gateway_metrics.cache_misses,
        "provider_calls": gateway_metrics.provider_calls,
        "provider_failures": gateway_metrics.provider_failures,
        "prompt_tokens": gateway_metrics.prompt_tokens,
        "completion_tokens": gateway_metrics.completion_tokens,
    }
