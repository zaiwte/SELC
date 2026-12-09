"""Configuración central de SELC (Sistema de Evaluación Local por Chat)."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
UPLOADS_DIR = BASE_DIR / "uploads"
MATERIALS_DIR = UPLOADS_DIR / "materials"
SUBMISSIONS_DIR = UPLOADS_DIR / "submissions"

DB_PATH = Path(os.environ.get("SELC_DB_PATH", str(DATA_DIR / "selc.db")))
GOOGLE_CREDENTIALS_PATH = Path(
    os.environ.get("SELC_GOOGLE_CREDENTIALS", str(DATA_DIR / "google_credentials.json"))
)
ADMIN_PASSWORD = os.environ.get("SELC_ADMIN_PASSWORD", "selc1234")
SECRET_KEY = os.environ.get("SELC_SECRET_KEY", "selc-local-classroom-secret")
HOST = os.environ.get("SELC_HOST", "0.0.0.0")
PORT = int(os.environ.get("SELC_PORT", "5000"))

MAX_UPLOAD_MB = int(os.environ.get("SELC_MAX_UPLOAD_MB", "100"))
