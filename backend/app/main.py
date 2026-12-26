from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_sarvam_api_key, settings
from app.routers import ai, auth, events, family, messages
from app.services.job_worker import recover_stuck_jobs, start_worker, stop_worker


@asynccontextmanager
async def lifespan(_: FastAPI):
    try:
        key = get_sarvam_api_key()
        print(f"[startup] SARVAM_API_KEY loaded (len={len(key)})")
    except RuntimeError as exc:
        print(f"[startup] WARNING: {exc}")

    start_worker()
    await recover_stuck_jobs()
    try:
        yield
    finally:
        await stop_worker()


app = FastAPI(
    title="NammaLoop – Family Voice Bridge",
    description="Multilingual family voice messaging powered by Sarvam AI (Saaras v4, Mayura v1, Bulbul v4 Flash).",
    version="1.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(family.router)
app.include_router(messages.router)
app.include_router(ai.router)
app.include_router(events.router)


@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok", "service": "NammaLoop"}
