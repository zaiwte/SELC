"""Pruebas de extremo a extremo para SELC (incluyendo importación desde Google Sheets)."""

from __future__ import annotations

import io
import sqlite3
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
import db
from app import create_app
from google_sheets import GoogleSheetsError, extract_spreadsheet_id


def _fake_gviz_get(url: str, params: dict | None = None, timeout: int = 15):
    """Simula respuestas CSV de Google Sheets gviz para pruebas offline."""
    resp = MagicMock()
    resp.status_code = 200
    cell_range = (params or {}).get("range", "")
    sheet = (params or {}).get("sheet", "")
    if sheet == "Privada":
        resp.text = "<!DOCTYPE html><html><body>Sign in</body></html>"
        return resp
    if cell_range == "B2:B4":
        resp.text = '"30111222"\n"30222333"\n"30333444"\n'
    elif cell_range == "C2:D4":
        resp.text = '"Ana","Torres"\n"Luis","Pérez"\n"María","Gómez"\n'
    elif cell_range == "C2:C3":
        resp.text = '"Ana Torres"\n"Luis Pérez"\n'
    else:
        resp.text = '"SoloUna"\n'
    return resp


class SelcEndToEndTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        tmp_path = Path(self.tmp.name)
        self.orig_materials_dir = config.MATERIALS_DIR
        self.orig_submissions_dir = config.SUBMISSIONS_DIR
        self.orig_creds = config.GOOGLE_CREDENTIALS_PATH
        config.MATERIALS_DIR = tmp_path / "materials"
        config.SUBMISSIONS_DIR = tmp_path / "submissions"
        config.GOOGLE_CREDENTIALS_PATH = tmp_path / "missing_creds.json"
        self.db_path = tmp_path / "test_selc.db"
        self.app = create_app(db_path=self.db_path)
        self.client = self.app.test_client()

    def tearDown(self) -> None:
        config.MATERIALS_DIR = self.orig_materials_dir
        config.SUBMISSIONS_DIR = self.orig_submissions_dir
        config.GOOGLE_CREDENTIALS_PATH = self.orig_creds
        self.tmp.cleanup()

    def chat(self, session_id: str, message: str) -> dict:
        res = self.client.post(
            "/api/chat",
            headers={"X-SELC-Session": session_id},
            json={"message": message},
        )
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return res.get_json()

    def chat_upload(self, session_id: str, filename: str, content: bytes, message: str = "") -> dict:
        res = self.client.post(
            "/api/chat",
            headers={"X-SELC-Session": session_id},
            data={
                "message": message,
                "file": (io.BytesIO(content), filename),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        return res.get_json()

    def test_spreadsheet_id_extraction(self) -> None:
        url = "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms/edit#gid=0"
        self.assertEqual(
            extract_spreadsheet_id(url),
            "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms",
        )
        self.assertEqual(
            extract_spreadsheet_id("1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms"),
            "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms",
        )
        with self.assertRaises(GoogleSheetsError):
            extract_spreadsheet_id("abc")

    @patch("google_sheets.requests.get", side_effect=_fake_gviz_get)
    def test_full_classroom_workflow_with_google_sheets(self, _mock_get: MagicMock) -> None:
        admin_sid = "admin-session"
        stu_sid = "student-session"
        stu2_sid = "student2-session"

        # 0. HTML principal y archivos estáticos cargan offline sin errores
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("SELC", home.get_data(as_text=True))
        css = self.client.get("/static/styles.css")
        self.assertEqual(css.status_code, 200)
        css.close()
        js = self.client.get("/static/app.js")
        self.assertEqual(js.status_code, 200)
        js.close()

        # 1. Autenticación de admin
        bad = self.chat(admin_sid, "/admin incorrecta")
        self.assertEqual(bad["role"], "guest")
        ok = self.chat(admin_sid, f"/admin {config.ADMIN_PASSWORD}")
        self.assertEqual(ok["role"], "admin")

        # 2. Restricción previa: no permite sección ni quizz antes de crear materia
        no_sec = self.chat(admin_sid, "/seccion")
        self.assertIn("primero debes crear una materia", no_sec["reply"].lower())
        no_quiz = self.chat(admin_sid, "/quizz")
        self.assertIn("primero debes crear una materia", no_quiz["reply"].lower())

        # 3. Crear materia y temas (/materia)
        self.chat(admin_sid, "/materia")
        self.chat(admin_sid, "Física")
        self.chat(admin_sid, "Mecánica clásica")
        r = self.chat(admin_sid, "Cinemática, Dinámica")
        self.assertIn("Física", r["reply"])
        self.assertIn("Cinemática", r["reply"])

        # 4. Crear sección 3A importando estudiantes desde Google Sheets (6 pasos)
        s1 = self.chat(admin_sid, "/seccion")
        self.assertIn("año y sección", s1["reply"].lower())
        s2 = self.chat(admin_sid, "3a")
        self.assertIn("ID de la hoja de cálculo", s2["reply"])
        s3 = self.chat(
            admin_sid,
            "https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms/edit",
        )
        self.assertIn("nombre de la hoja", s3["reply"].lower())
        s4 = self.chat(admin_sid, "Hoja 1")
        self.assertIn("cédulas", s4["reply"].lower())
        s5 = self.chat(admin_sid, "B2:B4")
        self.assertIn("nombres y apellidos", s5["reply"].lower())
        s6 = self.chat(admin_sid, "C2:D4")
        self.assertIn("materia", s6["reply"].lower())
        sec_done = self.chat(admin_sid, "1")
        self.assertIn("Sección **3A** creada y asignada a **Física**", sec_done["reply"])
        self.assertIn("**3** (3 nuevos", sec_done["reply"])

        # Verificar que vista_estudiantes_temas ya tiene 3 alumnos x 2 temas = 6 registros
        records = db.list_student_topic_records(db_path=self.db_path)
        self.assertEqual(len(records), 6)
        self.assertEqual(records[0]["anio_seccion"], "3A")
        self.assertEqual(records[0]["materia"], "Física")
        self.assertIsNone(records[0]["nota"])
        self.assertIsNone(records[0]["fecha_evaluacion"])

        # Agregar un tema extra (/tema) debe sincronizar filas nuevas para los 3 alumnos
        self.chat(admin_sid, "/tema")
        self.chat(admin_sid, "1")
        r = self.chat(admin_sid, "Energía")
        self.assertIn("Energía", r["reply"])
        records_after_topic = db.list_student_topic_records(db_path=self.db_path)
        self.assertEqual(len(records_after_topic), 9)

        # 5. Agregar estudiante manualmente (/estudiante en 3 pasos)
        self.chat(admin_sid, "/estudiante")
        self.chat(admin_sid, "Pedro Salas")
        self.chat(admin_sid, "30444555")
        r = self.chat(admin_sid, "3A")
        self.assertIn("Pedro Salas", r["reply"])
        self.assertIn("3A", r["reply"])

        # 6. Crear quiz mixto (Selección múltiple + V/F + Abierta) en Cinemática
        self.chat(admin_sid, "/quizz")
        self.chat(admin_sid, "1")  # Física
        self.chat(admin_sid, "1")  # Cinemática
        self.chat(admin_sid, "Quiz 1 de MRU")
        self.chat(admin_sid, "1")
        self.chat(admin_sid, "¿Cuál es la unidad de velocidad en el SI?")
        self.chat(admin_sid, "m/s; km/h; m/s^2")
        self.chat(admin_sid, "A")
        self.chat(admin_sid, "2")
        self.chat(admin_sid, "2")
        self.chat(admin_sid, "En el MRU la aceleración es cero.")
        self.chat(admin_sid, "V")
        self.chat(admin_sid, "2")
        self.chat(admin_sid, "3")
        self.chat(admin_sid, "Explica brevemente qué es el desplazamiento.")
        self.chat(admin_sid, "6")
        r = self.chat(admin_sid, "guardar")
        self.assertIn("Quiz **#1 — Quiz 1 de MRU** guardado", r["reply"])

        # 7. Subir material de estudio (/material)
        self.chat(admin_sid, "/material")
        self.chat(admin_sid, "1")
        self.chat(admin_sid, "1")
        r = self.chat(admin_sid, "Guía visual de MRU")
        self.assertTrue(r["expect_upload"])
        r = self.chat_upload(admin_sid, "guia_mru.png", b"\x89PNG\r\n\x1a\nfakeimg")
        self.assertEqual(len(r["attachments"]), 1)

        # 8. Acceso de estudiante importada (Ana Torres, 30111222, 3A)
        self.chat(stu_sid, "/acceso")
        self.chat(stu_sid, "Ana Torres")
        self.chat(stu_sid, "30111222")
        r = self.chat(stu_sid, "3A")
        self.assertEqual(r["role"], "student")
        self.assertEqual(r["student"]["full_name"], "Ana Torres")
        self.assertEqual(r["student"]["section_year"], "3A")

        # Sección inexistente debe ser rechazada
        bad_stu = self.chat(stu2_sid, "/acceso Nuevo Alumno, 31999888, 9Z")
        self.assertEqual(bad_stu["role"], "guest")

        # 9. Estudiante revisa material de estudio
        mat_resp = self.chat(stu_sid, "/material")
        self.assertEqual(len(mat_resp["attachments"]), 1)
        dl = self.client.get(mat_resp["attachments"][0]["url"])
        try:
            self.assertEqual(dl.status_code, 200)
        finally:
            dl.close()

        # 10. Estudiante presenta el quiz mixto (/evaluacion)
        self.chat(stu_sid, "/evaluacion")
        self.chat(stu_sid, "1")
        self.chat(stu_sid, "A")  # 2 pts
        self.chat(stu_sid, "V")  # 2 pts
        done = self.chat(stu_sid, "Es el cambio de posición de un cuerpo.")
        self.assertIn("4 / 10", done["reply"])

        # 11. Dentro de /evaluacion elige 'subir' para cargar tarea en Dinámica
        self.chat(stu_sid, "/evaluacion")
        self.chat(stu_sid, "subir")
        self.chat(stu_sid, "1")  # Física
        self.chat(stu_sid, "2")  # Dinámica
        ask_file = self.chat(stu_sid, "Taller práctico Dinámica")
        self.assertTrue(ask_file["expect_upload"])
        sub_done = self.chat_upload(stu_sid, "taller1.pdf", b"%PDF-1.4\n%fake")
        sub_dl = self.client.get(sub_done["attachments"][0]["url"])
        try:
            self.assertEqual(sub_dl.status_code, 200)
        finally:
            sub_dl.close()

        # 12. Admin califica la pregunta abierta y la tarea (/calificar)
        self.chat(admin_sid, "/calificar")
        self.chat(admin_sid, "1")
        self.chat(admin_sid, "5")
        self.chat(admin_sid, "Buena definición")

        self.chat(admin_sid, "/calificar")
        self.chat(admin_sid, "1")
        self.chat(admin_sid, "19")
        self.chat(admin_sid, "Excelente entrega")

        # 13. Verificar en la BD directa (tabla student_topic_records y vista vista_estudiantes_temas)
        today_str = datetime.now().strftime("%Y-%m-%d")
        ana_id = r["student"]["id"]
        ana_rows = db.list_student_topic_records(student_id=ana_id, db_path=self.db_path)
        by_topic = {row["tema"]: row for row in ana_rows}

        self.assertEqual(by_topic["Cinemática"]["ID"], ana_id)
        self.assertEqual(by_topic["Cinemática"]["nombre_apellido"], "Ana Torres")
        self.assertEqual(by_topic["Cinemática"]["cedula"], "30111222")
        self.assertEqual(by_topic["Cinemática"]["anio_seccion"], "3A")
        self.assertEqual(by_topic["Cinemática"]["materia"], "Física")
        self.assertEqual(by_topic["Cinemática"]["nota"], 9.0)
        self.assertEqual(by_topic["Cinemática"]["comentarios"], "Buena definición")
        self.assertEqual(by_topic["Cinemática"]["fecha_evaluacion"], today_str)

        self.assertEqual(by_topic["Dinámica"]["nota"], 19.0)
        self.assertEqual(by_topic["Dinámica"]["comentarios"], "Excelente entrega")
        self.assertEqual(by_topic["Dinámica"]["fecha_evaluacion"], today_str)

        self.assertIsNone(by_topic["Energía"]["nota"])
        self.assertIsNone(by_topic["Energía"]["fecha_evaluacion"])

        # Verificar también consulta SQL directa a la tabla student_topic_records
        conn = sqlite3.connect(str(self.db_path))
        try:
            count_tbl = conn.execute(
                "SELECT COUNT(*) FROM student_topic_records WHERE student_id = ?",
                (ana_id,),
            ).fetchone()[0]
            self.assertEqual(count_tbl, 3)
        finally:
            conn.close()

    @patch("google_sheets.requests.get", side_effect=_fake_gviz_get)
    def test_google_sheets_errors_and_auto_quiz(self, _mock_get: MagicMock) -> None:
        admin_sid = "admin-err"
        stu_sid = "stu-err"

        self.chat(admin_sid, f"/admin {config.ADMIN_PASSWORD}")
        self.chat(admin_sid, "/materia")
        self.chat(admin_sid, "Historia")
        self.chat(admin_sid, "-")
        self.chat(admin_sid, "Edad Media")

        # Hoja privada debe reportar error claro
        self.chat(admin_sid, "/seccion")
        self.chat(admin_sid, "4B")
        self.chat(admin_sid, "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms")
        self.chat(admin_sid, "Privada")
        self.chat(admin_sid, "B2:B4")
        self.chat(admin_sid, "C2:D4")
        err_priv = self.chat(admin_sid, "1")
        self.assertIn("privada", err_priv["reply"].lower())

        # Rangos desalineados (3 cédulas vs 2 nombres) debe reportar fila incompleta
        self.chat(admin_sid, "/seccion")
        self.chat(admin_sid, "4B")
        self.chat(admin_sid, "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms")
        self.chat(admin_sid, "Hoja 1")
        self.chat(admin_sid, "B2:B4")
        self.chat(admin_sid, "C2:C3")
        err_mis = self.chat(admin_sid, "1")
        self.assertIn("incompletos", err_mis["reply"].lower())

        # Creación válida con 4B (solo V/F automático)
        self.chat(admin_sid, "/seccion")
        self.chat(admin_sid, "4B")
        self.chat(admin_sid, "1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgvE2upms")
        self.chat(admin_sid, "Hoja 1")
        self.chat(admin_sid, "B2:B4")
        self.chat(admin_sid, "C2:D4")
        ok_4b = self.chat(admin_sid, "1")
        self.assertIn("Sección **4B**", ok_4b["reply"])

        self.chat(admin_sid, "/quizz")
        self.chat(admin_sid, "1")
        self.chat(admin_sid, "1")
        self.chat(admin_sid, "Quiz rápido")
        self.chat(admin_sid, "2")
        self.chat(admin_sid, "El feudalismo ocurrió en la Edad Media.")
        self.chat(admin_sid, "V")
        self.chat(admin_sid, "10")
        self.chat(admin_sid, "guardar")

        login = self.chat(stu_sid, "/acceso Luis Pérez, 30222333, 4B")
        self.assertEqual(login["role"], "student")
        self.chat(stu_sid, "/evaluacion")
        self.chat(stu_sid, "1")
        done = self.chat(stu_sid, "V")
        self.assertIn("10 / 10", done["reply"])

        luis_rows = db.list_student_topic_records(student_id=login["student"]["id"], db_path=self.db_path)
        self.assertEqual(luis_rows[0]["nota"], 10.0)
        self.assertIn("Quiz 'Quiz rápido' completado", luis_rows[0]["comentarios"])
        self.assertEqual(luis_rows[0]["fecha_evaluacion"], datetime.now().strftime("%Y-%m-%d"))


if __name__ == "__main__":
    unittest.main()
