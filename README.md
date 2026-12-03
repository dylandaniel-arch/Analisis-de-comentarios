# Simulador de e-commerce con análisis de opiniones por IA

Aplicación web en Python que simula una tienda online:

1. Se **suben productos** (nombre, descripción, precio e imagen opcional por URL).
2. Los clientes **comentan** cada producto (nombre, comentario y calificación opcional de 1 a 5).
3. Cada comentario se **analiza con IA (Groq)** al guardarse:
   - sentimiento: `positivo`, `negativo` o `neutro`;
   - **puntos fuertes** mencionados;
   - **fallos / puntos débiles** mencionados.
4. Cada producto muestra un **resumen agregado**: conteo de positivos, negativos y neutros, y los puntos fuertes y fallos más repetidos.

Si la IA no está disponible (no hay clave, la API falla o devuelve un JSON inválido), el comentario **se guarda igual** con sentimiento `pendiente`, la página muestra el motivo y se puede **reintentar el análisis** más tarde con un botón.

**Stack:** FastAPI · SQLAlchemy + SQLite · Jinja2 + CSS · SDK oficial `groq` · Docker.

---

## 1. Configurar la clave de Groq (`.env`)

1. Crea una API key gratuita en <https://console.groq.com/keys>.
2. Copia el archivo de ejemplo:

   ```bash
   cp .env.example .env          # Linux / macOS / Git Bash
   Copy-Item .env.example .env   # PowerShell
   ```

3. Edita `.env` y pon tu clave:

   ```dotenv
   GROQ_API_KEY=tu_clave_aqui
   GROQ_MODEL=llama-3.3-70b-versatile
   ```

> 🔒 La clave se lee **solo** de la variable de entorno `GROQ_API_KEY`. El archivo `.env` está en `.gitignore` y en `.dockerignore`: nunca se sube a git ni se copia dentro de la imagen Docker. No escribas la clave en ningún otro archivo.

Variables disponibles:

| Variable        | Obligatoria | Por defecto                   | Descripción                                 |
|-----------------|-------------|-------------------------------|---------------------------------------------|
| `GROQ_API_KEY`  | Sí*         | —                             | Clave de la API de Groq                     |
| `GROQ_MODEL`    | No          | `llama-3.3-70b-versatile`     | Modelo de Groq usado para el análisis       |
| `DATABASE_URL`  | No          | `sqlite:///data/ecommerce.db` | Ruta de la base de datos SQLite             |

\* Sin clave la app funciona, pero los comentarios quedan como `pendiente`.

---

## 2. Ejecutar en local

Requisitos: **Python 3.11 o superior**.

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Abre:

- Tienda: <http://127.0.0.1:8000>
- Documentación interactiva de la API (Swagger): <http://127.0.0.1:8000/docs>

La base de datos se crea automáticamente en `data/ecommerce.db`.

### Datos de ejemplo para la demo

```bash
python seed.py          # crea 3 productos con 10 comentarios (solo si la BD está vacía)
python seed.py --force  # los añade aunque ya haya productos
```

Si `GROQ_API_KEY` está configurada, los comentarios de ejemplo se analizan con IA al crearse.

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Los tests **no** llaman a Groq: simulan sus respuestas para comprobar el parseo, la validación, los errores y el resumen agregado.

---

## 3. Ejecutar con Docker

La clave se pasa **en tiempo de ejecución** con `--env-file`; nunca forma parte de la imagen.

```bash
docker build -t ecommerce-ia .
docker run --env-file .env -p 8000:8000 ecommerce-ia
```

Con `docker run` así, la base de datos vive dentro del contenedor y se pierde al borrarlo. Para conservarla usa un volumen:

```bash
docker run --env-file .env -p 8000:8000 -v ecommerce-data:/app/data ecommerce-ia
```

### Con Docker Compose (recomendado)

```bash
docker compose up -d --build        # construye y arranca
docker compose exec web python seed.py   # (opcional) datos de ejemplo
docker compose logs -f              # ver logs
docker compose down                 # parar (los datos se conservan en el volumen db-data)
```

La imagen usa `python:3.11-slim`, se ejecuta con un usuario **no root** e incluye un `HEALTHCHECK` contra `/health`.

> **Windows:** Docker Desktop necesita WSL 2 y la **virtualización activada en la BIOS/UEFI** (en procesadores AMD se llama *SVM Mode*; en Intel, *Intel VT-x*). Si Docker Desktop muestra "Virtualization support not detected", actívala en la BIOS y reinicia.

---

## 4. Endpoints

| Método | Ruta                                  | Descripción                                               |
|--------|---------------------------------------|-----------------------------------------------------------|
| GET    | `/health`                             | Healthcheck (estado de la BD y si la IA está configurada) |
| POST   | `/api/products`                       | Crear producto                                            |
| GET    | `/api/products`                       | Listar productos (con conteo de sentimientos)             |
| GET    | `/api/products/{id}`                  | Detalle con comentarios y resumen agregado                |
| POST   | `/api/products/{id}/comments`         | Crear comentario (se analiza con IA al guardarse)         |
| GET    | `/api/products/{id}/comments`         | Listar comentarios con su análisis                        |
| POST   | `/api/comments/{id}/reanalyze`        | Volver a analizar un comentario (p. ej. uno `pendiente`)  |
| POST   | `/api/analyze`                        | Analizar un texto suelto (para probar la IA)              |

