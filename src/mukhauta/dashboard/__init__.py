"""The dashboard: runs on this computer, for its owner only."""
import secrets
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

PAGE = Path(__file__).parent / "page"
_COOKIE = "mukhauta_dashboard"
_CSP = ("default-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
        "frame-ancestors 'none'; object-src 'none'")


class User(BaseModel):
    user: str


def create_app(vault, key):
    """key: whoever opens the page must have it. The command puts it in the link."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def owner_only(request: Request, call_next):
        path, given = request.url.path, request.query_params.get("key")
        if path == "/" and given is not None and _same(given, key):
            response = RedirectResponse("/", 303)
            response.set_cookie(_COOKIE, key, httponly=True, samesite="strict")
        elif not path.startswith("/assets/") and not _same(request.cookies.get(_COOKIE, ""), key):
            response = JSONResponse({"error": "Open the link that the mukhauta dashboard command printed."}, 403)
        else:
            response = await call_next(request)
        response.headers["Content-Security-Policy"] = _CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not path.startswith("/assets/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # Without this, another website could point its own name at this computer.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.get("/api/overview")
    def overview(app: str = ""):
        return {**vault.totals(app), "people": vault.people(app), "log": vault.log(app)}

    @app.get("/api/log")
    def log(app: str = "", before: int | None = None):
        return {"log": vault.log(app, before)}

    @app.post("/api/find")
    def find(who: User):
        return {"person": vault.person_code(who.user)}

    @app.get("/api/people/{code}")
    def person(code: str):
        data = vault.data_of(code)
        if data is None:
            raise HTTPException(404)
        return {"data": data}

    @app.delete("/api/people/{code}")
    def delete(code: str, history: bool = False):
        receipt = vault.delete_person(code, keep_log=not history)
        if not receipt["key_destroyed"]:
            raise HTTPException(404)
        return receipt

    @app.get("/")
    def page():
        return FileResponse(PAGE / "index.html")

    app.mount("/assets", StaticFiles(directory=PAGE / "assets", check_dir=False))
    return app


def _same(given, key):
    return secrets.compare_digest(given.encode(), key.encode())


def run(port=8484, open_browser=True):
    import socket
    import threading
    import webbrowser

    import uvicorn

    from ..local import home, open_vault

    with socket.socket() as test:
        if test.connect_ex(("127.0.0.1", port)) == 0:
            raise SystemExit(f"Port {port} is already in use. Try: mukhauta dashboard --port {port + 1}")
    key = secrets.token_urlsafe(32)
    link = f"http://127.0.0.1:{port}/?key={key}"
    app = create_app(open_vault(), key)
    print(f"Reading {home()}\nOpen {link}\nPress Ctrl+C to stop.", flush=True)
    if open_browser:
        threading.Timer(1, webbrowser.open, [link]).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
