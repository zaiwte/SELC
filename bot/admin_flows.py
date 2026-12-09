"""Flujos guiados del rol Admin (profesor) en SELC."""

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
from google_sheets import (
    GoogleSheetsError,
    extract_spreadsheet_id,
    extract_students_from_ranges,
)


ADMIN_HELP_TEXT = (
    "**Modo Profesor (Admin) activo**\n\n"
    "Comandos disponibles:\n"
    "- `/materia` — Crear una materia y sus temas (primer paso obligatorio)\n"
    "- `/tema` — Agregar temas nuevos a una materia existente\n"
    "- `/seccion` — Crear una sección (ej. `3A`), importar alumnos desde Google Sheets y asignarle una materia\n"
    "- `/estudiante` — Registrar un estudiante manualmente\n"
    "- `/quizz` — Crear un quiz para una materia y tema específico\n"
    "- `/material` — Subir material de estudio (archivos, imágenes, videos, PDF)\n"
    "- `/calificar` — Calificar preguntas abiertas y tareas entregadas\n"
    "- `/cancelar` — Cancelar el flujo actual\n"
    "- `/salir` — Cerrar sesión de profesor\n\n"
    "Nota: Para editar, eliminar o visualizar registros directamente en la base de datos, "
    "utiliza un editor de SQLite sobre `data/selc.db` (tabla `student_topic_records` o vista `vista_estudiantes_temas`)."
)


def _format_subject_list(subjects: list[dict[str, Any]]) -> str:
    return "\n".join(f"{i}. {s['name']}" for i, s in enumerate(subjects, start=1))


def _format_topic_list(topics: list[dict[str, Any]]) -> str:
    return "\n".join(f"{i}. {t['name']}" for i, t in enumerate(topics, start=1))


def _clear_flow(session: dict[str, Any], db_path: Path | None) -> None:
    session["flow_state"] = None
    db.save_session(session["session_id"], session["role"], session["student_id"], None, db_path)


def _set_flow(session: dict[str, Any], flow_state: dict[str, Any], db_path: Path | None) -> None:
    session["flow_state"] = flow_state
    db.save_session(session["session_id"], session["role"], session["student_id"], flow_state, db_path)


