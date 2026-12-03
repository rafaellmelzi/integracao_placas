from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import os

from app.core.config import settings
from app.core.security import install_log_redaction
from app.health import readiness
install_log_redaction()
from app.db.database import init_db, get_db
from app.api.endpoints import router as api_router

LOCAL_DEV_ORIGINS = [
    "http://localhost:8000",
    "http://127.0.0.1:8000",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
CLOUD_DOC_PATHS = {"/docs", "/redoc", "/openapi.json", f"{settings.API_V1_STR}/openapi.json"}


def resolve_cors(deployment_mode: str, configured: list[str]) -> tuple[list[str], bool]:
    """Explicit origins only. Credentials are never combined with allow_origins=['*']."""
    explicit = []
    for origin in configured or []:
        value = str(origin).strip()
        if value and value != "*":
            explicit.append(value)
    if deployment_mode == "cloud":
        return explicit, False
    if explicit:
        return explicit, True
    return list(LOCAL_DEV_ORIGINS), True


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

_docs_enabled = settings.DEPLOYMENT_MODE != "cloud"
app = FastAPI(
    title=settings.PROJECT_NAME,
    version=settings.VERSION,
    openapi_url=f"{settings.API_V1_STR}/openapi.json" if _docs_enabled else None,
    docs_url="/docs" if _docs_enabled else None,
    redoc_url="/redoc" if _docs_enabled else None,
    lifespan=lifespan
)

@app.middleware("http")
async def hide_cloud_docs(request: Request, call_next):
    if settings.DEPLOYMENT_MODE == "cloud" and request.url.path in CLOUD_DOC_PATHS:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return await call_next(request)

_cors_origins, _cors_credentials = resolve_cors(settings.DEPLOYMENT_MODE, settings.CORS_ORIGINS)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Static files for Admin Panel
static_dir = os.path.join(os.path.dirname(__file__), "static")
if os.path.exists(static_dir):
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

# Include Routers
app.include_router(api_router, prefix=settings.API_V1_STR)

# Admin Dashboard
@app.get("/admin", response_class=HTMLResponse)
def admin_panel():
    if settings.DEPLOYMENT_MODE == "cloud":
        raise HTTPException(status_code=404, detail="Admin UI is local only")
    index_path = os.path.join(static_dir, "index.html")
    if os.path.exists(index_path):
        return FileResponse(index_path)
    return HTMLResponse("<h1>Admin Dashboard Index File Not Found</h1>")

# Root Root Route
@app.get("/")
def root():
    return {
        "project": settings.PROJECT_NAME,
        "version": settings.VERSION,
        "health": "/api/v1/health",
        "docs": "/docs",
        "admin": "/admin"
    }

# Top-level Health check shortcut
@app.get("/health")
def health_redirect(db=Depends(get_db)):
    from app.api.endpoints import health_check
    return health_check(db=db)


@app.get("/health/live")
def liveness():
    return {"status": "alive"}


@app.get("/health/ready")
def ready(db=Depends(get_db)):
    return readiness(db)
