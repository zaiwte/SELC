"""Flujos guiados del rol Estudiante y acceso en SELC."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import config
import db
from bot.helpers import (
    format_score,
    make_response,
    parse_choice_index,
    save_uploaded_file,
)


STUDENT_HELP_TEXT = (
    "**Comandos de Estudiante:**\n"
    "- `/evaluacion` — Ver y responder quizzes disponibles (y subir tareas/actividades)\n"
    "- `/subir` — Cargar archivo de actividad o tarea\n"
    "- `/notas` — Ver tus notas por materia y tema\n"
    "- `/material` — Ver y descargar material de estudio de tu materia\n"
    "- `/cancelar` — Cancelar la acción actual\n"
    "- `/salir` — Cerrar tu sesión"
)


def _clear_flow(session: dict[str, Any], db_path: Path | None) -> None:
    session["flow_state"] = None
    db.save_session(session["session_id"], session["role"], session["student_id"], None, db_path)


def _set_flow(session: dict[str, Any], flow_state: dict[str, Any], db_path: Path | None) -> None:
    session["flow_state"] = flow_state
    db.save_session(session["session_id"], session["role"], session["student_id"], flow_state, db_path)


def _format_question(q: dict[str, Any], index: int, total: int) -> str:
    header = f"**Pregunta {index} de {total}** ({format_score(q['points'])} pts)\n{q['prompt']}\n"
    q_type = q["question_type"]
    if q_type == "multiple_choice":
        letters = "ABCDEF"
        opts = "\n".join(f"- **{letters[i]})** {opt}" for i, opt in enumerate(q["options"]))
        valid = ", ".join(letters[: len(q["options"])])
        return f"{header}\n{opts}\n\nResponde con la letra ({valid}):"
    if q_type == "true_false":
        return f"{header}\nResponde `V` (Verdadero) o `F` (Falso):"
    return f"{header}\nEscribe tu respuesta abierta:"


def _normalize_section_year(raw: str) -> str:
    return raw.strip().upper().replace(" ", "")


def _complete_student_login(
    full_name: str,
    cedula: str,
    section_year: str,
    session: dict[str, Any],
    db_path: Path | None,
) -> dict[str, Any]:
    clean_sy = _normalize_section_year(section_year)
    existing = db.get_student_by_cedula(cedula, db_path)
    if existing:
        if existing["section_year"].strip().lower() != clean_sy.lower():
            _clear_flow(session, db_path)
            return make_response(
                f"La cédula `{cedula}` está registrada en **{existing['section_year']}**, "
                f"pero ingresaste **{clean_sy}**. Verifica tus datos o usa `/acceso` nuevamente.",
                session,
            )
        student = existing
        note = ""
    else:
        if not db.section_year_exists(clean_sy, db_path):
            _clear_flow(session, db_path)
            return make_response(
                f"La sección **{clean_sy}** aún no existe o no tiene materias asignadas.\n"
                "Pide al profesor que la cree primero con `/seccion`, o verifica tus datos con `/acceso`.",
                session,
            )
        student, _ = db.create_or_update_student(full_name, cedula, clean_sy, db_path)
        note = " (registro guardado automáticamente)"

    session["role"] = "student"
    session["student_id"] = student["id"]
    session["flow_state"] = None
    db.save_session(session["session_id"], "student", student["id"], None, db_path)

    subjects = db.get_subjects_for_section_year(student["section_year"], db_path)
    subj_text = ", ".join(s["name"] for s in subjects) if subjects else "Sin materias asignadas aún"

    return make_response(
        f"¡Bienvenido/a, **{student['full_name']}**{note}!\n"
        f"- ID: `{student['id']}` | Cédula: `{student['cedula']}`\n"
        f"- Año y sección: **{student['section_year']}**\n"
        f"- Materias asignadas: {subj_text}\n\n"
        f"{STUDENT_HELP_TEXT}",
        session,
        student=student,
    )


def _try_parse_inline_access(raw_text: str) -> tuple[str, str, str] | None:
    parts = [p.strip() for p in raw_text.replace(";", ",").split(",") if p.strip()]
    if len(parts) == 3:
        return parts[0], parts[1], parts[2]
    if len(parts) == 4:
        # Soporta "Nombre, Cedula, A, 3" o "Nombre, Cedula, 3, A"
        sy = f"{parts[3]}{parts[2]}" if parts[3][:1].isdigit() and not parts[2][:1].isdigit() else f"{parts[2]}{parts[3]}"
        return parts[0], parts[1], sy
    return None


def start_access_flow(
    arg_text: str,
    session: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Inicia la identificación de estudiante (por pasos o en una sola línea)."""
    if arg_text:
        parsed = _try_parse_inline_access(arg_text)
        if parsed is not None:
            return _complete_student_login(parsed[0], parsed[1], parsed[2], session, db_path)

    _set_flow(session, {"flow": "student_acceso", "step": "full_name"}, db_path)
    return make_response(
        "**Identificación de Estudiante**\n"
        "Paso 1/3: Escribe tu **nombre y apellidos** "
        "(o envía todo junto: `Nombre Apellido, Cédula, 3A`):",
        session,
    )


