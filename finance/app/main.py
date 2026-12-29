"""Finance Tracker: FastAPI app. Wires the routers (one module per area), the network guard, static files and pages.

Layers: money (arithmetic), db, core (database, people, access), fx and ledger (rules), then the routers groups,
expenses, repeating, stats, export and system. See docs/architecture.md.
"""
import asyncio
import contextlib
import ipaddress

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles

from . import expenses, export, groups, repeating, stats, system
from .core import API_VERSION, STATIC, VERSION, lan_access
from .ledger import run_recurring

TAGS = [
    {"name": "Spaces", "description": "Trips, the couple's space and personal spaces: people, balances, saved splits, "
                                      "history with undo."},
    {"name": "Expenses", "description": "Expenses, shared income and payments between people. Amounts are integers in "
                                        "minor units (cents)."},
    {"name": "Repeating", "description": "Subscriptions, rent and bills: what adds itself, and what it costs a person a month."},
    {"name": "Receipts", "description": "Photos and PDFs attached to an expense."},
    {"name": "Statistics", "description": "Spending per space, and what a person really spent."},
    {"name": "Export", "description": "CSV, PDF and JSON."},
    {"name": "System", "description": "App config and health."},
]


async def repeat_forever():
    while True:
        try:
            await asyncio.to_thread(run_recurring)
        except Exception as e:  # noqa: BLE001
            print(f"repeating expenses: {e}")
        await asyncio.sleep(3600)


@contextlib.asynccontextmanager
async def lifespan(_app):
    task = asyncio.create_task(repeat_forever())
    yield
    task.cancel()


app = FastAPI(
    lifespan=lifespan,
    title="Finance Tracker API",
    version=API_VERSION,
    description="Shared and personal expenses for the household. Reachable only over the tailnet and Home Assistant "
                "ingress; the caller is identified by them when possible, otherwise by the `user` parameter.",
    openapi_tags=TAGS,
    openapi_url=None,  # served below with ingress-aware servers
    docs_url=None,     # Swagger UI below, with assets bundled in the image (no CDN)
    redoc_url=None,
)
app.add_middleware(GZipMiddleware, minimum_size=800)

TRUSTED = [ipaddress.ip_network(n) for n in ("172.30.32.0/23", "100.64.0.0/10")]  # Supervisor network, Tailscale
# Docker's own address there. Its port proxy hides callers behind it (IPv6 devices on the home network), so it proves nothing
GATEWAY = ipaddress.ip_address("172.30.32.1")


@app.middleware("http")
async def guard(request: Request, call_next):
    """Guests may be on the home network, so it is blocked unless `lan_access` is on. `client.host` is the real
    peer address (uvicorn runs with --no-proxy-headers)."""
    if not lan_access():
        host = request.client.host if request.client else ""
        try:
            ip = ipaddress.ip_address(host)
            trusted = ip.is_loopback or (ip != GATEWAY and any(ip in n for n in TRUSTED))
        except ValueError:
            trusted = host == "testclient"
        if not trusted:
            return Response("Not available on the home network. Open https://finance.<tailnet>.ts.net with Tailscale on.",
                            status_code=403, media_type="text/plain")
    # A page on another site must not be able to write here from a phone that is on the tailnet
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("Sec-Fetch-Site") == "cross-site":
        return Response("Cross-site request refused", status_code=403, media_type="text/plain")
    resp = await call_next(request)
    if request.url.path.startswith("/api/") and "cache-control" not in resp.headers:
        resp.headers["Cache-Control"] = "no-store"
    return resp


class CachedStatic(StaticFiles):
    """Assets are referenced with ?v=<version>, so the browser may keep them for a long time."""

    async def get_response(self, path, scope):
        resp = await super().get_response(path, scope)
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return resp


app.mount("/static", CachedStatic(directory=STATIC), name="static")


# ---------- pages ----------
def versioned(name):
    return (STATIC / name).read_text().replace("?v=1", f"?v={VERSION}").replace("__VERSION__", VERSION)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def index():
    return HTMLResponse(versioned("index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    return Response(versioned("sw.js"), media_type="text/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/api/openapi.json", include_in_schema=False)
def openapi_schema(request: Request):
    schema = app.openapi()
    prefix = request.headers.get("X-Ingress-Path")
    if prefix:  # under HA ingress "Try it out" must call through the ingress prefix
        schema = {**schema, "servers": [{"url": prefix}]}
    return schema


@app.get("/api/docs", include_in_schema=False)
def swagger_ui():
    # Relative URLs: works on the direct port and below the ingress prefix
    return get_swagger_ui_html(openapi_url="openapi.json", title="Finance Tracker API",
                               swagger_js_url="../static/vendor/swagger-ui/swagger-ui-bundle.js?v=5.36.0",
                               swagger_css_url="../static/vendor/swagger-ui/swagger-ui.css?v=5.36.0",
                               swagger_favicon_url="../static/icons/icon-192.png",
                               swagger_ui_parameters={"defaultModelsExpandDepth": 0, "displayRequestDuration": True})


for _r in (groups, expenses, repeating, stats, export, system):
    app.include_router(_r.router)