Páginas HTML: `/` (listado), `/productos/nuevo` (subir producto) y `/productos/{id}` (detalle, formulario de comentario y resultados del análisis).

### Ejemplos con curl

> En Windows, ejecuta estos ejemplos en **Git Bash** (PowerShell 5.1 rompe las comillas del JSON al pasarlo a `curl.exe`). Más abajo hay equivalentes en PowerShell.

```bash
# Healthcheck
curl http://localhost:8000/health
# {"status":"ok","database":"ok","ai_configured":true,"model":"llama-3.3-70b-versatile"}

# Crear producto
curl -X POST http://localhost:8000/api/products \
  -H "Content-Type: application/json" \
  -d '{"name":"Auriculares Pulse","description":"Bluetooth 5.3, 30 h de batería","price":59.90,"image_url":"https://picsum.photos/seed/audio/600/450"}'

# Listar productos
curl http://localhost:8000/api/products

# Comentar el producto 1 (se analiza con IA)
curl -X POST http://localhost:8000/api/products/1/comments \
  -H "Content-Type: application/json" \
  -d '{"customer_name":"Lucía","comment":"Suenan genial y la batería dura muchísimo, pero el estuche se raya enseguida.","rating":4}'

# Respuesta (ejemplo):
# {
#   "id": 1, "product_id": 1, "customer_name": "Lucía", "rating": 4, ...,
#   "analysis": {
#     "sentimiento": "positivo",
#     "puntos_fuertes": ["buena calidad de sonido", "batería duradera"],
#     "fallos": ["estuche se raya fácilmente"],
#     "confianza": 0.85,
#     "model": "llama-3.3-70b-versatile",
#     "error": null,
#     "analyzed_at": "..."
#   }
# }

# Comentarios del producto 1 con su análisis
curl http://localhost:8000/api/products/1/comments

# Detalle + resumen agregado
curl http://localhost:8000/api/products/1
# "summary": {
#   "total_comments": 4,
#   "sentiment_counts": {"positivo": 2, "negativo": 1, "neutro": 1, "pendiente": 0},
#   "average_rating": 3.5,
#   "top_strengths": [{"text": "batería duradera", "mentions": 2}, ...],
#   "top_weaknesses": [{"text": "estuche se raya fácilmente", "mentions": 1}, ...]
# }

# Analizar un texto suelto
curl -X POST http://localhost:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"text":"Llegó tarde y la caja venía rota, aunque el producto funciona bien."}'

# Reintentar el análisis del comentario 1
curl -X POST http://localhost:8000/api/comments/1/reanalyze
```

Si la IA no está disponible, `POST /api/analyze` responde `503` con `{"ok": false, "error": "..."}`, y los comentarios se crean igualmente (`201`) con `"sentimiento": "pendiente"` y el motivo en `analysis.error`.

### Equivalentes en PowerShell

```powershell
Invoke-RestMethod http://localhost:8000/health

$producto = @{ name = "Auriculares Pulse"; description = "Bluetooth 5.3"; price = 59.90 } | ConvertTo-Json
Invoke-RestMethod -Method Post http://localhost:8000/api/products `
  -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($producto))

$comentario = @{ customer_name = "Lucía"; comment = "La batería dura muchísimo"; rating = 5 } | ConvertTo-Json
Invoke-RestMethod -Method Post http://localhost:8000/api/products/1/comments `
  -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($comentario))
```

---

## 5. Cómo funciona el análisis con IA

- `app/services/ai_analyzer.py` llama a Groq con un **prompt de sistema en español** y `response_format={"type": "json_object"}`.
- La respuesta debe cumplir este esquema y se valida con el modelo Pydantic `AnalysisResult`:

  ```json
  {"sentimiento": "positivo|negativo|neutro", "puntos_fuertes": ["..."], "fallos": ["..."], "confianza": 0.0}
  ```

- Se piden frases cortas y genéricas ("batería duradera", "envío lento") para que los puntos de distintos clientes se puedan agrupar. El resumen agrupa sin distinguir mayúsculas, tildes ni puntuación final.
- El comentario se guarda **antes** de analizarlo: un fallo de la IA nunca hace perder la opinión.
- Errores controlados: falta de clave, clave inválida, límite de peticiones, timeout, sin conexión, modelo inexistente, JSON inválido y JSON con un esquema incorrecto. En todos los casos el comentario queda como `pendiente` con un mensaje claro.

---

## 6. Estructura

```
app/
  main.py               # App FastAPI, /health, manejo de 404
  database.py           # Motor SQLite + sesión SQLAlchemy
  models.py             # Tablas products y comments
  schemas.py            # Modelos Pydantic (entrada, salida y esquema de la IA)
  templating.py         # Jinja2 + filtros
  routers/
    products.py         # /api/products
    comments.py         # /api/products/{id}/comments, /api/comments/{id}/reanalyze
    analysis.py         # /api/analyze
    pages.py            # Páginas HTML
  services/
    ai_analyzer.py      # Cliente Groq, prompt y validación
    catalog.py          # Lógica de productos, comentarios y resumen agregado
  templates/            # index, product_form, product_detail, 404
  static/style.css
tests/                  # pytest (sin llamadas reales a Groq)
seed.py                 # Datos de ejemplo
requirements.txt        # Dependencias de la app
requirements-dev.txt    # + pytest, httpx
Dockerfile
docker-compose.yml
.env.example
.gitignore
.dockerignore
```
