# Simulador de e-commerce con análisis de opiniones por IA

Aplicación web en Python que simula una tienda online con **dos partes separadas**:

| Parte | URL | Quién la usa | Qué puede hacer |
|-------|-----|--------------|-----------------|
| **Tienda** | <http://localhost:8000> | Clientes (público) | Ver el catálogo y la ficha de cada producto, leer opiniones y **publicar la suya** (nombre, comentario y calificación opcional de 1 a 5). |
| **Panel de administración** | <http://localhost:8000/admin> | Administrador (usuario y contraseña) | **Subir productos**, ver el **análisis con IA** de cada opinión, el **resumen agregado** por producto y de toda la tienda, reintentar análisis pendientes y eliminar productos u opiniones. |

Cada opinión se **analiza con IA** justo después de guardarse:

- sentimiento: `positivo`, `negativo` o `neutro`;
- **puntos fuertes** mencionados;
- **fallos / puntos débiles** mencionados.

En la tienda el análisis va **en segundo plano**: la opinión se guarda y el cliente ve «Gracias por tu opinión» al instante, sin esperar a la IA (que puede tardar varios segundos o más si está saturada). Mientras tanto el panel la muestra como «La IA está analizando esta opinión…».

El panel muestra por cada producto el **conteo de positivas, negativas y neutras** y los **puntos fuertes y fallos más repetidos**. Se **actualiza solo**: cada 4 segundos pregunta al servidor (`/admin/estado`) si hay cambios y, si llega una opinión nueva o termina un análisis, se recarga sin que el administrador pulse nada. El cliente solo ve las opiniones y las estrellas; el análisis es información interna del administrador.

Si la IA no está disponible (no hay clave, la API falla, está saturada o devuelve un JSON inválido), la opinión **se guarda igual** con sentimiento `pendiente`. El panel muestra el motivo y permite **reintentar el análisis**.

**Stack:** FastAPI · SQLAlchemy + SQLite · Jinja2 + CSS · IA con **Google Gemini** (SDK `google-genai`) o **Groq** (SDK `groq`) · Docker.

