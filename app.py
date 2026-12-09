"""Servidor web Flask para SELC (Sistema de Evaluación Local por Chat)."""

from __future__ import annotations

import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request, send_from_directory

import config
import db
from bot.admin_flows import ADMIN_HELP_TEXT
from bot.engine import GUEST_HELP_TEXT, handle_message
from bot.student_flows import STUDENT_HELP_TEXT


def create_app(db_path: Path | None = None) -> Flask:
    """Crea y configura la aplicación Flask de SELC."""
    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
    target_db = Path(db_path) if db_path else config.DB_PATH
    app.config["DB_PATH"] = target_db

    db.init_db(target_db)

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.get("/api/session")
    def get_session_info():
        session_id = request.headers.get("X-SELC-Session") or uuid.uuid4().hex
        session = db.get_or_create_session(session_id, app.config["DB_PATH"])
        student = None
        welcome = GUEST_HELP_TEXT
        if session["role"] == "admin":
            welcome = ADMIN_HELP_TEXT
        elif session["role"] == "student" and session["student_id"]:
            student = db.get_student_by_id(session["student_id"], app.config["DB_PATH"])
            if student:
                welcome = (
                    f"Sesión activa: **{student['full_name']}** "
                    f"({student['section_year']}).\n\n{STUDENT_HELP_TEXT}"
                )
        return jsonify(
            {
                "session_id": session_id,
                "role": session["role"],
                "student": student,
                "welcome": welcome,
            }
        )

    @app.post("/api/chat")
    def chat():
        session_id = request.headers.get("X-SELC-Session") or request.form.get("session_id")
        if not session_id:
            session_id = uuid.uuid4().hex

        uploaded_file = None
        if request.content_type and "multipart/form-data" in request.content_type:
            message = request.form.get("message", "")
            file_obj = request.files.get("file")
            if file_obj and file_obj.filename:
                uploaded_file = file_obj
        else:
            payload = request.get_json(silent=True) or {}
            message = payload.get("message", "")

        if not str(message).strip() and uploaded_file is None:
            return jsonify({"error": "Escribe un comando o adjunta un archivo."}), 400

        result = handle_message(
            session_id=session_id,
            message=str(message),
            uploaded_file=uploaded_file,
            db_path=app.config["DB_PATH"],
        )
        result["session_id"] = session_id
        return jsonify(result)

    @app.get("/files/<category>/<path:filename>")
    def serve_file(category: str, filename: str):
        if category == "materials":
            directory = config.MATERIALS_DIR
        elif category == "submissions":
            directory = config.SUBMISSIONS_DIR
        else:
            return jsonify({"error": "Categoría no válida."}), 404
        return send_from_directory(str(directory), filename)

    return app


if __name__ == "__main__":
    application = create_app()
    print(f"SELC iniciado localmente en http://127.0.0.1:{config.PORT}")
    print(f"Para el aula en red local, usa la IP de este equipo en el puerto {config.PORT}")
    application.run(host=config.HOST, port=config.PORT, debug=False)
