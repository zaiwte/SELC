"""Módulo de extracción de estudiantes desde Google Sheets para SELC."""

from __future__ import annotations

import csv
import io
import re
from typing import Any

import requests

import config


class GoogleSheetsError(Exception):
    """Error controlado al consultar o procesar una hoja de Google Sheets."""


_URL_ID_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")
_VALID_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{10,}$")


def extract_spreadsheet_id(raw_value: str) -> str:
    """Extrae el ID de hoja de cálculo desde un ID directo o una URL de Google Sheets."""
    cleaned = (raw_value or "").strip()
    match = _URL_ID_RE.search(cleaned)
    if match:
        return match.group(1)
    if _VALID_ID_RE.match(cleaned):
        return cleaned
    raise GoogleSheetsError(
        "El ID de la hoja de cálculo no parece válido. Pega el ID o la URL completa de Google Sheets."
    )


def _collapse_rows(rows: list[list[Any]]) -> list[str]:
    result: list[str] = []
    for row in rows:
        joined = " ".join(str(cell).strip() for cell in row if str(cell).strip())
        result.append(joined)
    return result


def fetch_range_values(spreadsheet_id: str, sheet_name: str, cell_range: str) -> list[str]:
    """Obtiene los valores fila por fila de un rango en Google Sheets."""
    clean_sheet = sheet_name.strip()
    clean_range = cell_range.strip()
    if not clean_sheet or not clean_range:
        raise GoogleSheetsError("El nombre de la hoja y el rango de celdas son obligatorios.")

    if config.GOOGLE_CREDENTIALS_PATH.exists():
        try:
            import gspread

            client = gspread.service_account(filename=str(config.GOOGLE_CREDENTIALS_PATH))
            spreadsheet = client.open_by_key(spreadsheet_id)
            worksheet = spreadsheet.worksheet(clean_sheet)
            rows = worksheet.get(clean_range)
            return _collapse_rows(rows)
        except Exception as exc:
            raise GoogleSheetsError(f"Error leyendo Google Sheets con credenciales locales: {exc}") from exc

    url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq"
    params = {
        "tqx": "out:csv",
        "sheet": clean_sheet,
        "range": clean_range,
        "headers": "0",
    }
    try:
        resp = requests.get(url, params=params, timeout=15)
    except requests.RequestException as exc:
        raise GoogleSheetsError(
            f"No se pudo conectar con Google Sheets (verifica la conexión a internet): {exc}"
        ) from exc

    if resp.status_code in (401, 403):
        raise GoogleSheetsError(
            "Acceso denegado a la hoja de cálculo. Compártela como 'Cualquier persona con el enlace (Lector)' "
            "o configura `data/google_credentials.json`."
        )
    if resp.status_code == 404:
        raise GoogleSheetsError("No se encontró ninguna hoja de cálculo con ese ID.")
    if resp.status_code != 200:
        raise GoogleSheetsError(
            f"Google Sheets devolvió un error (HTTP {resp.status_code}). Verifica el nombre de la hoja y el rango."
        )

    body = resp.text.lstrip()
    lowered = body[:200].lower()
    if lowered.startswith("<!doctype html") or lowered.startswith("<html"):
        raise GoogleSheetsError(
            "La hoja de cálculo es privada. Compártela como 'Cualquier persona con el enlace (Lector)' "
            "o configura `data/google_credentials.json`."
        )

    reader = csv.reader(io.StringIO(resp.text))
    return _collapse_rows(list(reader))


def extract_students_from_ranges(
    spreadsheet_id: str,
    sheet_name: str,
    cedula_range: str,
    name_range: str,
) -> list[dict[str, str]]:
    """Extrae y empareja cédulas y nombres desde dos rangos de Google Sheets."""
    cedulas = fetch_range_values(spreadsheet_id, sheet_name, cedula_range)
    names = fetch_range_values(spreadsheet_id, sheet_name, name_range)

    total_rows = max(len(cedulas), len(names))
    students: list[dict[str, str]] = []
    seen_cedulas: set[str] = set()

    for idx in range(total_rows):
        ced = cedulas[idx].strip() if idx < len(cedulas) else ""
        nom = names[idx].strip() if idx < len(names) else ""
        if not ced and not nom:
            continue
        if not ced or not nom:
            raise GoogleSheetsError(
                f"Datos incompletos en la fila {idx + 1} del rango: "
                f"cédula='{ced}', nombre='{nom}'. Verifica ambos rangos."
            )
        key = ced.lower()
        if key in seen_cedulas:
            continue
        seen_cedulas.add(key)
        students.append({"cedula": ced, "full_name": nom})

    if not students:
        raise GoogleSheetsError(
            "No se encontraron estudiantes con cédula y nombre en los rangos indicados."
        )
    return students
