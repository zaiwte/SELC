"""Motor principal de enrutamiento de comandos del chatbot SELC."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import config
import db
from bot.admin_flows import ADMIN_HELP_TEXT, continue_admin_flow, start_admin_command
from bot.helpers import make_response
from bot.student_flows import (
    STUDENT_HELP_TEXT,
    continue_student_flow,
    start_access_flow,
    start_student_command,
)


GUEST_HELP_TEXT = (
    "¡Hola! Soy **SELC** (Sistema de Evaluación Local por Chat).\n\n"
    "Para comenzar, identifícate según tu rol:\n"
    "- **Estudiante:** escribe `/acceso` (solo te pediré nombre y apellidos, cédula, año y sección como `3A`).\n"
    "- **Profesor (Admin):** escribe `/admin <contraseña>`.\n\n"
    "Escribe `/ayuda` en cualquier momento para ver tus comandos disponibles."
)

COMMAND_ALIASES = {
    "ayuda": "/ayuda",
    "help": "/ayuda",
    "cancelar": "/cancelar",
    "salir": "/salir",
    "logout": "/salir",
    "estado": "/estado",
    "acceso": "/acceso",
    "admin": "/admin",
    "materia": "/materia",
    "tema": "/tema",
    "seccion": "/seccion",
    "sección": "/seccion",
    "estudiante": "/estudiante",
    "quizz": "/quizz",
    "quiz": "/quizz",
    "material": "/material",
    "calificar": "/calificar",
    "evaluacion": "/evaluacion",
    "evaluación": "/evaluacion",
    "evaluaciones": "/evaluacion",
    "subir": "/subir",
    "tarea": "/subir",
    "actividad": "/subir",
    "notas": "/notas",
}


def _parse_command(raw_text: str, allow_bare_alias: bool = True) -> tuple[str | None, str]:
    stripped = raw_text.strip()
    if not stripped:
        return None, ""
    parts = stripped.split(maxsplit=1)
    head = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""
    if head.startswith("/"):
        normalized = COMMAND_ALIASES.get(head.lstrip("/"), head)
        return normalized, arg
    if allow_bare_alias and head in COMMAND_ALIASES:
        return COMMAND_ALIASES[head], arg
    return None, stripped


def handle_message(
    session_id: str,
    message: str,
    uploaded_file: Any = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Procesa un mensaje o archivo enviado al chatbot y retorna la respuesta estructurada."""
    session = db.get_or_create_session(session_id, db_path)
    student = (
        db.get_student_by_id(session["student_id"], db_path)
        if session["role"] == "student" and session["student_id"]
        else None
    )
    if session["role"] == "student" and student is None:
        session["role"] = "guest"
        session["student_id"] = None
        session["flow_state"] = None
        db.save_session(session_id, "guest", None, None, db_path)

    cleaned = (message or "").strip()
    in_flow = session["flow_state"] is not None
    cmd, arg_text = _parse_command(cleaned, allow_bare_alias=not in_flow)

    # Comandos globales que siempre tienen prioridad incluso dentro de un flujo
    if cmd == "/cancelar":
        if session["flow_state"] is not None:
            session["flow_state"] = None
            db.save_session(session_id, session["role"], session["student_id"], None, db_path)
            return make_response("Acción cancelada. ¿En qué más te ayudo?", session, student=student)
        return make_response("No hay ningún flujo activo por cancelar.", session, student=student)

    if cmd == "/salir":
        session["role"] = "guest"
        session["student_id"] = None
        session["flow_state"] = None
        db.save_session(session_id, "guest", None, None, db_path)
        return make_response(
            "Sesión cerrada correctamente.\n\n" + GUEST_HELP_TEXT,
            session,
        )

    if cmd == "/ayuda":
        if session["role"] == "admin":
            return make_response(ADMIN_HELP_TEXT, session)
        if session["role"] == "student" and student:
            return make_response(STUDENT_HELP_TEXT, session, student=student)
        return make_response(GUEST_HELP_TEXT, session)

    if cmd == "/estado":
        if session["role"] == "admin":
            return make_response("Sesión actual: **Profesor (Admin)**.", session)
        if session["role"] == "student" and student:
            return make_response(
                f"Sesión actual: **{student['full_name']}** | Cédula: `{student['cedula']}` | "
                f"Año y sección: **{student['section_year']}**.",
                session,
                student=student,
            )
        return make_response("Sesión actual: **Invitado** (sin identificar).", session)

    # Autenticación de Admin
    if cmd == "/admin":
        if arg_text:
            return _verify_admin_password(arg_text, session, db_path)
        session["flow_state"] = {"flow": "auth_admin", "step": "password"}
        db.save_session(session_id, session["role"], session["student_id"], session["flow_state"], db_path)
        return make_response("Ingresa la contraseña de profesor (Admin):", session, student=student)

    # Identificación de estudiante
    if cmd == "/acceso":
        return start_access_flow(arg_text, session, db_path)

    # Flujo activo en curso
    if session["flow_state"] is not None:
        flow_name = session["flow_state"].get("flow", "")
        if flow_name == "auth_admin":
            return _verify_admin_password(cleaned, session, db_path)
        if flow_name.startswith("admin_") and session["role"] == "admin":
            return continue_admin_flow(cleaned, uploaded_file, session, db_path)
        if flow_name.startswith("student_"):
            return continue_student_flow(cleaned, uploaded_file, session, student, db_path)

    # Si no hay flujo activo, despachar comandos según el rol
    if cmd is not None:
        if session["role"] == "admin":
            resp = start_admin_command(cmd, arg_text, session, db_path)
            if resp is not None:
                return resp
        elif session["role"] == "student" and student is not None:
            resp = start_student_command(cmd, arg_text, session, student, db_path)
            if resp is not None:
                return resp
            if cmd in {"/materia", "/tema", "/seccion", "/estudiante", "/quizz", "/calificar"}:
                return make_response(
                    "Ese comando es exclusivo del profesor (Admin).",
                    session,
                    student=student,
                )
        else:
            if cmd in {"/evaluacion", "/subir", "/notas", "/material"}:
                return make_response(
                    "Primero debes identificarte como estudiante usando `/acceso` (o como profesor con `/admin <clave>`).",
                    session,
                )
            if cmd in {"/materia", "/tema", "/seccion", "/estudiante", "/quizz", "/calificar"}:
                return make_response(
                    "Ese comando requiere acceso de profesor. Usa `/admin <contraseña>`.",
                    session,
                )

    if session["role"] == "admin":
        return make_response(
            "No reconocí ese comando. Escribe `/ayuda` para ver la lista de comandos de profesor.",
            session,
        )
    if session["role"] == "student" and student:
        return make_response(
            "No reconocí ese comando. Escribe `/ayuda` para ver tus comandos de estudiante.",
            session,
            student=student,
        )
    return make_response(
        "No reconocí ese comando.\n\n" + GUEST_HELP_TEXT,
        session,
    )


def _verify_admin_password(
    candidate: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if candidate.strip() == config.ADMIN_PASSWORD:
        session["role"] = "admin"
        session["student_id"] = None
        session["flow_state"] = None
        db.save_session(session["session_id"], "admin", None, None, db_path)
        return make_response(ADMIN_HELP_TEXT, session)

    session["flow_state"] = None
    db.save_session(session["session_id"], session["role"], session["student_id"], None, db_path)
    return make_response("Contraseña de profesor incorrecta.", session)
