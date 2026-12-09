# SELC — Sistema de Evaluación Local por Chat

**SELC** es una aplicación web local diseñada para aulas de clase **sin necesidad de conexión a internet**. Permite al profesor gestionar materias, temas, secciones, evaluaciones y material de estudio, y a los estudiantes identificarse, consultar material de apoyo, presentar quizzes y entregar tareas, todo mediante una interfaz conversacional tipo chatbot en el navegador.

---

## Tabla de contenidos

1. [Descripción general](#descripción-general)
2. [Características principales](#características-principales)
3. [Cómo funciona la aplicación](#cómo-funciona-la-aplicación)
4. [Estructura del proyecto](#estructura-del-proyecto)
5. [Requisitos previos](#requisitos-previos)
6. [Instalación local](#instalación-local)
7. [Cómo ejecutarlo (local y en red del aula)](#cómo-ejecutarlo-local-y-en-red-del-aula)
8. [Configuración mediante variables de entorno](#configuración-mediante-variables-de-entorno)
9. [Guía de uso y comandos del chatbot](#guía-de-uso-y-comandos-del-chatbot)
10. [Importación de estudiantes desde Google Sheets](#importación-de-estudiantes-desde-google-sheets)
11. [Base de datos SQLite](#base-de-datos-sqlite)
12. [Endpoints HTTP de la aplicación](#endpoints-http-de-la-aplicación)
13. [Pruebas automatizadas](#pruebas-automatizadas)

---

## Descripción general

En entornos escolares donde no hay internet estable o donde se desea trabajar exclusivamente en la red local del aula (LAN / Wi-Fi local), el equipo del profesor actúa como servidor local ejecutando SELC con Python y Flask. Los estudiantes ingresan desde sus computadoras, tabletas o teléfonos a través del navegador web apuntando a la dirección IP local del profesor.

Toda la interacción ocurre dentro de un chat web con flujos guiados paso a paso:
- El **Profesor (Admin)** administra el contenido académico, crea quizzes, sube material multimedia y califica entregas o preguntas abiertas.
- El **Estudiante** accede con sus datos básicos, responde evaluaciones en línea local, sube archivos de actividades/tareas y consulta sus notas y material de estudio.

---

## Características principales

- **Operación 100 % local en el aula:** la interfaz web (`HTML`, `CSS` y `JavaScript` puro) no depende de CDNs externos; todos los recursos estáticos y archivos subidos se sirven localmente.
- **Interfaz tipo chatbot con flujos guiados:** cada comando inicia una máquina de estados conversacional persistida en SQLite (`chat_sessions`), por lo que el usuario solo sigue las indicaciones paso a paso y puede cancelar en cualquier momento con `/cancelar`.
- **Quizzes mixtos con calificación automática y manual:**
  - **Selección múltiple** (2 a 6 opciones, calificación automática).
  - **Verdadero / Falso** (calificación automática).
  - **Respuesta abierta** (queda en estado `pending_review` hasta que el profesor la califique con `/calificar`).
- **Gestión multimedia y entrega de tareas:** soporte para imágenes, videos, audios, PDFs y documentos generales (hasta `100 MB` por defecto), con vista previa integrada en el chat y envío mediante botón **📎** o arrastrar y soltar (*drag & drop*).
- **Importación de nóminas desde Google Sheets:** al crear una sección con `/seccion`, el profesor puede importar automáticamente cédulas y nombres desde una hoja de cálculo de Google (cuando haya conexión temporal para la carga inicial).
- **Registro consolidado por estudiante y tema:** la base de datos mantiene sincronizada la tabla `student_topic_records` y la vista `vista_estudiantes_temas` para consultar o editar calificaciones directamente desde un gestor SQLite.

---

## Cómo funciona la aplicación

### 1. Arquitectura general

1. **Frontend (`templates/index.html`, `static/app.js`, `static/styles.css`):**
   - Al abrir la página, el navegador genera o recupera un `session_id` almacenado en `sessionStorage` (`selc_session_id`) y consulta `GET /api/session` enviando la cabecera `X-SELC-Session`.
   - Cada mensaje o archivo adjunto se envía a `POST /api/chat`.
   - La interfaz muestra burbujas de conversación, un indicador visual del rol activo (`Invitado`, `Admin (Profesor)` o `Nombre · Sección`), historial de comandos con las flechas `↑` / `↓` (hasta 40 entradas), botón rápido `/ayuda`, selector de archivos y *drag & drop*.
   - Cuando el bot responde con adjuntos (`attachments`), el frontend renderiza tarjetas con reproductor integrado para imágenes, videos y audio, o enlace directo de apertura/descarga para PDFs y documentos.

2. **Motor conversacional (`bot/engine.py`, `bot/admin_flows.py`, `bot/student_flows.py`):**
   - `handle_message()` carga la sesión desde SQLite y evalúa comandos globales (`/cancelar`, `/salir`, `/ayuda`, `/estado`, `/admin`, `/acceso`).
   - Los comandos aceptan barra inicial (`/materia`) o alias sin barra cuando no hay un flujo activo (`materia`, `quiz`, `tarea`, `ayuda`, etc.).
   - Si existe un `flow_state` guardado en la sesión, la entrada del usuario se dirige al paso correspondiente del flujo en curso (por ejemplo, creando un quiz pregunta por pregunta o respondiendo una evaluación).

3. **Persistencia y sincronización (`db.py`):**
   - Al crear materias/temas, registrar secciones o agregar estudiantes, SELC sincroniza automáticamente `student_topic_records` para que cada alumno vinculado a una sección tenga una fila por cada tema de sus materias.
   - Al completar un quiz o calificar una pregunta abierta o entrega asociada a un tema, se actualiza automáticamente la nota, el comentario y la fecha de evaluación en `student_topic_records`.

### 2. Flujo de trabajo recomendado en el aula

1. **Profesor:** inicia sesión con `/admin <contraseña>`.
2. **Profesor:** crea al menos una materia y sus temas con `/materia` *(paso obligatorio antes de crear secciones o quizzes)*.
3. **Profesor:** crea la sección (ej. `3A`) con `/seccion`, importando a los alumnos desde Google Sheets, o registra alumnos manualmente con `/estudiante`.
4. **Profesor:** opcionalmente sube guías o videos con `/material` y crea evaluaciones con `/quizz`.
5. **Estudiantes:** ingresan desde sus dispositivos a la URL local, se identifican con `/acceso`, revisan `/material`, presentan `/evaluacion` o suben archivos con `/subir`, y consultan sus resultados con `/notas`.
6. **Profesor:** revisa preguntas abiertas y tareas entregadas con `/calificar`.

---

## Estructura del proyecto

```text
SELC-A/
├── app.py                  # Servidor Flask, rutas web (/), API (/api/session, /api/chat) y descarga de archivos
├── config.py               # Configuración central y variables de entorno
├── db.py                   # Inicialización de SQLite, migraciones, consultas y sincronización de notas
├── google_sheets.py        # Extracción de cédulas y nombres desde Google Sheets (público o service account)
├── requirements.txt        # Dependencias Python del proyecto
├── README.md               # Documentación del proyecto
├── contexto selc.png       # Diagrama conceptual de arquitectura y flujos de SELC
├── bot/
│   ├── __init__.py
│   ├── engine.py           # Enrutador principal de comandos, roles y aliases
│   ├── admin_flows.py      # Flujos guiados del profesor (/materia, /tema, /seccion, /estudiante, /quizz, /material, /calificar)
│   ├── student_flows.py    # Flujos guiados del estudiante (/acceso, /evaluacion, /subir, /notas, /material)
│   └── helpers.py          # Respuestas estándar, selección por índice/nombre y guardado seguro de archivos
├── templates/
│   └── index.html          # Plantilla HTML principal del chat web
├── static/
│   ├── app.js              # Lógica del cliente web, manejo de sesión, adjuntos y renderizado
│   └── styles.css          # Estilos de la interfaz de chat
├── tests/
│   └── test_selc.py        # Pruebas unitarias y de extremo a extremo
├── data/                   # Generado en ejecución: base SQLite (selc.db) y credenciales opcionales
└── uploads/                # Generado en ejecución: archivos subidos
    ├── materials/          # Material de estudio cargado por el profesor
    └── submissions/        # Tareas y actividades entregadas por estudiantes
```

---

## Requisitos previos

- **Python 3.10 o superior** (probado con Python 3.12).
- **pip** (gestor de paquetes de Python).
- Navegador web moderno en el equipo del profesor y en los dispositivos de los estudiantes.
- *(Opcional)* Acceso temporal a internet únicamente si se va a importar una lista de estudiantes desde Google Sheets con `/seccion`.

---

## Instalación local

### 1. Clonar el repositorio

```powershell
git clone <URL-del-repositorio>
cd SELC-A
```

### 2. Crear y activar un entorno virtual (recomendado)

En **Windows (PowerShell)**:
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

En **Linux / macOS**:
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Instalar dependencias

```powershell
pip install -r requirements.txt
```

Dependencias principales incluidas en `requirements.txt`:
- `Flask` — servidor web y enrutamiento API/estáticos.
- `requests` — descarga CSV desde hojas públicas de Google Sheets.
- `gspread` — lectura opcional de Google Sheets privadas mediante cuenta de servicio.

---

## Cómo ejecutarlo (local y en red del aula)

Inicia el servidor con:

```powershell
python app.py
```

Al arrancar, se crean automáticamente las carpetas `data/`, `uploads/materials/`, `uploads/submissions/` y la base de datos SQLite `data/selc.db` si no existen.

### Acceso desde el equipo del profesor
Abre en el navegador:
```text
http://127.0.0.1:5000
```

### Acceso para estudiantes en la red local del aula
1. Verifica la dirección IP local del equipo del profesor:
   - En Windows: ejecuta `ipconfig` y ubica la **Dirección IPv4** de tu red Wi-Fi o Ethernet (por ejemplo `192.168.1.25`).
   - En Linux/macOS: ejecuta `ip addr` o `ifconfig`.
2. Asegúrate de que el firewall del sistema operativo permita conexiones entrantes al puerto `5000` (TCP) en red privada/local.
3. Los estudiantes deben abrir en su navegador:
   ```text
   http://<IP-del-profesor>:5000
   ```
   Por ejemplo: `http://192.168.1.25:5000`.

> **Contraseña por defecto del Profesor (Admin):** `selc1234`  
> Se recomienda cambiarla antes de usarla en clase mediante la variable de entorno `SELC_ADMIN_PASSWORD`.

---

## Configuración mediante variables de entorno

Todas las opciones definidas en [`config.py`](config.py) pueden personalizarse con variables de entorno antes de ejecutar `python app.py`:

| Variable | Valor por defecto | Descripción |
| :--- | :--- | :--- |
| `SELC_ADMIN_PASSWORD` | `selc1234` | Contraseña para iniciar sesión como profesor (`/admin`). |
| `SELC_HOST` | `0.0.0.0` | Interfaz de red donde escucha Flask (`0.0.0.0` permite acceso LAN). |
| `SELC_PORT` | `5000` | Puerto TCP del servidor web. |
| `SELC_DB_PATH` | `data/selc.db` | Ruta al archivo de base de datos SQLite. |
| `SELC_GOOGLE_CREDENTIALS` | `data/google_credentials.json` | Ruta al JSON de cuenta de servicio de Google (opcional). |
| `SELC_SECRET_KEY` | `selc-local-classroom-secret` | Clave secreta de la aplicación Flask. |
| `SELC_MAX_UPLOAD_MB` | `100` | Tamaño máximo permitido por archivo subido (en MB). |

Ejemplo en PowerShell antes de iniciar el servidor:
```powershell
$env:SELC_ADMIN_PASSWORD = "mi_clave_segura"
$env:SELC_PORT = "8080"
python app.py
```

---

## Guía de uso y comandos del chatbot

### Comandos generales (cualquier rol)

| Comando | Alias sin `/` | Descripción |
| :--- | :--- | :--- |
| `/ayuda` | `ayuda`, `help` | Muestra los comandos disponibles según el rol activo. |
| `/estado` | `estado` | Muestra el usuario, cédula, sección o rol de la sesión actual. |
| `/cancelar` | `cancelar` | Cancela cualquier flujo paso a paso en curso sin guardar cambios parciales. |
| `/salir` | `salir`, `logout` | Cierra la sesión actual y vuelve al modo `Invitado`. |

### Comandos del Profesor (Admin)

Primero inicia sesión escribiendo `/admin <contraseña>` (o solo `/admin` para que te solicite la clave).

| Comando | Pasos / Descripción |
| :--- | :--- |
| `/materia` | Crea una materia y sus temas iniciales en 3 pasos: nombre, descripción (opcional con `-`) y lista de temas separados por comas. **Es obligatorio crear al menos una materia antes de usar `/seccion` o `/quizz`.** |
| `/tema` | Agrega nuevos temas separados por comas a una materia existente y sincroniza los registros en `student_topic_records`. |
| `/seccion` | Crea o actualiza una sección (ej. `3A`, `4B`) en 6 pasos: año/sección, URL o ID de Google Sheets, nombre de la pestaña, rango de cédulas, rango de nombres y materia asignada. |
| `/estudiante` | Registra manualmente un estudiante en 3 pasos: nombre y apellidos, cédula y año/sección. |
| `/quizz` | Crea un quiz asociado a una materia y tema. Permite añadir múltiples preguntas de tipo `1` (Selección múltiple), `2` (Verdadero/Falso) o `3` (Respuesta abierta) con puntaje configurable. Para finalizar escribe `guardar`. |
| `/material` | Sube material de apoyo (imagen, video, audio, PDF o documento) asociado a una materia y tema (o `0` para toda la materia). |
| `/calificar` | Lista respuestas abiertas de quizzes y tareas subidas pendientes de revisión para asignar puntaje numérico y comentarios. |

### Comandos del Estudiante

1. **Identificación (`/acceso`):**
   - Puede hacerse paso a paso escribiendo `/acceso` (nombre y apellidos, cédula, año y sección como `3A`).
   - O en una sola línea: `/acceso Ana Torres, 30111222, 3A`.
   - Si la cédula ya fue importada o registrada previamente, valida que coincida el año/sección y abre su sesión. Si es nueva, la registra automáticamente siempre que la sección ya exista.

| Comando | Alias sin `/` | Descripción |
| :--- | :--- | :--- |
| `/evaluacion` | `evaluacion`, `evaluaciones` | Lista los quizzes de las materias de su sección, permite responder uno paso a paso o escribir `subir` para entregar una tarea. |
| `/subir` | `subir`, `tarea`, `actividad` | Flujo guiado de 4 pasos para elegir materia, tema (o general), título y adjuntar el archivo de entrega. |
| `/notas` | `notas` | Muestra el historial de puntajes de quizzes (automáticos/manuales) y calificaciones de tareas entregadas con observaciones. |
| `/material` | `material` | Lista y muestra el material de estudio disponible para las materias de su sección con vista previa y descarga. |

---

## Importación de estudiantes desde Google Sheets

Al ejecutar `/seccion`, el módulo `google_sheets.py` extrae cédulas y nombres de dos rangos (por ejemplo `B2:B35` para cédulas y `C2:C35` o `C2:D35` para nombres/apellidos). Si un rango tiene varias columnas (como nombre y apellido separados), las concatena automáticamente por fila.

Existen dos modos de lectura:

1. **Hoja compartida por enlace (sin credenciales):**
   - En Google Sheets, comparte el documento como **"Cualquier persona con el enlace"** con permiso de **Lector**.
   - Pega la URL completa o el ID de la hoja cuando `/seccion` lo solicite.
2. **Hoja privada con Cuenta de Servicio (opcional):**
   - Coloca el archivo JSON de credenciales de Google Cloud en `data/google_credentials.json` (o define `SELC_GOOGLE_CREDENTIALS`).
   - Comparte la hoja de cálculo con el correo `client_email` de la cuenta de servicio.

> Si una fila tiene cédula sin nombre o nombre sin cédula, o si la hoja es privada sin credenciales, SELC mostrará un mensaje descriptivo de error sin corromper la base de datos.

---

## Base de datos SQLite

Todos los datos se almacenan en `data/selc.db` (o en la ruta definida por `SELC_DB_PATH`).

### Tablas principales

- `subjects` y `topics`: materias y sus temas.
- `sections`: vínculo entre código de año/sección (`3A`, `4B`), materia y referencia de Google Sheets.
- `students`: datos de estudiantes (`full_name`, `cedula`, `section_year`).
- `quizzes`, `quiz_questions`, `quiz_attempts`, `quiz_answers`: definición, preguntas, intentos y respuestas de evaluaciones.
- `study_materials`: metadatos de archivos de apoyo subidos por el profesor.
- `submissions`: tareas y archivos entregados por los estudiantes, con su calificación y retroalimentación.
- `chat_sessions`: persistencia de rol y estado de flujo (`flow_state_json`) por sesión web.
- `student_topic_records`: registro consolidado por estudiante, materia y tema.

### Visualización o edición directa

Como los datos de registro no se editan/eliminan desde el chat, puedes abrir `data/selc.db` con un editor de SQLite (por ejemplo **DB Browser for SQLite**):
- Para consultar o exportar el resumen académico consolidado usa la vista **`vista_estudiantes_temas`** con columnas:
  `ID`, `nombre_apellido`, `cedula`, `anio_seccion`, `materia`, `tema`, `comentarios`, `nota`, `fecha_evaluacion`.
- Para editar o eliminar registros directamente utiliza la tabla **`student_topic_records`** (o las tablas correspondientes).

---

## Endpoints HTTP de la aplicación

Para referencia técnica o integración local:

- `GET /` — Sirve la interfaz principal del chatbot ([`templates/index.html`](templates/index.html)).
- `GET /api/session` — Lee o crea la sesión asociada a la cabecera `X-SELC-Session` y devuelve `session_id`, `role`, `student` y `welcome`.
- `POST /api/chat` — Procesa un mensaje de chat. Acepta `application/json` (`{"message": "..."}`) o `multipart/form-data` (`message`, `file`, `session_id`).
- `GET /files/<category>/<path:filename>` — Sirve archivos adjuntos desde `uploads/materials/` (`category = "materials"`) o `uploads/submissions/` (`category = "submissions"`).

---

## Pruebas automatizadas

El proyecto incluye pruebas de extremo a extremo en [`tests/test_selc.py`](tests/test_selc.py) que verifican el servidor Flask, los flujos de profesor y estudiante, la subida/descarga de archivos, la sincronización de `vista_estudiantes_temas` y el manejo de errores de Google Sheets (simulando las respuestas HTTP de forma offline).

Ejecuta las pruebas con:

```powershell
python -m unittest discover -s tests -v
```
