"""App config and health."""
import json
import os
import time

from fastapi import APIRouter, Request

from .core import VERSION, identity, q1, users
from .schemas import Config, Ok, returns

router = APIRouter()


@router.get("/api/config", tags=["System"], summary="People, who is calling, addresses, version",
            **returns(Config))
def config(request: Request):
    """`you` is who is calling when Tailscale or Home Assistant can prove it; then the app does not ask."""
    return {"users": users(), "you": identity(request), "https_url": https_url(), "version": VERSION}


_https = {"at": 0.0, "url": None}


def https_url():
    """https://<host>.<tailnet>.ts.net/ when the add-on runs its own Tailscale node with HTTPS (cached 60 s)."""
    import subprocess
    if time.time() - _https["at"] < 60:
        return _https["url"]
    url = None
    sock = os.environ.get("TS_SOCK", "/tmp/tailscaled.sock")
    if os.path.exists(sock):
        try:
            out = subprocess.run(["tailscale", f"--socket={sock}", "status", "--json", "--self", "--peers=false"],
                                 capture_output=True, text=True, timeout=3)
            name = json.loads(out.stdout).get("Self", {}).get("DNSName", "").rstrip(".")
            url = f"https://{name}/" if name else None
        except (OSError, ValueError, subprocess.SubprocessError):
            url = None
    _https.update(at=time.time(), url=url)
    return url


@router.get("/healthz", tags=["System"], summary="The app and its database answer",
            **returns(Ok))
def healthz():
    q1("SELECT 1 AS ok")
    return {"ok": True}
