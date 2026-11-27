"""Web UI (Flask). A thin layer: it parses form input, calls a service, and
renders a template. All rules live in the services, so this layer can be
replaced (desktop UI, REST API) without touching business code.
"""
from __future__ import annotations

import os
from datetime import date
from typing import Optional

from flask import Flask

from ..container import Container, build_container


def create_app(db_path: Optional[str] = None, container: Optional[Container] = None,
               testing: bool = False) -> Flask:
    app = Flask(__name__)
    app.config["SECRET_KEY"] = os.environ.get("CLINIC_SECRET") or os.urandom(16).hex()
    app.config["TESTING"] = testing
    if container is None:
        container = build_container(db_path or os.environ.get("CLINIC_DB", "data/clinic.db"))
    app.extensions["clinic"] = container

    from .routes import bp  # local import avoids a cycle with routes -> current_app

    app.register_blueprint(bp)

    @app.template_filter("dt")
    def _dt(value, fmt="%d %b %Y %H:%M"):
        return value.strftime(fmt) if value else ""

    @app.context_processor
    def _globals():
        return {"today": date.today()}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app
