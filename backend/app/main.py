import asyncio
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import ROOT_DIR, settings
from .database import Base, SessionLocal, engine, ensure_schema_migrations
from .mcp_server import mcp_asgi_app, mcp_server
from .routers.agent_router import router as agent_router
from .routers.auth_router import router as auth_router
from .routers.commerce_router import router as commerce_router
from .routers.ops_router import router as ops_router
from .routers.partner_router import router as partner_router
from .routers.payments_router import router as payments_router
from .routers.rider_router import router as rider_router
from .security import SecurityHeadersMiddleware
from .seed import seed_database
from .simulator import run_order_simulator

FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    ensure_schema_migrations()
    db = SessionLocal()
    try:
        seed_database(db)
    finally:
        db.close()

    stop_event = asyncio.Event()
    sim_task = asyncio.create_task(run_order_simulator(stop_event))

    mcp_asgi_app.ensure_fresh_session_manager()
    async with mcp_server.session_manager.run():
        try:
            yield
        finally:
            stop_event.set()
            sim_task.cancel()
            try:
                await sim_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    debug=settings.debug,
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
    openapi_url="/openapi.json" if settings.debug else None,
    lifespan=lifespan,
)

app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "Mcp-Session-Id",
        "Mcp-Protocol-Version",
        "Last-Event-ID",
    ],
    expose_headers=["Mcp-Session-Id"],
)


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, _exc: Exception):
    return JSONResponse(status_code=500, content={"detail": "Internal server error."})


@app.get("/api/health")
def health():
    return {"status": "ok", "service": settings.app_name}


app.include_router(auth_router)
app.include_router(commerce_router)
app.include_router(agent_router)
app.include_router(partner_router)
app.include_router(payments_router)
app.include_router(rider_router)
app.include_router(ops_router)

# Route /mcp directly (no 307 trailing-slash redirect) to authenticated Streamable HTTP MCP server
app.add_route("/mcp", mcp_asgi_app, methods=["GET", "POST", "DELETE"])
app.add_route("/mcp/", mcp_asgi_app, methods=["GET", "POST", "DELETE"])

if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or (
            not settings.debug and full_path in {"docs", "redoc", "openapi.json"}
        ):
            return JSONResponse(status_code=404, content={"detail": "Not found."})
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(str(candidate))
        return FileResponse(str(FRONTEND_DIST / "index.html"))
