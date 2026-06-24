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

from anthropic import AsyncAnthropic
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from playwright.async_api import async_playwright
from pydantic import BaseModel

from app import card
from app.agents import orchestrator
from app.guardian import GuardianError, fetch_article
from app.models import CardSpec

load_dotenv()

_STATIC = Path(__file__).resolve().parent.parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    guardian_key = os.environ.get("GUARDIAN_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY is not set (see .env.example).")
    if not guardian_key:
        raise RuntimeError("GUARDIAN_API_KEY is not set (see .env.example).")

    app.state.anthropic = AsyncAnthropic(api_key=api_key)
    app.state.guardian_key = guardian_key

    playwright = await async_playwright().start()
    app.state.playwright = playwright
    app.state.browser = await playwright.chromium.launch(args=["--no-sandbox"])
    try:
        yield
    finally:
        await app.state.browser.close()
        await playwright.stop()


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
    html = card.render_html(spec)
    png = await card.render_png(app.state.browser, html)
    return Response(content=png, media_type="image/png")


# Serve the rest of the static assets (app.js, styles.css).
app.mount("/static", StaticFiles(directory=str(_STATIC)), name="static")
