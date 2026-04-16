"""Flask API exposing signals & health. Bearer-token auth required for /api/*."""

from __future__ import annotations

from collections.abc import Callable
from functools import wraps

from flask import Flask, Response, jsonify, request

from src.database import SignalDatabase


def create_app(db: SignalDatabase, auth_token: str) -> Flask:
    app = Flask(__name__)

    def require_auth(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(*args, **kwargs):
            if not auth_token:
                return jsonify({"error": "dashboard auth token not configured"}), 503
            header = request.headers.get("Authorization", "")
            token = header.removeprefix("Bearer ").strip() if header.startswith("Bearer ") else request.args.get("token", "")
            if token != auth_token:
                return jsonify({"error": "unauthorized"}), 401
            return fn(*args, **kwargs)
        return wrapper

    @app.get("/health")
    def health() -> Response:
        return jsonify({"status": "ok"})

    @app.get("/api/signals")
    @require_auth
    def list_signals() -> Response:
        try:
            limit = max(1, min(500, int(request.args.get("limit", 50))))
        except ValueError:
            limit = 50
        return jsonify(db.list_recent(limit=limit))

    @app.get("/api/open")
    @require_auth
    def list_open() -> Response:
        return jsonify(db.list_open())

    @app.get("/api/equity")
    @require_auth
    def equity() -> Response:
        return jsonify({"equity": db.latest_equity()})

    return app
