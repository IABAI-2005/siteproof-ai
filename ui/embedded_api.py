"""Run the FastAPI backend inside the Streamlit process for single-service hosting.

Local development runs the API as its own process (``run.ps1``) and Streamlit talks
to it over HTTP. Hosts such as Streamlit Community Cloud only start the Streamlit
server, so for those deployments the same FastAPI app is started on a loopback port
in a daemon thread. If an API is already reachable (local development, or a remote
``SITEPROOF_API_URL``), this module does nothing.

Set ``SITEPROOF_EMBEDDED_API=0`` to disable the embedded server explicitly.
"""

from __future__ import annotations

import os
import threading
import time
from urllib.parse import urlparse

DEFAULT_API_URL = "http://127.0.0.1:8000"
_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}

_lock = threading.Lock()
_started = False


def api_base_url() -> str:
    return os.getenv("SITEPROOF_API_URL", DEFAULT_API_URL).rstrip("/")


def _is_local(url: str) -> bool:
    return (urlparse(url).hostname or "") in _LOCAL_HOSTS


def api_is_reachable(base_url: str, timeout: float = 1.0) -> bool:
    import httpx

    try:
        response = httpx.get(f"{base_url}/docs", timeout=timeout)
    except Exception:
        return False
    return response.status_code < 500


def ensure_api_running() -> None:
    """Start the embedded API once when the UI has no backend to talk to."""
    global _started

    if os.getenv("SITEPROOF_EMBEDDED_API", "1").strip().lower() in {"0", "false", "no", "off"}:
        return
    base_url = api_base_url()
    if not _is_local(base_url):
        return
    if _started or api_is_reachable(base_url):
        return

    with _lock:
        if _started or api_is_reachable(base_url):
            return
        parsed = urlparse(base_url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8000
        try:
            import uvicorn

            from app.api.main import create_app

            server = uvicorn.Server(
                uvicorn.Config(
                    create_app(seed_on_startup=True),
                    host=host,
                    port=port,
                    log_level="warning",
                    access_log=False,
                )
            )
            threading.Thread(target=server.run, name="siteproof-api", daemon=True).start()
        except Exception:
            # Leave the UI to report the real connection error instead of crashing at import.
            return

        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            if api_is_reachable(base_url):
                _started = True
                return
            time.sleep(0.25)