def start_student_command(
    cmd: str,
    arg_text: str,
    session: dict[str, Any],
    student: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Ejecuta comandos disponibles para un estudiante autenticado."""
    if cmd in {"/evaluacion", "/evaluación", "/evaluaciones"}:
        quizzes = db.get_available_quizzes_for_student(
            student["id"], student["section_year"], db_path
        )
        lines = ["**Evaluaciones disponibles**"]
        if quizzes:
            for idx, q in enumerate(quizzes, start=1):
                attempt = q["latest_attempt"]
                if attempt:
                    total = float(attempt["auto_score"]) + float(attempt["manual_score"])
                    status_lbl = (
                        "Pendiente revisión abierta"
                        if attempt["status"] == "pending_review"
                        else "Completado"
                    )
                    tag = f"Ya presentado: {format_score(total)}/{format_score(attempt['max_score'])} ({status_lbl})"
                else:
                    tag = f"Disponible ({q['question_count']} preg. · {format_score(q['max_points'])} pts)"
                lines.append(
                    f"{idx}. **{q['title']}** — {q['subject_name']} / _{q['topic_name']}_ · {tag}"
                )
            lines.append("\nEscribe el **número del quiz** que deseas responder, o escribe `subir` para cargar un archivo de actividad o tarea.")
        else:
            lines.append("No hay quizzes disponibles todavía para tu año y sección.")
            lines.append("\nPuedes escribir `subir` (o usar `/subir`) para cargar un archivo de actividad o tarea.")
        _set_flow(session, {"flow": "student_evaluacion", "step": "pick_quiz", "quizzes": quizzes}, db_path)
        return make_response("\n".join(lines), session, student=student)

    if cmd in {"/subir", "/tarea", "/actividad"}:
        return _begin_upload_flow(session, student, db_path)

    if cmd == "/notas":
        grades = db.get_student_grades(student["id"], db_path)
        lines = [f"**Notas de {student['full_name']}** ({student['section_year']})"]
        if grades["quizzes"]:
            lines.append("\n**Quizzes:**")
            for g in grades["quizzes"]:
                status_map = {
                    "completed": "Completado",
                    "pending_review": "Pendiente pregunta abierta",
                    "graded": "Calificado",
                }
                lines.append(
                    f"- **{g['subject_name']}** ({g['topic_name']}) — _{g['quiz_title']}_: "
                    f"**{format_score(g['total_score'])}/{format_score(g['max_score'])}** "
                    f"[{status_map.get(g['status'], g['status'])}]"
                )
        else:
            lines.append("\nAún no has presentado quizzes.")

        if grades["submissions"]:
            lines.append("\n**Actividades y tareas entregadas:**")
            for s in grades["submissions"]:
                grade_str = format_score(s["grade"]) if s["grade"] is not None else "Sin calificar"
                fb = f" — Observación: _{s['feedback']}_" if s["feedback"] else ""
                lines.append(
                    f"- **{s['subject_name']}** ({s['topic_name']}) — _{s['title']}_ (`{s['file_name']}`): "
                    f"**{grade_str}**{fb}"
                )
        return make_response("\n".join(lines), session, student=student)

    if cmd == "/material":
        subjects = db.get_subjects_for_section_year(student["section_year"], db_path)
        if not subjects:
            return make_response("No tienes materias asignadas aún.", session, student=student)
        materials = db.get_materials_for_subject_ids([s["id"] for s in subjects], db_path)
        if not materials:
            return make_response(
                "Aún no hay material de estudio cargado para tus materias.",
                session,
                student=student,
            )
        lines = ["**Material de estudio disponible:**"]
        attachments = []
        for idx, m in enumerate(materials, start=1):
            lines.append(
                f"{idx}. **{m['title']}** — {m['subject_name']} ({m['topic_name']}) [`{m['file_name']}`]"
            )
            attachments.append(
                {
                    "title": m["title"],
                    "file_name": m["file_name"],
                    "url": f"/files/materials/{m['stored_path']}",
                    "media_kind": m["media_kind"],
                    "mime_type": m["mime_type"],
                    "subject": m["subject_name"],
                    "topic": m["topic_name"],
                }
            )
        return make_response("\n".join(lines), session, student=student, attachments=attachments)

    return None


def _begin_upload_flow(
    session: dict[str, Any], student: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    subjects = db.get_subjects_for_section_year(student["section_year"], db_path)
    if not subjects:
        _clear_flow(session, db_path)
        return make_response(
            "No tienes materias asignadas todavía para entregar tareas.",
            session,
            student=student,
        )
    subj_list = "\n".join(f"{i}. {s['name']}" for i, s in enumerate(subjects, start=1))
    _set_flow(session, {"flow": "student_subir", "step": "pick_subject", "subjects": subjects}, db_path)
    return make_response(
        "**Cargar archivo de actividad o tarea**\n"
        "Paso 1/4: Elige el número o nombre de la materia:\n"
        f"{subj_list}",
        session,
        student=student,
    )


def continue_student_flow(
    text: str,
    uploaded_file: Any,
    session: dict[str, Any],
    student: dict[str, Any] | None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Continúa el flujo guiado del estudiante o invitado en identificación."""
    state = session["flow_state"]
    flow = state["flow"]
    step = state["step"]
    cleaned = text.strip()

    if flow == "student_acceso":
        return _handle_acceso_flow(step, state, cleaned, session, db_path)

    if student is None:
        _clear_flow(session, db_path)
        return make_response("Tu sesión de estudiante expiró. Escribe `/acceso` para identificarte.", session)

    if flow == "student_evaluacion":
        return _handle_evaluacion_flow(step, state, cleaned, session, student, db_path)
    if flow == "student_subir":
        return _handle_subir_flow(step, state, cleaned, uploaded_file, session, student, db_path)

    _clear_flow(session, db_path)
    return make_response("Flujo reiniciado. Escribe `/ayuda` para ver los comandos.", session, student=student)


def _handle_acceso_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "full_name":
        if not text:
            return make_response("Escribe tu nombre y apellidos:", session)
        parsed = _try_parse_inline_access(text)
        if parsed is not None:
            return _complete_student_login(parsed[0], parsed[1], parsed[2], session, db_path)
        state["full_name"] = text
        state["step"] = "cedula"
        _set_flow(session, state, db_path)
        return make_response("Paso 2/3: Escribe tu **número de cédula**:", session)

    if step == "cedula":
        if not text:
            return make_response("Escribe tu número de cédula:", session)
        state["cedula"] = text
        state["step"] = "section_year"
        _set_flow(session, state, db_path)
        return make_response("Paso 3/3: Escribe tu **año y sección** (ejemplo: `3A`, `4B`):", session)

    if step == "section_year":
        if not text:
            return make_response("Escribe tu año y sección (ej. `3A`):", session)
        return _complete_student_login(
            state["full_name"], state["cedula"], text, session, db_path
        )

    return make_response("Paso inválido.", session)


def _handle_evaluacion_flow(
    step: str,
    state: dict[str, Any],
    text: str,
    session: dict[str, Any],
    student: dict[str, Any],
    db_path: Path | None,
) -> dict[str, Any]:
    if step == "pick_quiz":
        if text.lower() in {"subir", "tarea", "archivo", "actividad"}:
            return _begin_upload_flow(session, student, db_path)

        quizzes = state["quizzes"]
        if not quizzes:
            _clear_flow(session, db_path)
            return make_response("No hay quizzes disponibles. Escribe `/subir` si deseas entregar una tarea.", session, student=student)

        chosen = parse_choice_index(text, quizzes, name_key="title")
        if chosen is None:
            return make_response(
                "Elige el número de un quiz de la lista, escribe `subir` para cargar una tarea, o `/cancelar`:",
                session,
                student=student,
            )
        questions = db.get_quiz_questions(chosen["id"], db_path)
        if not questions:
            _clear_flow(session, db_path)
            return make_response("Este quiz no tiene preguntas configuradas.", session, student=student)

        state["quiz"] = chosen
        state["questions"] = questions
        state["current_index"] = 0
        state["answers"] = []
        state["step"] = "answer_question"
        _set_flow(session, state, db_path)
        first_prompt = _format_question(questions[0], 1, len(questions))
        return make_response(
            f"Iniciando **{chosen['title']}** ({chosen['subject_name']} — {chosen['topic_name']})\n\n{first_prompt}",
            session,
            student=student,
        )

    if step == "answer_question":
        questions = state["questions"]
        idx = state["current_index"]
        current_q = questions[idx]
        q_type = current_q["question_type"]

        if q_type == "multiple_choice":
            letters = "ABCDEF"[: len(current_q["options"])]
            choice = text.strip().upper().rstrip(").:")
            if choice not in letters or len(choice) != 1:
                return make_response(
                    f"Respuesta no válida. Escribe una letra entre: {', '.join(letters)}",
                    session,
                    student=student,
                )
            recorded_answer = choice
        elif q_type == "true_false":
            norm = text.strip().upper()
            if norm in {"V", "VERDADERO", "T", "TRUE"}:
                recorded_answer = "V"
            elif norm in {"F", "FALSO", "FALSE"}:
                recorded_answer = "F"
            else:
                return make_response("Respuesta no válida. Escribe `V` (Verdadero) o `F` (Falso):", session, student=student)
        else:
            if not text:
                return make_response("Escribe tu respuesta para esta pregunta:", session, student=student)
            recorded_answer = text

        state["answers"].append({"question_id": current_q["id"], "student_answer": recorded_answer})
        next_idx = idx + 1
        if next_idx < len(questions):
            state["current_index"] = next_idx
            _set_flow(session, state, db_path)
            return make_response(
                _format_question(questions[next_idx], next_idx + 1, len(questions)),
                session,
                student=student,
            )

        # Finalizó el quiz
        quiz = state["quiz"]
        result = db.save_quiz_attempt(quiz["id"], student["id"], state["answers"], db_path)
        _clear_flow(session, db_path)
        summary = (
            f"**¡Quiz '{quiz['title']}' completado!**\n"
            f"- Puntaje automático obtenido: **{format_score(result['auto_score'])} / {format_score(result['max_score'])}** pts\n"
        )
        if result["has_open"]:
            summary += "- Estado: **Pendiente de revisión** (contiene preguntas abiertas que el profesor calificará con `/calificar`)."
        else:
            summary += "- Estado: **Calificado automáticamente**."
        summary += "\n\nPuedes consultar tu historial con `/notas`."
        return make_response(summary, session, student=student)

    return make_response("Paso inválido.", session, student=student)


def _handle_subir_flow(
    step: str,
    state: dict[str, Any],
    text: str,
    uploaded_file: Any,
    session: dict[str, Any],
    student: dict[str, Any],
    db_path: Path | None,
) -> dict[str, Any]:
    if step == "pick_subject":
        subjects = state["subjects"]
        chosen = parse_choice_index(text, subjects)
        if chosen is None:
            subj_list = "\n".join(f"{i}. {s['name']}" for i, s in enumerate(subjects, start=1))
            return make_response(
                f"Opción no válida. Elige el número o nombre de la materia:\n{subj_list}",
                session,
                student=student,
            )
        state["subject_id"] = chosen["id"]
        state["subject_name"] = chosen["name"]
        topics = db.list_topics(chosen["id"], db_path)
        if not topics:
            state["topic_id"] = None
            state["topic_name"] = "General"
            state["step"] = "title"
            _set_flow(session, state, db_path)
            return make_response(
                f"Materia: **{chosen['name']}**.\nPaso 3/4: Escribe el **título** de tu actividad o tarea:",
                session,
                student=student,
            )
        state["step"] = "pick_topic"
        _set_flow(session, state, db_path)
        topic_list = "\n".join(f"{i}. {t['name']}" for i, t in enumerate(topics, start=1))
        return make_response(
            f"Materia: **{chosen['name']}**\nPaso 2/4: Elige el número del tema (o `0` si es general):\n"
            f"0. General\n{topic_list}",
            session,
            student=student,
        )

    if step == "pick_topic":
        topics = db.list_topics(state["subject_id"], db_path)
        if text in {"0", "general"}:
            state["topic_id"] = None
            state["topic_name"] = "General"
        else:
            chosen = parse_choice_index(text, topics)
            if chosen is None:
                topic_list = "\n".join(f"{i}. {t['name']}" for i, t in enumerate(topics, start=1))
                return make_response(
                    f"Opción no válida. Elige `0` o un número:\n0. General\n{topic_list}",
                    session,
                    student=student,
                )
            state["topic_id"] = chosen["id"]
            state["topic_name"] = chosen["name"]
        state["step"] = "title"
        _set_flow(session, state, db_path)
        return make_response("Paso 3/4: Escribe el **título** de tu actividad o tarea:", session, student=student)

    if step == "title":
        if not text:
            return make_response("El título no puede estar vacío:", session, student=student)
        state["title"] = text
        state["step"] = "await_file"
        _set_flow(session, state, db_path)
        return make_response(
            "Paso 4/4: Adjunta ahora tu archivo de tarea o actividad con el botón **📎** y presiona Enviar.",
            session,
            student=student,
            expect_upload=True,
            upload_hint=f"Adjuntar entrega: {text}",
        )

    if step == "await_file":
        if uploaded_file is None:
            return make_response(
                "Aún no has adjuntado ningún archivo. Selecciona el archivo con **📎** y presiona Enviar (o escribe `/cancelar`).",
                session,
                student=student,
                expect_upload=True,
                upload_hint=f"Adjuntar entrega: {state['title']}",
            )
        original_name, stored_name, mime_type, media_kind = save_uploaded_file(
            uploaded_file, config.SUBMISSIONS_DIR
        )
        db.add_submission(
            student["id"],
            state["subject_id"],
            state["topic_id"],
            None,
            state["title"],
            original_name,
            stored_name,
            mime_type,
            db_path,
        )
        title = state["title"]
        subject_name = state["subject_name"]
        topic_name = state["topic_name"]
        _clear_flow(session, db_path)
        return make_response(
            f"¡Entrega **{title}** cargada correctamente!\n"
            f"- Materia: {subject_name} ({topic_name})\n"
            f"- Archivo: `{original_name}`\n\n"
            "El profesor podrá revisarla y calificarla.",
            session,
            student=student,
            attachments=[
                {
                    "title": title,
                    "file_name": original_name,
                    "url": f"/files/submissions/{stored_name}",
                    "media_kind": media_kind,
                    "mime_type": mime_type,
                    "subject": subject_name,
                    "topic": topic_name,
                }
            ],
        )

    return make_response("Paso inválido.", session, student=student)
