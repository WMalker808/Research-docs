"""Commissioning-tag coverage dashboard (Flask).

A single-page dashboard that answers one question: what percentage of recent
Guardian content has no commissioning tag? It pages through the Guardian
Content API for a rolling window and renders the headline figure.

Run:

    cp .env.example .env          # add your Guardian key
    pip install -r requirements.txt
    flask --app app run           # or: python app.py

Then open http://127.0.0.1:5000/. Use ?days=N to change the window.
"""

from __future__ import annotations

import os
import time
from dataclasses import asdict

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

from capi import CapiError, fetch_coverage, window_dates

load_dotenv()

app = Flask(__name__)

DEFAULT_DAYS = int(os.getenv("COVERAGE_WINDOW_DAYS", "7"))
MAX_DAYS = 90
CACHE_TTL_SECONDS = int(os.getenv("COVERAGE_CACHE_TTL", "900"))  # 15 min

# Tiny in-process cache: {days: (expires_at, Coverage)}. Keeps a page refresh
# from re-walking the API and burning the daily call budget.
_cache: dict[int, tuple[float, object]] = {}


def _clamp_days(raw: str | None) -> int:
    try:
        days = int(raw) if raw is not None else DEFAULT_DAYS
    except (TypeError, ValueError):
        days = DEFAULT_DAYS
    return max(1, min(days, MAX_DAYS))


def _coverage_for(days: int):
    """Return cached coverage for a window, fetching from CAPI on a miss."""
    now = time.time()
    hit = _cache.get(days)
    if hit and hit[0] > now:
        return hit[1]

    api_key = os.getenv("GUARDIAN_API_KEY", "")
    from_date, to_date = window_dates(days)
    coverage = fetch_coverage(api_key, from_date=from_date, to_date=to_date)
    _cache[days] = (now + CACHE_TTL_SECONDS, coverage)
    return coverage


@app.route("/")
def dashboard():
    days = _clamp_days(request.args.get("days"))
    try:
        coverage = _coverage_for(days)
    except CapiError as exc:
        return render_template("dashboard.html", days=days, error=str(exc)), 200
    return render_template("dashboard.html", days=days, coverage=coverage, error=None)


@app.route("/api/coverage.json")
def coverage_json():
    days = _clamp_days(request.args.get("days"))
    try:
        coverage = _coverage_for(days)
    except CapiError as exc:
        return jsonify(error=str(exc)), 502
    data = asdict(coverage)
    data["missing"] = coverage.missing
    data["missing_pct"] = coverage.missing_pct
    data["with_pct"] = coverage.with_pct
    data["days"] = days
    return jsonify(data)


if __name__ == "__main__":
    app.run(debug=True, port=int(os.getenv("PORT", "5000")))
