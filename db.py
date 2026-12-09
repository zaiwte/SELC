"""Capa de acceso a datos SQLite para SELC."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

import config


def ensure_directories(db_path: Path | None = None) -> None:
    """Asegura que existan los directorios de datos y archivos subidos."""
    target_db = db_path or config.DB_PATH
    target_db.parent.mkdir(parents=True, exist_ok=True)
    config.MATERIALS_DIR.mkdir(parents=True, exist_ok=True)
    config.SUBMISSIONS_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_conn(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Abre una conexión SQLite con foreign keys activadas y filas tipo dict."""
    target_db = db_path or config.DB_PATH
    ensure_directories(target_db)
    conn = sqlite3.connect(str(target_db))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {row["name"] for row in rows}


def _migrate_legacy_sections_and_students(conn: sqlite3.Connection) -> None:
    """Migra tablas heredadas (name/year) al esquema unificado section_year ('3A')."""
    sec_cols = _table_columns(conn, "sections")
    if sec_cols and "section_year" not in sec_cols:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(
            """
            CREATE TABLE sections_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                section_year TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                spreadsheet_id TEXT DEFAULT '',
                sheet_name TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(section_year, subject_id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );
            INSERT INTO sections_new (id, section_year, subject_id, created_at)
            SELECT id, TRIM(year) || TRIM(name), subject_id, created_at FROM sections;
            DROP TABLE sections;
            ALTER TABLE sections_new RENAME TO sections;
            """
        )
        conn.execute("PRAGMA foreign_keys = ON;")

    stu_cols = _table_columns(conn, "students")
    if stu_cols and "section_year" not in stu_cols:
        conn.execute("PRAGMA foreign_keys = OFF;")
        conn.executescript(
            """
            CREATE TABLE students_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                cedula TEXT NOT NULL UNIQUE,
                section_year TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            INSERT INTO students_new (id, full_name, cedula, section_year, created_at)
            SELECT id, full_name, cedula, TRIM(year) || TRIM(section_name), created_at FROM students;
            DROP TABLE students;
            ALTER TABLE students_new RENAME TO students;
            """
        )
        conn.execute("PRAGMA foreign_keys = ON;")


