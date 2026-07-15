"""FastAPI application.

Endpoints:
  GET  /              -> the single-page UI
  POST /api/generate  -> URL in; runs the 3-agent pipeline; returns the card
                         spec, the rendered HTML, and the agents' working.
  POST /api/render    -> a card spec in; returns a 1080x1080 PNG.

A single Anthropic client and a single Playwright Chromium instance are created
at startup and reused across requests (see the lifespan handler).
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import capi
from app.guardian import GuardianError, fetch_article
from app.models import CardSpec

# The card studio needs Anthropic + Playwright; the usage dashboard does not.
# Import them lazily so a dashboard-only install (just the CAPI key) still runs.
try:
    from anthropic import AsyncAnthropic

    from app import card
    from app.agents import orchestrator
    from playwright.async_api import async_playwright

    _CARD_STUDIO_AVAILABLE = True
except ImportError:  # pragma: no cover - depends on which extras are installed
    AsyncAnthropic = None  # type: ignore[assignment,misc]
    card = orchestrator = async_playwright = None  # type: ignore[assignment]
    _CARD_STUDIO_AVAILABLE = False

load_dotenv()

_STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    # The CAPI key (CAPI_KEY, or GUARDIAN_API_KEY for backwards compatibility) is
    # the one hard requirement: both the card studio and the usage dashboard need
    # it. The Anthropic key and Chromium are only needed by the card studio, so
    # they're initialised best-effort — the dashboard runs with just the CAPI key.
    guardian_key = os.environ.get("CAPI_KEY") or os.environ.get("GUARDIAN_API_KEY")
    if not guardian_key:
        raise RuntimeError("CAPI_KEY (a Guardian Content API key) is not set (see .env.example).")
    app.state.guardian_key = guardian_key

    # Shared async HTTP client for CAPI calls, reused across requests.
    app.state.http = httpx.AsyncClient(timeout=20.0)

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    app.state.anthropic = (
        AsyncAnthropic(api_key=api_key) if api_key and _CARD_STUDIO_AVAILABLE else None
    )

    app.state.playwright = None
    app.state.browser = None
    if app.state.anthropic is not None:  # only the card studio's PNG export needs a browser
        try:
            app.state.playwright = await async_playwright().start()
            app.state.browser = await app.state.playwright.chromium.launch(
                args=["--no-sandbox"],
            )
        except Exception:  # noqa: BLE001 - dashboard must still boot
            app.state.playwright = app.state.browser = None

    try:
        yield
    finally:
        await app.state.http.aclose()
        if app.state.browser is not None:
            await app.state.browser.close()
        if app.state.playwright is not None:
            await app.state.playwright.stop()


app = FastAPI(title="Guardian → Instagram card", lifespan=lifespan)


class GenerateRequest(BaseModel):
    url: str


class GenerateResponse(BaseModel):
    spec: CardSpec
    html: str
    # The agents' working, surfaced so the UI can show the pipeline.
    working: dict


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(_STATIC / "index.html")


@app.post("/api/generate", response_model=GenerateResponse)
async def generate(req: GenerateRequest) -> GenerateResponse:
    if app.state.anthropic is None:
        raise HTTPException(
            status_code=503,
            detail="Card studio unavailable: ANTHROPIC_API_KEY is not set.",
        )
    try:
        article = await fetch_article(req.url.strip(), app.state.guardian_key)
    except GuardianError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    result = await orchestrator.run_pipeline(app.state.anthropic, article)
    html = card.render_html(result.spec)

    return GenerateResponse(
        spec=result.spec,
        html=html,
        working={
            "source": {
                "title": article.title,
                "section": article.section_name,
                "pillar": article.pillar_name,
            },
            "extractor": result.brief.model_dump(),
            "editor": result.copy.model_dump(),
            "art_director": result.design.model_dump(),
        },
    )


@app.post("/api/render")
async def render(spec: CardSpec) -> Response:
    if app.state.browser is None:
        raise HTTPException(
            status_code=503,
            detail="PNG export unavailable: browser not started (needs ANTHROPIC_API_KEY + Chromium).",
        )
    html = card.render_html(spec)
    png = await card.render_png(app.state.browser, html)
    return Response(content=png, media_type="image/png")


# ---------------------------------------------------------------------------
# Audience usage dashboard — monitors adoption of the tracking/audience/* tag.
# ---------------------------------------------------------------------------
@app.get("/dashboard")
async def dashboard() -> FileResponse:
    return FileResponse(_STATIC / "dashboard.html")


@app.get("/api/usage")
async def usage(window: int = Query(default=90, ge=1, le=365)) -> JSONResponse:
    """Discover the audience tag family and report adoption over ``window`` days."""
    try:
        coverage, usages = await capi.collect_usage(
            app.state.http, app.state.guardian_key, window_days=window,
        )
    except capi.CapiError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    return JSONResponse(capi.build_payload(coverage, usages, window_days=window))


# Serve the rest of the static assets (app.js, styles.css).
app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")
