"""
Main FastAPI Application Entrypoint for AlphaGrey Analytics Engine.
"""

from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi.errors import RateLimitExceeded
from src.api.limiter import limiter
from src.api.routers import health, volatility, options, batch
from src.common.storage import download_artifacts, is_sync_enabled

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Sync read-only DuckDB and Parquet artifacts from S3/R2 on container startup."""
    if is_sync_enabled():
        logger.info("S3/R2 sync enabled; downloading artifacts before serving traffic...")
        try:
            result = download_artifacts()
            logger.info("Startup artifact sync completed: %s", result)
        except Exception as exc:
            logger.error("Startup artifact sync failed: %s", exc)
    yield


app = FastAPI(
    title="AlphaGrey - NIFTY Volatility & Options Liquidity Engine",
    description="Quantitative Realized Volatility Forecasting (HAR/ML/DM-tests) & Short-Strangle Liquidity Screener",
    version="1.0.0",
    lifespan=lifespan,
)

# Attach SlowAPI rate limiter state
app.state.limiter = limiter

@app.exception_handler(RateLimitExceeded)
def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    return JSONResponse(
        status_code=429,
        content={"error": "Rate limit exceeded. Please retry after a brief pause."}
    )

# CORS middleware for cross-origin frontend clients
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routers
app.include_router(health.router)
app.include_router(volatility.router)
app.include_router(options.router)
app.include_router(batch.router)

from pathlib import Path
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Static Frontend mounting
FRONTEND_DIR = Path(__file__).resolve().parent.parent.parent / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

@app.get("/")
def root():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(index_file)
    return {
        "app": "AlphaGrey Quantitative Engine",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/api/health"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.main:app", host="0.0.0.0", port=8000, reload=True)