def init_db(db_path: Path | None = None) -> None:
    """Crea todas las tablas y vistas de SELC si no existen."""
    with get_conn(db_path) as conn:
        _migrate_legacy_sections_and_students(conn)
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS subjects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                description TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS topics (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject_id INTEGER NOT NULL,
                name TEXT NOT NULL,
                UNIQUE(subject_id, name),
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS sections (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                section_year TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                spreadsheet_id TEXT DEFAULT '',
                sheet_name TEXT DEFAULT '',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(section_year, subject_id),
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                cedula TEXT NOT NULL UNIQUE,
                section_year TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                topic_id INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                question_order INTEGER NOT NULL,
                question_type TEXT NOT NULL CHECK(question_type IN ('multiple_choice', 'true_false', 'open')),
                prompt TEXT NOT NULL,
                options_json TEXT,
                correct_answer TEXT,
                points REAL NOT NULL DEFAULT 1.0,
                FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                auto_score REAL NOT NULL DEFAULT 0.0,
                manual_score REAL NOT NULL DEFAULT 0.0,
                max_score REAL NOT NULL DEFAULT 0.0,
                status TEXT NOT NULL CHECK(status IN ('completed', 'pending_review', 'graded')),
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                attempt_id INTEGER NOT NULL,
                question_id INTEGER NOT NULL,
                student_answer TEXT NOT NULL,
                is_correct INTEGER,
                points_awarded REAL NOT NULL DEFAULT 0.0,
                teacher_feedback TEXT DEFAULT '',
                FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE CASCADE,
                FOREIGN KEY (question_id) REFERENCES quiz_questions(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS study_materials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                topic_id INTEGER,
                file_name TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                media_kind TEXT NOT NULL,
                uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS submissions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                subject_id INTEGER NOT NULL,
                topic_id INTEGER,
                quiz_id INTEGER,
                title TEXT NOT NULL,
                file_name TEXT NOT NULL,
                stored_path TEXT NOT NULL,
                mime_type TEXT NOT NULL,
                grade REAL,
                feedback TEXT DEFAULT '',
                submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE SET NULL,
                FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS student_topic_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                full_name TEXT NOT NULL,
                cedula TEXT NOT NULL,
                section_year TEXT NOT NULL,
                subject_id INTEGER NOT NULL,
                subject_name TEXT NOT NULL,
                topic_id INTEGER NOT NULL,
                topic_name TEXT NOT NULL,
                comments TEXT DEFAULT '',
                grade REAL,
                evaluated_date TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(student_id, topic_id),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (subject_id) REFERENCES subjects(id) ON DELETE CASCADE,
                FOREIGN KEY (topic_id) REFERENCES topics(id) ON DELETE CASCADE
            );

            CREATE VIEW IF NOT EXISTS vista_estudiantes_temas AS
            SELECT
                student_id AS ID,
                full_name AS nombre_apellido,
                cedula AS cedula,
                section_year AS anio_seccion,
                subject_name AS materia,
                topic_name AS tema,
                comments AS comentarios,
                grade AS nota,
                evaluated_date AS fecha_evaluacion
            FROM student_topic_records
            ORDER BY section_year ASC, full_name ASC, subject_name ASC, topic_name ASC;

            CREATE TABLE IF NOT EXISTS chat_sessions (
                session_id TEXT PRIMARY KEY,
                role TEXT NOT NULL DEFAULT 'guest' CHECK(role IN ('guest', 'admin', 'student')),
                student_id INTEGER,
                flow_state_json TEXT,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL
            );
            """
        )


def _today_str() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _fmt_num(val: float) -> str:
    rounded = round(float(val), 2)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _sync_records_for_student_subject(
    conn: sqlite3.Connection, student_id: int, subject_id: int
) -> None:
    student = conn.execute(
        "SELECT id, full_name, cedula, section_year FROM students WHERE id = ?",
        (student_id,),
    ).fetchone()
    subject = conn.execute(
        "SELECT id, name FROM subjects WHERE id = ?",
        (subject_id,),
    ).fetchone()
    if student is None or subject is None:
        return
    topics = conn.execute(
        "SELECT id, name FROM topics WHERE subject_id = ? ORDER BY id ASC",
        (subject_id,),
    ).fetchall()
    for top in topics:
        conn.execute(
            """
            INSERT OR IGNORE INTO student_topic_records (
                student_id, full_name, cedula, section_year,
                subject_id, subject_name, topic_id, topic_name,
                comments, grade, evaluated_date
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, '', NULL, NULL)
            """,
            (
                student["id"],
                student["full_name"],
                student["cedula"],
                student["section_year"],
                subject["id"],
                subject["name"],
                top["id"],
                top["name"],
            ),
        )


def _sync_records_for_student_all_subjects(conn: sqlite3.Connection, student_id: int) -> None:
    student = conn.execute(
        "SELECT section_year FROM students WHERE id = ?",
        (student_id,),
    ).fetchone()
    if student is None:
        return
    subjects = conn.execute(
        "SELECT DISTINCT subject_id FROM sections WHERE LOWER(section_year) = LOWER(?)",
        (student["section_year"],),
    ).fetchall()
    for row in subjects:
        _sync_records_for_student_subject(conn, student_id, int(row["subject_id"]))


def _sync_records_for_subject_all_students(conn: sqlite3.Connection, subject_id: int) -> None:
    students = conn.execute(
        """
        SELECT DISTINCT st.id
        FROM students st
        JOIN sections sec ON LOWER(sec.section_year) = LOWER(st.section_year)
        WHERE sec.subject_id = ?
        """,
        (subject_id,),
    ).fetchall()
    for row in students:
        _sync_records_for_student_subject(conn, int(row["id"]), subject_id)


# --- Sesiones de chat ---

def get_or_create_session(session_id: str, db_path: Path | None = None) -> dict[str, Any]:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT session_id, role, student_id, flow_state_json FROM chat_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO chat_sessions (session_id, role, student_id, flow_state_json) VALUES (?, 'guest', NULL, NULL)",
                (session_id,),
            )
            return {
                "session_id": session_id,
                "role": "guest",
                "student_id": None,
                "flow_state": None,
            }
        flow_state = json.loads(row["flow_state_json"]) if row["flow_state_json"] else None
        return {
            "session_id": row["session_id"],
            "role": row["role"],
            "student_id": row["student_id"],
            "flow_state": flow_state,
        }


def save_session(
    session_id: str,
    role: str,
    student_id: int | None,
    flow_state: dict[str, Any] | None,
    db_path: Path | None = None,
) -> None:
    flow_json = json.dumps(flow_state, ensure_ascii=False) if flow_state is not None else None
    with get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO chat_sessions (session_id, role, student_id, flow_state_json, updated_at)
            VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(session_id) DO UPDATE SET
                role = excluded.role,
                student_id = excluded.student_id,
                flow_state_json = excluded.flow_state_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session_id, role, student_id, flow_json),
        )


# --- Materias y Temas ---

def create_subject_with_topics(
    name: str,
    description: str,
    topics: list[str],
    db_path: Path | None = None,
) -> tuple[int, list[str]]:
    clean_name = name.strip()
    clean_topics = [t.strip() for t in topics if t.strip()]
    with get_conn(db_path) as conn:
        existing = conn.execute(
            "SELECT id FROM subjects WHERE LOWER(name) = LOWER(?)",
            (clean_name,),
        ).fetchone()
        if existing:
            raise ValueError(f"Ya existe una materia llamada '{clean_name}'.")
        cur = conn.execute(
            "INSERT INTO subjects (name, description) VALUES (?, ?)",
            (clean_name, description.strip()),
        )
        subject_id = int(cur.lastrowid)
        inserted_topics: list[str] = []
        seen_lower: set[str] = set()
        for topic in clean_topics:
            if topic.lower() in seen_lower:
                continue
            seen_lower.add(topic.lower())
            conn.execute(
                "INSERT INTO topics (subject_id, name) VALUES (?, ?)",
                (subject_id, topic),
            )
            inserted_topics.append(topic)
        return subject_id, inserted_topics


def add_topics_to_subject(
    subject_id: int,
    topics: list[str],
    db_path: Path | None = None,
) -> list[str]:
    added: list[str] = []
    with get_conn(db_path) as conn:
        for raw in topics:
            name = raw.strip()
            if not name:
                continue
            exists = conn.execute(
                "SELECT id FROM topics WHERE subject_id = ? AND LOWER(name) = LOWER(?)",
                (subject_id, name),
            ).fetchone()
            if exists is None:
                conn.execute(
                    "INSERT INTO topics (subject_id, name) VALUES (?, ?)",
                    (subject_id, name),
                )
                added.append(name)
        if added:
            _sync_records_for_subject_all_students(conn, subject_id)
    return added


def list_subjects(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT id, name, description FROM subjects ORDER BY id ASC"
        ).fetchall()
        return [dict(r) for r in rows]


def list_topics(subject_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT id, subject_id, name FROM topics WHERE subject_id = ? ORDER BY id ASC",
            (subject_id,),
        ).fetchall()
        return [dict(r) for r in rows]


# --- Secciones e importación desde Google Sheets ---

def create_section_with_students(
    section_year: str,
    subject_id: int,
    students_data: list[dict[str, str]],
    spreadsheet_id: str = "",
    sheet_name: str = "",
    db_path: Path | None = None,
) -> dict[str, int]:
    """Crea (o actualiza) una sección para una materia e importa sus estudiantes."""
    clean_sy = section_year.strip().upper()
    created_students = 0
    existing_students = 0

    with get_conn(db_path) as conn:
        sec_row = conn.execute(
            "SELECT id FROM sections WHERE LOWER(section_year) = LOWER(?) AND subject_id = ?",
            (clean_sy, subject_id),
        ).fetchone()
        if sec_row is None:
            cur = conn.execute(
                """
                INSERT INTO sections (section_year, subject_id, spreadsheet_id, sheet_name)
                VALUES (?, ?, ?, ?)
                """,
                (clean_sy, subject_id, spreadsheet_id.strip(), sheet_name.strip()),
            )
            section_id = int(cur.lastrowid)
        else:
            section_id = int(sec_row["id"])
            conn.execute(
                "UPDATE sections SET spreadsheet_id = ?, sheet_name = ? WHERE id = ?",
                (spreadsheet_id.strip(), sheet_name.strip(), section_id),
            )

        for item in students_data:
            cedula = item["cedula"].strip()
            full_name = item["full_name"].strip()
            existing = conn.execute(
                "SELECT id FROM students WHERE LOWER(cedula) = LOWER(?)",
                (cedula,),
            ).fetchone()
            if existing is None:
                cur = conn.execute(
                    "INSERT INTO students (full_name, cedula, section_year) VALUES (?, ?, ?)",
                    (full_name, cedula, clean_sy),
                )
                student_id = int(cur.lastrowid)
                created_students += 1
            else:
                student_id = int(existing["id"])
                conn.execute(
                    "UPDATE students SET full_name = ?, section_year = ? WHERE id = ?",
                    (full_name, clean_sy, student_id),
                )
                conn.execute(
                    "UPDATE student_topic_records SET full_name = ?, section_year = ? WHERE student_id = ?",
                    (full_name, clean_sy, student_id),
                )
                existing_students += 1
            _sync_records_for_student_all_subjects(conn, student_id)

    return {
        "section_id": section_id,
        "created_students": created_students,
        "existing_students": existing_students,
    }


def list_sections(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT sec.id, sec.section_year, sec.subject_id, sec.spreadsheet_id, sec.sheet_name,
                   sub.name AS subject_name
            FROM sections sec
            JOIN subjects sub ON sub.id = sec.subject_id
            ORDER BY sec.section_year ASC, sub.name ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def section_year_exists(section_year: str, db_path: Path | None = None) -> bool:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT id FROM sections WHERE LOWER(section_year) = LOWER(?) LIMIT 1",
            (section_year.strip(),),
        ).fetchone()
        return row is not None


def get_subjects_for_section_year(
    section_year: str, db_path: Path | None = None
) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT sub.id, sub.name, sub.description
            FROM sections sec
            JOIN subjects sub ON sub.id = sec.subject_id
            WHERE LOWER(sec.section_year) = LOWER(?)
            ORDER BY sub.id ASC
            """,
            (section_year.strip(),),
        ).fetchall()
        return [dict(r) for r in rows]


# --- Estudiantes ---

def create_or_update_student(
    full_name: str,
    cedula: str,
    section_year: str,
    db_path: Path | None = None,
) -> tuple[dict[str, Any], bool]:
    """Registra un estudiante o retorna el existente si ya existe la cédula."""
    clean_cedula = cedula.strip()
    clean_name = full_name.strip()
    clean_sy = section_year.strip().upper()
    with get_conn(db_path) as conn:
        existing = conn.execute(
            "SELECT * FROM students WHERE LOWER(cedula) = LOWER(?)",
            (clean_cedula,),
        ).fetchone()
        if existing:
            return dict(existing), False
        cur = conn.execute(
            "INSERT INTO students (full_name, cedula, section_year) VALUES (?, ?, ?)",
            (clean_name, clean_cedula, clean_sy),
        )
        student_id = int(cur.lastrowid)
        _sync_records_for_student_all_subjects(conn, student_id)
        row = conn.execute(
            "SELECT * FROM students WHERE id = ?", (student_id,)
        ).fetchone()
        return dict(row), True


def get_student_by_id(student_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    with get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        return dict(row) if row else None


def get_student_by_cedula(cedula: str, db_path: Path | None = None) -> dict[str, Any] | None:
    with get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM students WHERE LOWER(cedula) = LOWER(?)",
            (cedula.strip(),),
        ).fetchone()
        return dict(row) if row else None


def list_student_topic_records(
    student_id: int | None = None, db_path: Path | None = None
) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        if student_id is not None:
            rows = conn.execute(
                "SELECT * FROM vista_estudiantes_temas WHERE ID = ?",
                (student_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM vista_estudiantes_temas").fetchall()
        return [dict(r) for r in rows]


# --- Quizzes ---

def create_quiz_with_questions(
    title: str,
    subject_id: int,
    topic_id: int,
    questions: list[dict[str, Any]],
    db_path: Path | None = None,
) -> int:
    if not questions:
        raise ValueError("El quiz debe tener al menos una pregunta.")
    with get_conn(db_path) as conn:
        cur = conn.execute(
            "INSERT INTO quizzes (title, subject_id, topic_id) VALUES (?, ?, ?)",
            (title.strip(), subject_id, topic_id),
        )
        quiz_id = int(cur.lastrowid)
        for idx, q in enumerate(questions, start=1):
            options_json = (
                json.dumps(q["options"], ensure_ascii=False)
                if q.get("options") is not None
                else None
            )
            conn.execute(
                """
                INSERT INTO quiz_questions (
                    quiz_id, question_order, question_type, prompt,
                    options_json, correct_answer, points
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    idx,
                    q["question_type"],
                    q["prompt"],
                    options_json,
                    q.get("correct_answer"),
                    float(q.get("points", 1.0)),
                ),
            )
        return quiz_id


def get_available_quizzes_for_student(
    student_id: int, section_year: str, db_path: Path | None = None
) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT DISTINCT
                q.id, q.title, q.subject_id, q.topic_id,
                sub.name AS subject_name, top.name AS topic_name,
                (SELECT COUNT(*) FROM quiz_questions qq WHERE qq.quiz_id = q.id) AS question_count,
                (SELECT COALESCE(SUM(points), 0) FROM quiz_questions qq WHERE qq.quiz_id = q.id) AS max_points
            FROM quizzes q
            JOIN subjects sub ON sub.id = q.subject_id
            JOIN topics top ON top.id = q.topic_id
            JOIN sections sec ON sec.subject_id = q.subject_id
            WHERE LOWER(sec.section_year) = LOWER(?)
            ORDER BY q.id ASC
            """,
            (section_year.strip(),),
        ).fetchall()
        quizzes = []
        for row in rows:
            item = dict(row)
            attempt = conn.execute(
                """
                SELECT id, auto_score, manual_score, max_score, status, submitted_at
                FROM quiz_attempts
                WHERE quiz_id = ? AND student_id = ?
                ORDER BY id DESC LIMIT 1
                """,
                (item["id"], student_id),
            ).fetchone()
            item["latest_attempt"] = dict(attempt) if attempt else None
            quizzes.append(item)
        return quizzes


def get_quiz_questions(quiz_id: int, db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM quiz_questions WHERE quiz_id = ? ORDER BY question_order ASC",
            (quiz_id,),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["options"] = json.loads(item["options_json"]) if item["options_json"] else []
            result.append(item)
        return result


def save_quiz_attempt(
    quiz_id: int,
    student_id: int,
    answers: list[dict[str, Any]],
    db_path: Path | None = None,
) -> dict[str, Any]:
    questions = get_quiz_questions(quiz_id, db_path)
    q_map = {q["id"]: q for q in questions}
    auto_score = 0.0
    max_score = sum(float(q["points"]) for q in questions)
    has_open = False

    evaluated_rows = []
    for ans in answers:
        q = q_map[ans["question_id"]]
        q_type = q["question_type"]
        raw_ans = str(ans["student_answer"]).strip()
        pts = float(q["points"])
        if q_type in ("multiple_choice", "true_false"):
            expected = (q["correct_answer"] or "").strip().upper()
            actual = raw_ans.upper()
            is_correct = 1 if actual == expected else 0
            awarded = pts if is_correct else 0.0
            auto_score += awarded
            evaluated_rows.append((q["id"], raw_ans, is_correct, awarded))
        else:
            has_open = True
            evaluated_rows.append((q["id"], raw_ans, None, 0.0))

    status = "pending_review" if has_open else "completed"
    eval_date = _today_str()
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO quiz_attempts (quiz_id, student_id, auto_score, manual_score, max_score, status)
            VALUES (?, ?, ?, 0.0, ?, ?)
            """,
            (quiz_id, student_id, auto_score, max_score, status),
        )
        attempt_id = int(cur.lastrowid)
        for q_id, raw_ans, is_correct, awarded in evaluated_rows:
            conn.execute(
                """
                INSERT INTO quiz_answers (attempt_id, question_id, student_answer, is_correct, points_awarded)
                VALUES (?, ?, ?, ?, ?)
                """,
                (attempt_id, q_id, raw_ans, is_correct, awarded),
            )

        quiz_info = conn.execute(
            "SELECT title, subject_id, topic_id FROM quizzes WHERE id = ?",
            (quiz_id,),
        ).fetchone()
        if quiz_info is not None:
            _sync_records_for_student_subject(conn, student_id, int(quiz_info["subject_id"]))
            if has_open:
                comment = (
                    f"Quiz '{quiz_info['title']}': {_fmt_num(auto_score)}/{_fmt_num(max_score)} pts automáticos "
                    "(pendiente revisión abierta)"
                )
            else:
                comment = f"Quiz '{quiz_info['title']}' completado ({_fmt_num(auto_score)}/{_fmt_num(max_score)} pts)"
            conn.execute(
                """
                UPDATE student_topic_records
                SET grade = ?, comments = ?, evaluated_date = ?, updated_at = CURRENT_TIMESTAMP
                WHERE student_id = ? AND topic_id = ?
                """,
                (auto_score, comment, eval_date, student_id, int(quiz_info["topic_id"])),
            )

    return {
        "attempt_id": attempt_id,
        "auto_score": auto_score,
        "max_score": max_score,
        "has_open": has_open,
        "status": status,
    }


def get_student_grades(student_id: int, db_path: Path | None = None) -> dict[str, Any]:
    with get_conn(db_path) as conn:
        quiz_rows = conn.execute(
            """
            SELECT
                qa.id AS attempt_id,
                q.title AS quiz_title,
                sub.name AS subject_name,
                top.name AS topic_name,
                qa.auto_score,
                qa.manual_score,
                (qa.auto_score + qa.manual_score) AS total_score,
                qa.max_score,
                qa.status,
                qa.submitted_at
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            JOIN subjects sub ON sub.id = q.subject_id
            JOIN topics top ON top.id = q.topic_id
            WHERE qa.student_id = ?
            ORDER BY sub.name ASC, top.name ASC, qa.submitted_at DESC
            """,
            (student_id,),
        ).fetchall()

        sub_rows = conn.execute(
            """
            SELECT
                s.id, s.title, s.file_name, s.grade, s.feedback, s.submitted_at,
                sub.name AS subject_name,
                COALESCE(top.name, 'General') AS topic_name
            FROM submissions s
            JOIN subjects sub ON sub.id = s.subject_id
            LEFT JOIN topics top ON top.id = s.topic_id
            WHERE s.student_id = ?
            ORDER BY s.submitted_at DESC
            """,
            (student_id,),
        ).fetchall()
        return {
            "quizzes": [dict(r) for r in quiz_rows],
            "submissions": [dict(r) for r in sub_rows],
        }


# --- Material de Estudio ---

def add_study_material(
    title: str,
    subject_id: int,
    topic_id: int | None,
    file_name: str,
    stored_path: str,
    mime_type: str,
    media_kind: str,
    db_path: Path | None = None,
) -> int:
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO study_materials (
                title, subject_id, topic_id, file_name, stored_path, mime_type, media_kind
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (title.strip(), subject_id, topic_id, file_name, stored_path, mime_type, media_kind),
        )
        return int(cur.lastrowid)


def get_materials_for_subject_ids(
    subject_ids: list[int], db_path: Path | None = None
) -> list[dict[str, Any]]:
    if not subject_ids:
        return []
    placeholders = ",".join("?" for _ in subject_ids)
    with get_conn(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT
                m.id, m.title, m.subject_id, m.topic_id,
                m.file_name, m.stored_path, m.mime_type, m.media_kind, m.uploaded_at,
                sub.name AS subject_name,
                COALESCE(top.name, 'General') AS topic_name
            FROM study_materials m
            JOIN subjects sub ON sub.id = m.subject_id
            LEFT JOIN topics top ON top.id = m.topic_id
            WHERE m.subject_id IN ({placeholders})
            ORDER BY sub.name ASC, m.uploaded_at DESC
            """,
            tuple(subject_ids),
        ).fetchall()
        return [dict(r) for r in rows]


# --- Entregas / Tareas de Estudiantes ---

def add_submission(
    student_id: int,
    subject_id: int,
    topic_id: int | None,
    quiz_id: int | None,
    title: str,
    file_name: str,
    stored_path: str,
    mime_type: str,
    db_path: Path | None = None,
) -> int:
    with get_conn(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO submissions (
                student_id, subject_id, topic_id, quiz_id,
                title, file_name, stored_path, mime_type
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (student_id, subject_id, topic_id, quiz_id, title.strip(), file_name, stored_path, mime_type),
        )
        return int(cur.lastrowid)


# --- Calificación manual (Admin) ---

def list_pending_open_answers(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                ans.id AS answer_id,
                ans.attempt_id,
                ans.student_answer,
                qq.prompt,
                qq.points AS max_points,
                q.title AS quiz_title,
                sub.name AS subject_name,
                st.full_name AS student_name,
                st.cedula,
                st.section_year
            FROM quiz_answers ans
            JOIN quiz_questions qq ON qq.id = ans.question_id
            JOIN quiz_attempts qa ON qa.id = ans.attempt_id
            JOIN quizzes q ON q.id = qa.quiz_id
            JOIN subjects sub ON sub.id = q.subject_id
            JOIN students st ON st.id = qa.student_id
            WHERE qq.question_type = 'open' AND ans.is_correct IS NULL
            ORDER BY qa.submitted_at ASC, ans.id ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def grade_open_answer(
    answer_id: int,
    points_awarded: float,
    feedback: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    eval_date = _today_str()
    with get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT ans.attempt_id, qq.points AS max_points
            FROM quiz_answers ans
            JOIN quiz_questions qq ON qq.id = ans.question_id
            WHERE ans.id = ?
            """,
            (answer_id,),
        ).fetchone()
        if row is None:
            raise ValueError("Respuesta no encontrada.")
        max_pts = float(row["max_points"])
        clamped = max(0.0, min(float(points_awarded), max_pts))
        is_correct = 1 if clamped > 0 else 0
        clean_feedback = feedback.strip()
        conn.execute(
            """
            UPDATE quiz_answers
            SET points_awarded = ?, is_correct = ?, teacher_feedback = ?
            WHERE id = ?
            """,
            (clamped, is_correct, clean_feedback, answer_id),
        )
        attempt_id = int(row["attempt_id"])
        manual_sum_row = conn.execute(
            """
            SELECT COALESCE(SUM(ans.points_awarded), 0) AS manual_total
            FROM quiz_answers ans
            JOIN quiz_questions qq ON qq.id = ans.question_id
            WHERE ans.attempt_id = ? AND qq.question_type = 'open'
            """,
            (attempt_id,),
        ).fetchone()
        remaining = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM quiz_answers ans
            JOIN quiz_questions qq ON qq.id = ans.question_id
            WHERE ans.attempt_id = ? AND qq.question_type = 'open' AND ans.is_correct IS NULL
            """,
            (attempt_id,),
        ).fetchone()["cnt"]
        new_status = "pending_review" if remaining > 0 else "graded"
        manual_total = float(manual_sum_row["manual_total"])
        conn.execute(
            "UPDATE quiz_attempts SET manual_score = ?, status = ? WHERE id = ?",
            (manual_total, new_status, attempt_id),
        )

        attempt_info = conn.execute(
            """
            SELECT qa.student_id, qa.auto_score, qa.max_score, q.title, q.subject_id, q.topic_id
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            WHERE qa.id = ?
            """,
            (attempt_id,),
        ).fetchone()
        if attempt_info is not None:
            student_id = int(attempt_info["student_id"])
            total_score = float(attempt_info["auto_score"]) + manual_total
            _sync_records_for_student_subject(conn, student_id, int(attempt_info["subject_id"]))
            if clean_feedback:
                comment = clean_feedback
            else:
                comment = (
                    f"Quiz '{attempt_info['title']}' calificado "
                    f"({_fmt_num(total_score)}/{_fmt_num(attempt_info['max_score'])} pts)"
                )
            conn.execute(
                """
                UPDATE student_topic_records
                SET grade = ?, comments = ?, evaluated_date = ?, updated_at = CURRENT_TIMESTAMP
                WHERE student_id = ? AND topic_id = ?
                """,
                (total_score, comment, eval_date, student_id, int(attempt_info["topic_id"])),
            )

        return {"attempt_id": attempt_id, "awarded": clamped, "status": new_status}


def list_ungraded_submissions(db_path: Path | None = None) -> list[dict[str, Any]]:
    with get_conn(db_path) as conn:
        rows = conn.execute(
            """
            SELECT
                s.id, s.title, s.file_name, s.stored_path, s.mime_type, s.submitted_at,
                sub.name AS subject_name,
                st.full_name AS student_name, st.cedula, st.section_year
            FROM submissions s
            JOIN subjects sub ON sub.id = s.subject_id
            JOIN students st ON st.id = s.student_id
            WHERE s.grade IS NULL
            ORDER BY s.submitted_at ASC
            """
        ).fetchall()
        return [dict(r) for r in rows]


def grade_submission(
    submission_id: int,
    grade: float,
    feedback: str,
    db_path: Path | None = None,
) -> None:
    eval_date = _today_str()
    clean_feedback = feedback.strip()
    with get_conn(db_path) as conn:
        sub_row = conn.execute(
            "SELECT student_id, subject_id, topic_id, title FROM submissions WHERE id = ?",
            (submission_id,),
        ).fetchone()
        if sub_row is None:
            raise ValueError("Entrega no encontrada.")
        conn.execute(
            "UPDATE submissions SET grade = ?, feedback = ? WHERE id = ?",
            (float(grade), clean_feedback, submission_id),
        )
        if sub_row["topic_id"] is not None:
            student_id = int(sub_row["student_id"])
            _sync_records_for_student_subject(conn, student_id, int(sub_row["subject_id"]))
            comment = clean_feedback or f"Tarea '{sub_row['title']}' calificada"
            conn.execute(
                """
                UPDATE student_topic_records
                SET grade = ?, comments = ?, evaluated_date = ?, updated_at = CURRENT_TIMESTAMP
                WHERE student_id = ? AND topic_id = ?
                """,
                (float(grade), comment, eval_date, student_id, int(sub_row["topic_id"])),
            )