> ### 🔑 ¿Cómo entro al panel de administrador?
>
> El usuario y la contraseña **los define cada uno en su propio archivo `.env`** (variables `ADMIN_USER` y `ADMIN_PASSWORD`). Por seguridad, la contraseña real del equipo no está en GitHub.
>
> Si creaste tu `.env` copiando `.env.example` sin cambiar nada (paso 1), entra en <http://localhost:8000/admin> con:
>
> | Usuario | Contraseña |
> |---------|------------|
> | `admin` | `cambia_esta_clave` |
>
> Para usar otra, cámbiala en `.env` y reinicia (`docker compose up -d --force-recreate`). Si dejas `ADMIN_PASSWORD` vacía, el panel se abre sin pedir nada (solo para pruebas).
>
> Para que la IA analice las opiniones, pon también tu clave gratuita de Gemini en `GEMINI_API_KEY` (se obtiene en <https://aistudio.google.com/apikey>). Sin clave, la aplicación funciona igual, pero las opiniones quedan como «pendiente».

---

## 1. Configuración (`.env`)

```bash
cp .env.example .env          # Linux / macOS / Git Bash
Copy-Item .env.example .env   # PowerShell
```

Edita `.env`:

```dotenv
# Proveedor de IA: "gemini" o "groq"
AI_PROVIDER=gemini

GEMINI_API_KEY=tu_clave_aqui
GEMINI_MODEL=gemini-3.5-flash
GEMINI_FALLBACK_MODEL=gemini-3.5-flash-lite

GROQ_API_KEY=tu_clave_aqui
GROQ_MODEL=llama-3.3-70b-versatile

ADMIN_USER=admin
ADMIN_PASSWORD=cambia_esta_clave
```

| Variable | Por defecto | Descripción |
|----------|-------------|-------------|
| `AI_PROVIDER` | `groq` | Proveedor de IA: `gemini` o `groq` |
| `GEMINI_API_KEY` | — | Clave de Google AI Studio (<https://aistudio.google.com/apikey>) |
| `GEMINI_MODEL` | `gemini-3.5-flash` | Modelo de Gemini |
| `GEMINI_FALLBACK_MODEL` | *(ninguno)* | Modelo de respaldo si el principal está saturado (503) o sin cuota (429) |
| `GROQ_API_KEY` | — | Clave de Groq (<https://console.groq.com/keys>) |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Modelo de Groq |
| `AI_API_KEY` | — | Alternativa genérica: se usa como clave del proveedor activo si no está definida su variable específica |
| `ADMIN_USER` | `admin` | Usuario del panel de administración |
| `ADMIN_PASSWORD` | *(vacío)* | Contraseña del panel. **Si está vacía, el panel queda abierto** (solo para desarrollo) |
| `DATABASE_URL` | `sqlite:///data/ecommerce.db` | Ruta de la base de datos SQLite |

> 🔒 Las claves se leen **solo** de variables de entorno. El archivo `.env` está en `.gitignore` y en `.dockerignore`: nunca se sube a git ni se copia dentro de la imagen Docker.

> ℹ️ Algunas redes reciben `403 Access denied` de Groq. En ese caso usa `AI_PROVIDER=gemini`.

---

## 2. Ejecutar en local

Requisitos: **Python 3.11 o superior**.

```powershell
# Windows (PowerShell / CMD)
python -m venv venv
.\venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

```bash
# Git Bash
python -m venv venv
source venv/Scripts/activate
pip install -r requirements.txt
uvicorn app.main:app --reload

# Linux / macOS
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Sabrás que el entorno está activo porque aparece `(venv)` al inicio de la línea de comandos. `requirements.txt` se generó con `pip freeze > requirements.txt` y contiene las versiones exactas de todas las librerías.

- Tienda: <http://127.0.0.1:8000>
- Panel de administración: <http://127.0.0.1:8000/admin> (el navegador pedirá `ADMIN_USER` / `ADMIN_PASSWORD`)
- Documentación interactiva de la API (Swagger): <http://127.0.0.1:8000/docs>

### Datos de ejemplo para la demo

```bash
python seed.py              # 8 productos con foto y 6 opiniones cada uno (solo si la BD está vacía)
python seed.py --force      # los añade aunque ya haya productos
python seed.py --reanalyze  # vuelve a analizar con IA todas las opiniones "pendiente"
```

Las fotos son de [Unsplash](https://unsplash.com) y se cargan por URL.

### Tests

```bash
pip install -r requirements-dev.txt
pytest
```

Los tests **no** llaman a ninguna IA real: simulan las respuestas de Gemini y Groq para comprobar el parseo, la validación, los errores, el modelo de respaldo, el resumen agregado, el acceso al panel, que el cliente no vea el análisis, que la opinión se guarde aunque el análisis en segundo plano falle y que el panel detecte los cambios para actualizarse solo.

---

## 3. Ejecutar con Docker

La configuración se pasa **en tiempo de ejecución** con `--env-file`; nunca forma parte de la imagen.

```bash
# 1. Construir la imagen (el punto final indica la carpeta actual)
docker build -t api-ia-proyecto .

# 2. Levantar el contenedor inyectando el archivo .env de forma segura
docker run -d --name mi-servidor-ia -p 8000:8000 --env-file .env api-ia-proyecto

# 3. Verificar que el contenedor está activo
docker ps

# 4. Ver los registros (logs) en tiempo real
docker logs -f mi-servidor-ia

# 5. Detener y eliminar el contenedor
docker stop mi-servidor-ia
docker rm mi-servidor-ia
```

Dentro de Docker se usa `--host 0.0.0.0` para que el navegador pueda conectarse desde fuera del contenedor. Para conservar la base de datos al borrar el contenedor, añade un volumen: `-v ecommerce-data:/app/data`.

### Con Docker Compose (recomendado)

```bash
docker compose up -d --build              # construye y arranca
docker compose exec web python seed.py    # (opcional) datos de ejemplo
docker compose logs -f                    # ver logs
docker compose up -d --force-recreate     # aplicar cambios del .env
docker compose down                       # parar (los datos se conservan en el volumen db-data)
```

La imagen usa `python:3.11-slim`, se ejecuta con un usuario **no root** e incluye un `HEALTHCHECK` contra `/health`.

> **Windows:** Docker Desktop necesita WSL 2 y la **virtualización activada en la BIOS/UEFI** (AMD: *SVM Mode*; Intel: *Intel VT-x*).

---

## 4. Endpoints de la API

| Método | Ruta | Acceso | Descripción |
|--------|------|--------|-------------|
| GET  | `/health` | Público | Healthcheck (BD, proveedor y modelo de IA) |
| POST | `/api/products` | **Admin** | Crear producto |
| GET  | `/api/products` | Público | Listar productos (con conteo de sentimientos) |
| GET  | `/api/products/{id}` | Público | Detalle con comentarios y resumen agregado |
| POST | `/api/products/{id}/comments` | Público | Crear comentario (espera el análisis de IA y lo devuelve en la respuesta) |
| GET  | `/api/products/{id}/comments` | Público | Listar comentarios con su análisis |
| POST | `/api/comments/{id}/reanalyze` | **Admin** | Volver a analizar un comentario |
| POST | `/api/analyze` | Público | Analizar un texto suelto (para probar la IA) |

Los endpoints de **Admin** usan autenticación HTTP Basic con `ADMIN_USER` / `ADMIN_PASSWORD` (en curl: `-u usuario:contraseña`).

### Ejemplos con curl

> En Windows, ejecuta estos ejemplos en **Git Bash** (PowerShell 5.1 rompe las comillas del JSON al pasarlo a `curl.exe`). Más abajo hay equivalentes en PowerShell.

```bash
# Healthcheck
curl http://localhost:8000/health
# {"status":"ok","database":"ok","ai_provider":"gemini","ai_configured":true,"model":"gemini-3.5-flash"}

# Crear producto (admin)
curl -X POST http://localhost:8000/api/products \
  -u admin:cambia_esta_clave \
  -H "Content-Type: application/json" \
  -d '{"name":"Auriculares Pulse","description":"Bluetooth 5.3, 40 h de batería","price":89.90,"image_url":"https://images.unsplash.com/photo-1505740420928-5e560c06d30e?w=800"}'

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
#     "fallos": ["estuche se raya"],
#     "confianza": 0.9,
#     "model": "gemini-3.5-flash",
#     "error": null,
#     "analyzed_at": "..."
#   }
# }

# Comentarios del producto 1 con su análisis
curl http://localhost:8000/api/products/1/comments

# Detalle + resumen agregado
curl http://localhost:8000/api/products/1
# "summary": {
#   "total_comments": 6,
#   "sentiment_counts": {"positivo": 3, "negativo": 1, "neutro": 2, "pendiente": 0},
#   "average_rating": 3.4,
#   "top_strengths": [{"text": "batería duradera", "mentions": 3}, ...],
#   "top_weaknesses": [{"text": "cancelación de ruido floja", "mentions": 1}, ...]
# }

# Analizar un texto suelto
curl -X POST http://localhost:8000/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"text":"Llegó tarde y la caja venía rota, aunque el producto funciona bien."}'

# Reintentar el análisis del comentario 1 (admin)
curl -X POST -u admin:cambia_esta_clave http://localhost:8000/api/comments/1/reanalyze
```

Si la IA no está disponible, `POST /api/analyze` responde `503` con `{"ok": false, "error": "..."}`, y los comentarios se crean igualmente (`201`) con `"sentimiento": "pendiente"` y el motivo en `analysis.error`.

### Equivalentes en PowerShell

```powershell
Invoke-RestMethod http://localhost:8000/health

$cred = New-Object PSCredential("admin", (ConvertTo-SecureString "cambia_esta_clave" -AsPlainText -Force))
$producto = @{ name = "Auriculares Pulse"; description = "Bluetooth 5.3"; price = 89.90 } | ConvertTo-Json
Invoke-RestMethod -Method Post http://localhost:8000/api/products -Credential $cred `
  -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($producto))

$comentario = @{ customer_name = "Lucía"; comment = "La batería dura muchísimo"; rating = 5 } | ConvertTo-Json
Invoke-RestMethod -Method Post http://localhost:8000/api/products/1/comments `
  -ContentType "application/json; charset=utf-8" -Body ([Text.Encoding]::UTF8.GetBytes($comentario))
```

---

## 5. Cómo funciona el análisis con IA

- `app/ai_service.py` (función asíncrona `procesar_con_ia`, con `async`/`await` y los clientes asíncronos de los SDK oficiales) envía cada comentario con un **prompt de sistema en español** pidiendo **solo JSON**:
  - **Gemini:** `response_mime_type="application/json"`, reintentos automáticos ante errores 5xx y, si el modelo principal sigue saturado o agotó su cuota diaria (429), el modelo de respaldo (`GEMINI_FALLBACK_MODEL`). Cada comentario guarda qué modelo lo analizó.
  - **Groq:** `response_format={"type": "json_object"}`.
- La respuesta se valida con el modelo Pydantic `AnalysisResult`:

  ```json
  {"sentimiento": "positivo|negativo|neutro", "puntos_fuertes": ["..."], "fallos": ["..."], "confianza": 0.0}
  ```

- Se piden frases cortas y genéricas ("batería duradera", "envío lento") para poder agrupar los puntos de distintos clientes. El resumen agrupa sin distinguir mayúsculas, tildes ni puntuación final.
- La opinión se guarda **antes** de analizarla: un fallo de la IA nunca hace perder la opinión.
- Errores controlados: falta de clave, clave inválida, límite de peticiones, modelo saturado, timeout, sin conexión, red bloqueada, modelo inexistente, respuesta vacía, JSON inválido y JSON con un esquema incorrecto. En todos los casos la opinión queda `pendiente` con un mensaje claro en el panel.

---

## 6. Estructura

```
app/
  __init__.py           # Convierte la carpeta en un paquete Python
  main.py               # Punto de entrada: app FastAPI, /health, manejo de 404
  ai_service.py         # Conexión asíncrona con la IA (Gemini / Groq), prompt y validación
  database.py           # Motor SQLite + sesión SQLAlchemy
  models.py             # Tablas products y comments
  schemas.py            # Modelos Pydantic (entrada, salida y esquema de la IA)
  security.py           # Acceso al panel (HTTP Basic)
  forms.py              # Mensajes de validación de formularios
  templating.py         # Jinja2 + filtros
  routers/
    shop.py             # Tienda (cliente): catálogo, ficha y opiniones
    admin.py            # Panel: resumen, productos, análisis, reanálisis, eliminar
    products.py         # API /api/products
    comments.py         # API de comentarios
    analysis.py         # API /api/analyze
  services/
    catalog.py          # Lógica de productos, comentarios y resumen agregado
  templates/
    base.html           # Plantilla de la tienda
    shop/               # index (catálogo), product (ficha + opiniones)
    admin/              # base, dashboard, product (análisis), product_form
  static/style.css
tests/                  # pytest (sin llamadas reales a la IA)
seed.py                 # Datos de ejemplo
requirements.txt        # Dependencias exactas (pip freeze)
requirements-dev.txt    # + pytest, httpx
Dockerfile
docker-compose.yml
.env.example
.gitignore
.dockerignore
```

---

## Integrantes del equipo

- Dylan López
- Alessandro Lugo
- Andrés Mendoza
- Maikel García
- Francisco Escalona
