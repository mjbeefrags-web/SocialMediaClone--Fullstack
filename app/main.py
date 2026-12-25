from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import settings
from .paging import Db
from .routers import activity, auth, comments, discover, me, media, messages, posts, stories, users, ws
from .storage import media_dir, prepare, signed_url

prepare()
app = FastAPI(title="Nocturne")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def safe_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith(("/media/", "/assets/")) and response.status_code in (200, 206, 304):
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


api = APIRouter(prefix="/api")
for module in (auth, me, users, media, posts, comments, discover, stories, messages, activity, ws):
    api.include_router(module.router)


@api.get("/health", tags=["Status"])
def health(db: Db):
    """Answers only when the database does. Hosting checks this before sending visitors to a new version."""
    db.execute(text("select 1"))
    return {"status": "ok"}


app.include_router(api)


class Uploads(StaticFiles):
    """Serves uploads from disk, or sends the browser to a signed link when they are in cloud storage."""

    async def get_response(self, path, scope):
        if settings.media_bucket:
            return RedirectResponse(signed_url(path), 302, headers={"Cache-Control": "private, max-age=3600"})
        return await super().get_response(path, scope)


app.mount("/media", Uploads(directory=media_dir()), name="media")

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    """The built web app. Any other address returns the app itself, which handles its own pages."""
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "Not found")
    file = (DIST / path).resolve()
    if path and file.is_relative_to(DIST) and file.is_file():
        return FileResponse(file)
    if not (DIST / "index.html").is_file():
        raise HTTPException(503, "The web app hasn't been built yet. Run `npm install` and `npm run build` in frontend/.")
    return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