def start_admin_command(
    cmd: str,
    arg_text: str,
    session: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Inicia un comando exclusivo del profesor. Retorna None si el comando no es de admin."""
    if cmd == "/materia":
        _set_flow(session, {"flow": "admin_materia", "step": "name"}, db_path)
        return make_response(
            "**Crear nueva materia**\nPaso 1/3: Escribe el nombre de la materia (ej. `Matemática`).",
            session,
        )

    if cmd == "/tema":
        subjects = db.list_subjects(db_path)
        if not subjects:
            return make_response(
                "Primero debes crear una materia con `/materia`.",
                session,
            )
        _set_flow(session, {"flow": "admin_tema", "step": "pick_subject"}, db_path)
        return make_response(
            "**Agregar temas a una materia**\n"
            "Elige el número o nombre de la materia:\n"
            f"{_format_subject_list(subjects)}",
            session,
        )

    if cmd == "/seccion":
        subjects = db.list_subjects(db_path)
        if not subjects:
            return make_response(
                "No puedes crear una sección todavía: primero debes crear una materia y sus temas usando `/materia`.",
                session,
            )
        _set_flow(session, {"flow": "admin_seccion", "step": "section_year"}, db_path)
        return make_response(
            "**Crear nueva sección e importar alumnos desde Google Sheets**\n"
            "Paso 1/6: Escribe el **año y sección** (ejemplo: `3A`, `4B`):",
            session,
        )

    if cmd == "/estudiante":
        _set_flow(session, {"flow": "admin_estudiante", "step": "full_name"}, db_path)
        return make_response(
            "**Agregar estudiante**\nPaso 1/3: Escribe el **nombre y apellidos** del estudiante.",
            session,
        )

    if cmd == "/quizz":
        subjects = db.list_subjects(db_path)
        if not subjects:
            return make_response(
                "No puedes crear un quiz todavía: primero debes crear una materia y sus temas usando `/materia`.",
                session,
            )
        _set_flow(session, {"flow": "admin_quizz", "step": "pick_subject"}, db_path)
        return make_response(
            "**Crear nuevo quiz**\n"
            "Paso 1: Elige el número o nombre de la materia:\n"
            f"{_format_subject_list(subjects)}",
            session,
        )

    if cmd == "/material":
        subjects = db.list_subjects(db_path)
        if not subjects:
            return make_response(
                "Primero debes crear una materia con `/materia` antes de cargar material de estudio.",
                session,
            )
        _set_flow(session, {"flow": "admin_material", "step": "pick_subject"}, db_path)
        return make_response(
            "**Agregar material de estudio**\n"
            "Paso 1/4: Elige el número o nombre de la materia:\n"
            f"{_format_subject_list(subjects)}",
            session,
        )

    if cmd == "/calificar":
        pending_open = db.list_pending_open_answers(db_path)
        pending_subs = db.list_ungraded_submissions(db_path)
        if not pending_open and not pending_subs:
            return make_response(
                "No hay preguntas abiertas ni tareas pendientes por calificar.",
                session,
            )
        items: list[dict[str, Any]] = []
        lines: list[str] = ["**Pendientes por calificar**\nElige el número del elemento que deseas calificar:"]
        idx = 1
        for ans in pending_open:
            items.append({"kind": "open_answer", "data": ans})
            lines.append(
                f"{idx}. [Pregunta abierta] **{ans['student_name']}** ({ans['section_year']}) | "
                f"{ans['subject_name']} — _{ans['quiz_title']}_ (Máx: {format_score(ans['max_points'])} pts)"
            )
            idx += 1
        for sub in pending_subs:
            items.append({"kind": "submission", "data": sub})
            lines.append(
                f"{idx}. [Tarea/Archivo] **{sub['student_name']}** ({sub['section_year']}) | "
                f"{sub['subject_name']} — _{sub['title']}_ (`{sub['file_name']}`)"
            )
            idx += 1
        _set_flow(session, {"flow": "admin_calificar", "step": "pick_item", "items": items}, db_path)
        return make_response("\n".join(lines), session)

    return None


def continue_admin_flow(
    text: str,
    uploaded_file: Any,
    session: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Procesa el siguiente paso dentro de un flujo guiado de Admin."""
    state = session["flow_state"]
    flow = state["flow"]
    step = state["step"]
    cleaned = text.strip()

    if flow == "admin_materia":
        return _handle_materia_flow(step, state, cleaned, session, db_path)
    if flow == "admin_tema":
        return _handle_tema_flow(step, state, cleaned, session, db_path)
    if flow == "admin_seccion":
        return _handle_seccion_flow(step, state, cleaned, session, db_path)
    if flow == "admin_estudiante":
        return _handle_estudiante_flow(step, state, cleaned, session, db_path)
    if flow == "admin_quizz":
        return _handle_quizz_flow(step, state, cleaned, session, db_path)
    if flow == "admin_material":
        return _handle_material_flow(step, state, cleaned, uploaded_file, session, db_path)
    if flow == "admin_calificar":
        return _handle_calificar_flow(step, state, cleaned, session, db_path)

    _clear_flow(session, db_path)
    return make_response("Flujo desconocido reiniciado. Escribe `/ayuda` para ver los comandos.", session)


# --- Implementación de cada flujo ---

def _handle_materia_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "name":
        if not text:
            return make_response("El nombre de la materia no puede estar vacío. Escríbelo nuevamente:", session)
        state["name"] = text
        state["step"] = "description"
        _set_flow(session, state, db_path)
        return make_response(
            f"Materia: **{text}**.\nPaso 2/3: Escribe una descripción breve (o escribe `-` para omitir):",
            session,
        )

    if step == "description":
        state["description"] = "" if text in {"-", "ninguna", "omitir", ""} else text
        state["step"] = "topics"
        _set_flow(session, state, db_path)
        return make_response(
            "Paso 3/3: Escribe los **temas** de esta materia separados por comas "
            "(ej. `Ecuaciones, Funciones, Vectores`):",
            session,
        )

    if step == "topics":
        topics = [t.strip() for t in text.split(",") if t.strip()]
        if not topics:
            return make_response(
                "Debes indicar al menos un tema separado por comas (ej. `Tema 1, Tema 2`):",
                session,
            )
        try:
            _, inserted = db.create_subject_with_topics(state["name"], state["description"], topics, db_path)
        except ValueError as exc:
            _clear_flow(session, db_path)
            return make_response(f"No se pudo crear la materia: {exc}", session)
        _clear_flow(session, db_path)
        topics_str = ", ".join(f"`{t}`" for t in inserted)
        return make_response(
            f"Materia **{state['name']}** creada correctamente con los temas: {topics_str}.\n\n"
            "Ahora ya puedes crear una sección (`/seccion`) o un quiz (`/quizz`).",
            session,
        )
    return make_response("Paso inválido.", session)


def _handle_tema_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "pick_subject":
        subjects = db.list_subjects(db_path)
        chosen = parse_choice_index(text, subjects)
        if chosen is None:
            return make_response(
                "Opción no válida. Elige el número o nombre exacto de la materia:\n"
                f"{_format_subject_list(subjects)}",
                session,
            )
        state["subject_id"] = chosen["id"]
        state["subject_name"] = chosen["name"]
        state["step"] = "topics"
        _set_flow(session, state, db_path)
        existing = db.list_topics(chosen["id"], db_path)
        existing_str = ", ".join(t["name"] for t in existing) if existing else "Ninguno aún"
        return make_response(
            f"Materia seleccionada: **{chosen['name']}** (temas actuales: {existing_str}).\n"
            "Escribe los nuevos temas separados por comas:",
            session,
        )

    if step == "topics":
        topics = [t.strip() for t in text.split(",") if t.strip()]
        if not topics:
            return make_response("Escribe al menos un tema válido:", session)
        added = db.add_topics_to_subject(state["subject_id"], topics, db_path)
        _clear_flow(session, db_path)
        if not added:
            return make_response("Esos temas ya existían en la materia.", session)
        return make_response(
            f"Temas agregados a **{state['subject_name']}**: {', '.join(f'`{t}`' for t in added)}.",
            session,
        )
    return make_response("Paso inválido.", session)


def _handle_seccion_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "section_year":
        clean_sy = text.strip().upper().replace(" ", "")
        if not clean_sy:
            return make_response("Escribe un año y sección válido (ejemplo: `3A`, `4B`):", session)
        state["section_year"] = clean_sy
        state["step"] = "spreadsheet_id"
        _set_flow(session, state, db_path)
        return make_response(
            f"Año y sección: **{clean_sy}**.\n"
            "Paso 2/6: Escribe el **ID de la hoja de cálculo de Google** (o pega la URL completa):",
            session,
        )

    if step == "spreadsheet_id":
        try:
            sheet_id = extract_spreadsheet_id(text)
        except GoogleSheetsError as exc:
            return make_response(f"{exc}\nInténtalo de nuevo (o `/cancelar`):", session)
        state["spreadsheet_id"] = sheet_id
        state["step"] = "sheet_name"
        _set_flow(session, state, db_path)
        return make_response(
            f"ID registrado: `{sheet_id}`.\n"
            "Paso 3/6: Escribe el **nombre de la hoja** (pestaña) en Google Sheets (ej. `Hoja 1`, `3A`):",
            session,
        )

    if step == "sheet_name":
        if not text:
            return make_response("El nombre de la hoja no puede estar vacío:", session)
        state["sheet_name"] = text
        state["step"] = "cedula_range"
        _set_flow(session, state, db_path)
        return make_response(
            f"Hoja: **{text}**.\n"
            "Paso 4/6: Escribe el **rango de celdas para las cédulas** (ej. `B2:B35`):",
            session,
        )

    if step == "cedula_range":
        if not text:
            return make_response("Escribe el rango de celdas para las cédulas (ej. `B2:B35`):", session)
        state["cedula_range"] = text.upper()
        state["step"] = "name_range"
        _set_flow(session, state, db_path)
        return make_response(
            f"Rango de cédulas: `{state['cedula_range']}`.\n"
            "Paso 5/6: Escribe el **rango de celdas para nombres y apellidos** (ej. `C2:C35` o `C2:D35`):",
            session,
        )

    if step == "name_range":
        if not text:
            return make_response("Escribe el rango de celdas para nombres y apellidos (ej. `C2:C35`):", session)
        state["name_range"] = text.upper()
        state["step"] = "pick_subject"
        _set_flow(session, state, db_path)
        subjects = db.list_subjects(db_path)
        return make_response(
            f"Rango de nombres: `{state['name_range']}`.\n"
            "Paso 6/6: Elige el número o nombre de la **materia** que verá esta sección:\n"
            f"{_format_subject_list(subjects)}",
            session,
        )

    if step == "pick_subject":
        subjects = db.list_subjects(db_path)
        chosen = parse_choice_index(text, subjects)
        if chosen is None:
            return make_response(
                "Materia no válida. Elige un número o nombre de la lista:\n"
                f"{_format_subject_list(subjects)}",
                session,
            )
        try:
            students_data = extract_students_from_ranges(
                state["spreadsheet_id"],
                state["sheet_name"],
                state["cedula_range"],
                state["name_range"],
            )
        except GoogleSheetsError as exc:
            _clear_flow(session, db_path)
            return make_response(
                f"No se pudieron extraer los alumnos de Google Sheets:\n{exc}",
                session,
            )

        summary = db.create_section_with_students(
            section_year=state["section_year"],
            subject_id=chosen["id"],
            students_data=students_data,
            spreadsheet_id=state["spreadsheet_id"],
            sheet_name=state["sheet_name"],
            db_path=db_path,
        )
        section_year = state["section_year"]
        _clear_flow(session, db_path)
        topics = db.list_topics(chosen["id"], db_path)
        topics_count = len(topics)
        return make_response(
            f"Sección **{section_year}** creada y asignada a **{chosen['name']}**.\n"
            f"- Estudiantes extraídos de Google Sheets: **{len(students_data)}** "
            f"({summary['created_students']} nuevos, {summary['existing_students']} existentes actualizados/vinculados)\n"
            f"- Registros académicos inicializados en `data/selc.db` para **{topics_count}** tema(s) "
            "(visibles en `student_topic_records` y `vista_estudiantes_temas`).",
            session,
        )
    return make_response("Paso inválido.", session)


def _handle_estudiante_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "full_name":
        if not text:
            return make_response("El nombre y apellidos no pueden estar vacíos:", session)
        state["full_name"] = text
        state["step"] = "cedula"
        _set_flow(session, state, db_path)
        return make_response("Paso 2/3: Escribe el **número de cédula** del estudiante:", session)

    if step == "cedula":
        if not text:
            return make_response("Escribe una cédula válida:", session)
        if db.get_student_by_cedula(text, db_path):
            _clear_flow(session, db_path)
            return make_response(f"Ya existe un estudiante registrado con la cédula `{text}`.", session)
        state["cedula"] = text
        state["step"] = "section_year"
        _set_flow(session, state, db_path)
        sections = db.list_sections(db_path)
        hint = ""
        if sections:
            unique_sy = sorted({s["section_year"] for s in sections})
            hint = f"\nSecciones creadas: {', '.join(f'`{sy}`' for sy in unique_sy)}"
        return make_response(
            f"Paso 3/3: Escribe el **año y sección** del estudiante (ej. `3A`, `4B`):{hint}",
            session,
        )

    if step == "section_year":
        clean_sy = text.strip().upper().replace(" ", "")
        if not clean_sy:
            return make_response("Escribe el año y sección (ej. `3A`):", session)
        student, created = db.create_or_update_student(
            state["full_name"], state["cedula"], clean_sy, db_path
        )
        _clear_flow(session, db_path)
        if not created:
            return make_response(f"La cédula `{state['cedula']}` ya estaba registrada.", session)
        warning = ""
        if not db.section_year_exists(student["section_year"], db_path):
            warning = (
                "\n\nAviso: Ese año y sección aún no tiene materias asignadas. "
                "Recuerda crearla con `/seccion`."
            )
        return make_response(
            f"Estudiante registrado:\n"
            f"- ID: `{student['id']}`\n"
            f"- Nombre: **{student['full_name']}**\n"
            f"- Cédula: `{student['cedula']}`\n"
            f"- Año y sección: **{student['section_year']}**{warning}",
            session,
        )
    return make_response("Paso inválido.", session)


def _handle_quizz_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "pick_subject":
        subjects = db.list_subjects(db_path)
        chosen = parse_choice_index(text, subjects)
        if chosen is None:
            return make_response(
                "Materia no válida. Elige un número o nombre de la lista:\n"
                f"{_format_subject_list(subjects)}",
                session,
            )
        topics = db.list_topics(chosen["id"], db_path)
        if not topics:
            _clear_flow(session, db_path)
            return make_response(
                f"La materia **{chosen['name']}** no tiene temas aún. Agrega temas primero con `/tema`.",
                session,
            )
        state["subject_id"] = chosen["id"]
        state["subject_name"] = chosen["name"]
        state["step"] = "pick_topic"
        _set_flow(session, state, db_path)
        return make_response(
            f"Materia: **{chosen['name']}**\nPaso 2: Elige el número o nombre del **tema**:\n"
            f"{_format_topic_list(topics)}",
            session,
        )

    if step == "pick_topic":
        topics = db.list_topics(state["subject_id"], db_path)
        chosen = parse_choice_index(text, topics)
        if chosen is None:
            return make_response(
                "Tema no válido. Elige un número o nombre de la lista:\n"
                f"{_format_topic_list(topics)}",
                session,
            )
        state["topic_id"] = chosen["id"]
        state["topic_name"] = chosen["name"]
        state["step"] = "title"
        _set_flow(session, state, db_path)
        return make_response(
            f"Tema: **{chosen['name']}**\nPaso 3: Escribe el **título del quiz** (ej. `Quiz 1: Conceptos básicos`):",
            session,
        )

    if step == "title":
        if not text:
            return make_response("Escribe un título válido para el quiz:", session)
        state["title"] = text
        state["questions"] = []
        state["step"] = "question_type"
        _set_flow(session, state, db_path)
        return make_response(
            f"Quiz: **{text}**.\nAhora agreguemos las preguntas.\n"
            "Elige el tipo de pregunta #1:\n"
            "1. Selección múltiple\n"
            "2. Verdadero / Falso\n"
            "3. Respuesta abierta",
            session,
        )

    if step == "question_type":
        lowered = text.lower()
        if lowered in {"guardar", "fin", "terminar", "listo"}:
            if not state["questions"]:
                return make_response("Debes agregar al menos 1 pregunta antes de guardar el quiz.", session)
            quiz_id = db.create_quiz_with_questions(
                state["title"], state["subject_id"], state["topic_id"], state["questions"], db_path
            )
            count = len(state["questions"])
            total_pts = sum(float(q["points"]) for q in state["questions"])
            title = state["title"]
            subject_name = state["subject_name"]
            topic_name = state["topic_name"]
            _clear_flow(session, db_path)
            return make_response(
                f"Quiz **#{quiz_id} — {title}** guardado correctamente.\n"
                f"- Materia: {subject_name}\n"
                f"- Tema: {topic_name}\n"
                f"- Preguntas: {count} ({format_score(total_pts)} pts en total)",
                session,
            )

        type_map = {
            "1": "multiple_choice",
            "multiple": "multiple_choice",
            "seleccion": "multiple_choice",
            "selección": "multiple_choice",
            "2": "true_false",
            "vf": "true_false",
            "v/f": "true_false",
            "3": "open",
            "abierta": "open",
        }
        q_type = type_map.get(lowered)
        if not q_type:
            extra = " o escribe `guardar` para finalizar" if state["questions"] else ""
            return make_response(
                f"Elige `1` (Selección múltiple), `2` (Verdadero/Falso) o `3` (Respuesta abierta){extra}:",
                session,
            )
        state["current_q"] = {"question_type": q_type}
        state["step"] = "question_prompt"
        _set_flow(session, state, db_path)
        num = len(state["questions"]) + 1
        return make_response(f"Pregunta #{num}: Escribe el enunciado de la pregunta:", session)

    if step == "question_prompt":
        if not text:
            return make_response("El enunciado no puede estar vacío:", session)
        state["current_q"]["prompt"] = text
        q_type = state["current_q"]["question_type"]
        if q_type == "multiple_choice":
            state["step"] = "mc_options"
            _set_flow(session, state, db_path)
            return make_response(
                "Escribe las opciones separadas por punto y coma `;` (ej. `París; Madrid; Roma; Berlín`):",
                session,
            )
        if q_type == "true_false":
            state["step"] = "tf_correct"
            _set_flow(session, state, db_path)
            return make_response("¿Cuál es la respuesta correcta? Escribe `V` (Verdadero) o `F` (Falso):", session)
        state["current_q"]["options"] = None
        state["current_q"]["correct_answer"] = None
        state["step"] = "question_points"
        _set_flow(session, state, db_path)
        return make_response("¿Cuántos puntos vale esta pregunta abierta? (ej. `2` o `-` para 1 punto):", session)

    if step == "mc_options":
        raw_opts = [o.strip() for o in text.replace("|", ";").split(";") if o.strip()]
        if len(raw_opts) < 2 or len(raw_opts) > 6:
            return make_response("Indica entre 2 y 6 opciones separadas por `;`:", session)
        letters = "ABCDEF"
        cleaned_opts = []
        for idx, opt in enumerate(raw_opts):
            # Quita prefijos como "A) " o "a. " si el usuario ya los escribió
            if len(opt) > 2 and opt[0].upper() == letters[idx] and opt[1] in {")", ".", ":"}:
                opt = opt[2:].strip()
            cleaned_opts.append(opt)
        state["current_q"]["options"] = cleaned_opts
        state["step"] = "mc_correct"
        _set_flow(session, state, db_path)
        preview = "\n".join(f"- **{letters[i]})** {opt}" for i, opt in enumerate(cleaned_opts))
        valid_letters = ", ".join(letters[: len(cleaned_opts)])
        return make_response(
            f"Opciones registradas:\n{preview}\n\nIndica la letra de la respuesta correcta ({valid_letters}):",
            session,
        )

    if step == "mc_correct":
        letters = "ABCDEF"[: len(state["current_q"]["options"])]
        choice = text.upper().rstrip(").:")
        if choice not in letters or len(choice) != 1:
            return make_response(f"Letra inválida. Escribe una de: {', '.join(letters)}", session)
        state["current_q"]["correct_answer"] = choice
        state["step"] = "question_points"
        _set_flow(session, state, db_path)
        return make_response("¿Cuántos puntos vale esta pregunta? (escribe un número o `-` para 1 punto):", session)

    if step == "tf_correct":
        norm = text.strip().upper()
        if norm in {"V", "VERDADERO", "T", "TRUE"}:
            ans = "V"
        elif norm in {"F", "FALSO", "FALSE"}:
            ans = "F"
        else:
            return make_response("Respuesta inválida. Escribe `V` o `F`:", session)
        state["current_q"]["options"] = ["Verdadero", "Falso"]
        state["current_q"]["correct_answer"] = ans
        state["step"] = "question_points"
        _set_flow(session, state, db_path)
        return make_response("¿Cuántos puntos vale esta pregunta? (escribe un número o `-` para 1 punto):", session)

    if step == "question_points":
        if text in {"-", ""}:
            pts = 1.0
        else:
            try:
                pts = float(text.replace(",", "."))
                if pts <= 0:
                    raise ValueError
            except ValueError:
                return make_response("Ingresa un número positivo válido (ej. `1`, `2.5`) o `-` para 1 punto:", session)
        state["current_q"]["points"] = pts
        state["questions"].append(state.pop("current_q"))
        state["step"] = "question_type"
        _set_flow(session, state, db_path)
        count = len(state["questions"])
        return make_response(
            f"Pregunta #{count} agregada ({format_score(pts)} pts).\n\n"
            f"Elige el tipo para la pregunta #{count + 1} (`1` Selección múltiple, `2` V/F, `3` Abierta) "
            "o escribe `guardar` para terminar y guardar el quiz:",
            session,
        )

    return make_response("Paso inválido.", session)


def _handle_material_flow(
    step: str,
    state: dict[str, Any],
    text: str,
    uploaded_file: Any,
    session: dict[str, Any],
    db_path: Path | None,
) -> dict[str, Any]:
    if step == "pick_subject":
        subjects = db.list_subjects(db_path)
        chosen = parse_choice_index(text, subjects)
        if chosen is None:
            return make_response(
                "Materia no válida. Elige un número o nombre de la lista:\n"
                f"{_format_subject_list(subjects)}",
                session,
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
                f"Materia: **{chosen['name']}** (General).\nPaso 3/4: Escribe un **título** para el material de estudio:",
                session,
            )
        state["step"] = "pick_topic"
        _set_flow(session, state, db_path)
        return make_response(
            f"Materia: **{chosen['name']}**\nPaso 2/4: Elige el número del tema (o `0` para material general de la materia):\n"
            f"0. General (toda la materia)\n{_format_topic_list(topics)}",
            session,
        )

    if step == "pick_topic":
        topics = db.list_topics(state["subject_id"], db_path)
        if text in {"0", "general"}:
            state["topic_id"] = None
            state["topic_name"] = "General"
        else:
            chosen = parse_choice_index(text, topics)
            if chosen is None:
                return make_response(
                    "Opción no válida. Elige `0` o un número de tema:\n"
                    f"0. General\n{_format_topic_list(topics)}",
                    session,
                )
            state["topic_id"] = chosen["id"]
            state["topic_name"] = chosen["name"]
        state["step"] = "title"
        _set_flow(session, state, db_path)
        return make_response("Paso 3/4: Escribe un **título** descriptivo para este material de estudio:", session)

    if step == "title":
        if not text:
            return make_response("El título no puede estar vacío:", session)
        state["title"] = text
        state["step"] = "await_file"
        _set_flow(session, state, db_path)
        return make_response(
            f"Paso 4/4: Adjunta ahora el archivo (imagen, video, audio, PDF o documento) con el botón **📎** y presiona Enviar.",
            session,
            expect_upload=True,
            upload_hint=f"Adjuntar material: {text}",
        )

    if step == "await_file":
        if uploaded_file is None:
            return make_response(
                "Aún no has adjuntado ningún archivo. Usa el botón **📎** para seleccionar un archivo y presiona Enviar (o escribe `/cancelar`).",
                session,
                expect_upload=True,
                upload_hint=f"Adjuntar material: {state['title']}",
            )
        original_name, stored_name, mime_type, media_kind = save_uploaded_file(uploaded_file, config.MATERIALS_DIR)
        db.add_study_material(
            state["title"],
            state["subject_id"],
            state["topic_id"],
            original_name,
            stored_name,
            mime_type,
            media_kind,
            db_path,
        )
        title = state["title"]
        subject_name = state["subject_name"]
        topic_name = state["topic_name"]
        _clear_flow(session, db_path)
        attachment = {
            "title": title,
            "file_name": original_name,
            "url": f"/files/materials/{stored_name}",
            "media_kind": media_kind,
            "mime_type": mime_type,
            "subject": subject_name,
            "topic": topic_name,
        }
        return make_response(
            f"Material de estudio **{title}** cargado correctamente para **{subject_name}** ({topic_name}).",
            session,
            attachments=[attachment],
        )

    return make_response("Paso inválido.", session)


def _handle_calificar_flow(
    step: str, state: dict[str, Any], text: str, session: dict[str, Any], db_path: Path | None
) -> dict[str, Any]:
    if step == "pick_item":
        items = state["items"]
        if not text.isdigit() or not (1 <= int(text) <= len(items)):
            return make_response(f"Elige un número entre `1` y `{len(items)}` (o `/cancelar`):", session)
        selected = items[int(text) - 1]
        state["selected"] = selected
        state["step"] = "grade"
        _set_flow(session, state, db_path)
        data = selected["data"]
        if selected["kind"] == "open_answer":
            return make_response(
                f"**Evaluando respuesta abierta**\n"
                f"- Estudiante: **{data['student_name']}** ({data['cedula']})\n"
                f"- Quiz: {data['quiz_title']}\n"
                f"- Pregunta: _{data['prompt']}_\n"
                f"- Respuesta del estudiante:\n> {data['student_answer']}\n\n"
                f"Indica el puntaje otorgado (de `0` a `{format_score(data['max_points'])}`):",
                session,
            )
        att = {
            "title": data["title"],
            "file_name": data["file_name"],
            "url": f"/files/submissions/{data['stored_path']}",
            "media_kind": "document",
            "mime_type": data["mime_type"],
            "subject": data["subject_name"],
            "topic": "Entrega",
        }
        return make_response(
            f"**Evaluando tarea entregada**\n"
            f"- Estudiante: **{data['student_name']}** ({data['cedula']})\n"
            f"- Materia: {data['subject_name']}\n"
            f"- Título: _{data['title']}_\n\n"
            "Ingresa la calificación numérica (ej. `18` o `9.5`):",
            session,
            attachments=[att],
        )

    if step == "grade":
        try:
            grade_val = float(text.replace(",", "."))
            if grade_val < 0:
                raise ValueError
        except ValueError:
            return make_response("Ingresa un número válido mayor o igual a 0:", session)
        selected = state["selected"]
        if selected["kind"] == "open_answer":
            max_pts = float(selected["data"]["max_points"])
            if grade_val > max_pts:
                return make_response(
                    f"El puntaje máximo para esta pregunta es `{format_score(max_pts)}`. Ingresa un valor menor o igual:",
                    session,
                )
        state["grade_val"] = grade_val
        state["step"] = "feedback"
        _set_flow(session, state, db_path)
        return make_response("Escribe un comentario/observación para el estudiante (o `-` para omitir):", session)

    if step == "feedback":
        feedback = "" if text in {"-", "ninguno", "omitir", ""} else text
        selected = state["selected"]
        grade_val = state["grade_val"]
        if selected["kind"] == "open_answer":
            result = db.grade_open_answer(selected["data"]["answer_id"], grade_val, feedback, db_path)
            _clear_flow(session, db_path)
            return make_response(
                f"Calificación guardada: **{format_score(result['awarded'])} pts** "
                f"(estado del intento: `{result['status']}`).",
                session,
            )
        db.grade_submission(selected["data"]["id"], grade_val, feedback, db_path)
        _clear_flow(session, db_path)
        return make_response(
            f"Tarea calificada con **{format_score(grade_val)}**.",
            session,
        )

    return make_response("Paso inválido.", session)
