"""Utilidades compartidas para los flujos del chatbot SELC."""

from __future__ import annotations

import mimetypes
import uuid
from pathlib import Path
from typing import Any

from werkzeug.utils import secure_filename


def make_response(
    reply: str,
    session: dict[str, Any],
    *,
    student: dict[str, Any] | None = None,
    expect_upload: bool = False,
    upload_hint: str | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Construye la respuesta estándar del motor de chat."""
    return {
        "reply": reply,
        "role": session["role"],
        "student": student,
        "expect_upload": expect_upload,
        "upload_hint": upload_hint,
        "attachments": attachments or [],
    }


def parse_choice_index(text: str, items: list[dict[str, Any]], name_key: str = "name") -> dict[str, Any] | None:
    """Permite elegir un elemento de una lista por número (1..N) o por nombre exacto."""
    cleaned = text.strip()
    if cleaned.isdigit():
        idx = int(cleaned) - 1
        if 0 <= idx < len(items):
            return items[idx]
    lowered = cleaned.lower()
    for item in items:
        if str(item.get(name_key, "")).strip().lower() == lowered:
            return item
    return None


def detect_media_kind(filename: str, mime_type: str) -> str:
    """Clasifica el tipo de archivo multimedia para renderizarlo en el chat."""
    ext = Path(filename).suffix.lower()
    if mime_type.startswith("image/") or ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}:
        return "image"
    if mime_type.startswith("video/") or ext in {".mp4", ".webm", ".ogg", ".mov", ".mkv"}:
        return "video"
    if mime_type.startswith("audio/") or ext in {".mp3", ".wav", ".ogg", ".m4a", ".flac"}:
        return "audio"
    if mime_type == "application/pdf" or ext == ".pdf":
        return "pdf"
    return "document"


def save_uploaded_file(uploaded_file: Any, target_dir: Path) -> tuple[str, str, str, str]:
    """Guarda un archivo subido en target_dir con nombre único seguro.

    Retorna (original_name, stored_filename, mime_type, media_kind).
    """
    target_dir.mkdir(parents=True, exist_ok=True)
    original_name = getattr(uploaded_file, "filename", None) or "archivo"
    safe_base = secure_filename(original_name) or "archivo"
    unique_name = f"{uuid.uuid4().hex[:10]}_{safe_base}"
    dest_path = target_dir / unique_name
    uploaded_file.save(str(dest_path))

    mime_type = getattr(uploaded_file, "mimetype", None) or ""
    if not mime_type or mime_type == "application/octet-stream":
        guessed, _ = mimetypes.guess_type(original_name)
        mime_type = guessed or "application/octet-stream"
    media_kind = detect_media_kind(original_name, mime_type)
    return original_name, unique_name, mime_type, media_kind


def format_score(value: float) -> str:
    """Formatea puntajes evitando decimales innecesarios (.0)."""
    rounded = round(float(value), 2)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")
