from fastapi import FastAPI

app = FastAPI(title="Competitive Analysis API", version="0.1.0")


@app.get("/healthz", tags=["health"])
async def healthz() -> dict[str, str]:
    """Report process liveness, independent of external services."""
    return {"status": "ok"}
