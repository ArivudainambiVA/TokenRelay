from fastapi import FastAPI

from tokenrelay import __version__

app = FastAPI(title="TokenRelay", version=__version__)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}