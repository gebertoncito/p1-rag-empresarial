# Backend — P1 RAG empresarial

API FastAPI + PostgreSQL/pgvector + worker de ingesta. La documentación de diseño está en [`../docs`](../docs).

## Requisitos

- Python 3.12
- [uv](https://docs.astral.sh/uv/)
- Docker con Compose
- Ollama con `qwen2.5:3b` para respuestas reales
- 16 GB de RAM recomendados; no se necesita GPU

## Puesta en marcha

```powershell
# 1. Variables de entorno
Copy-Item ..\.env.example ..\.env

# 2. PostgreSQL + pgvector
Set-Location ..\infra
docker compose up -d
Set-Location ..\backend

# 3. Dependencias
uv sync --group dev

# 4. Esquema y usuarios de desarrollo
uv run alembic upgrade head
uv run python -m app.scripts.seed

# 5. API
uv run uvicorn app.main:app --reload --port 8000
```

La API queda en `http://localhost:8000/api/v1`. Con `ENABLE_DOCS=true`, la documentación interactiva está en `http://localhost:8000/docs`.

### Usuarios de desarrollo

`app/scripts/seed.py` crea estos usuarios con contraseña `dev-password-12345` (o `SEED_PASSWORD`):

| Usuario | Rol |
|---|---|
| `admin` | `admin` |
| `ana.support` | `support_agent` |
| `carla.manager` | `cs_manager` |
| `karla.knowledge` | `knowledge_admin` |
| `arturo.auditor` | `auditor` |

No usar estas credenciales fuera de desarrollo.

## Embeddings

El backend usa `sentence-transformers` con `intfloat/multilingual-e5-small` (384 dimensiones):

```powershell
uv sync --extra embeddings
```

La primera ejecución descarga el modelo. En tests se usa `EMBEDDING_BACKEND=hashing`, un proveedor determinista sin carga semántica.

## Worker de ingesta

La subida responde `202` y crea un job. El worker procesa la cola:

```powershell
# Un job y salir
uv run python -m app.workers.ingest --once

# Bucle continuo
uv run python -m app.workers.ingest
```

Sin worker, los documentos quedan en `pending`.

## Ollama

```powershell
ollama pull qwen2.5:3b
ollama serve
```

Configura `OLLAMA_BASE_URL` y `OLLAMA_MODEL` en `.env`. Si Ollama no responde, `/readyz` devuelve `503` y `POST /chat` devuelve `503 LLM_UNAVAILABLE`.

## Tests

Los tests de integración usan PostgreSQL real en `localhost:5433` y los usuarios seed:

```powershell
uv run pytest -q
uv run pytest --cov=app --cov-report=term-missing -q
```

Calidad:

```powershell
uv run ruff check app tests
uv run pyright app
```

## Calibración de la puerta de evidencia

La decisión de responder o devolver `insufficient_evidence` depende de `EVIDENCE_MIN_VECTOR_SIMILARITY` (similitud coseno del mejor fragmento) y `EVIDENCE_MIN_FTS_RANK` (rango léxico de PostgreSQL). Los valores por defecto están calibrados con `eval/evidence_gate.json` (5 documentos sintéticos, 29 preguntas: 17 relevantes y 12 sin relación) usando el modelo real `intfloat/multilingual-e5-small`:

```powershell
uv run --extra embeddings python -m app.scripts.calibrate_evidence
```

Resultado con los umbrales por defecto (`0.82` / `0.005`): 28 de 29 aciertos (17/17 relevantes aceptadas, 11/12 negativas rechazadas). El script también imprime el barrido de umbrales vectoriales y combinados para justificar los valores. El conjunto es sintético y pequeño; la calibración con documentos y preguntas reales queda pendiente.

## Endpoints principales

| Método | Ruta | Rol |
|---|---|---|
| `POST` | `/api/v1/auth/login` | público |
| `POST` | `/api/v1/auth/refresh` | cookie |
| `POST` | `/api/v1/auth/logout` | cookie |
| `GET` | `/api/v1/me` | autenticado |
| `POST` | `/api/v1/documents` | `knowledge_admin`, `admin` |
| `GET` | `/api/v1/documents` | `knowledge_admin`, `admin` |
| `POST` | `/api/v1/chat` | excepto `auditor` |
| `GET` | `/api/v1/conversations` | propias |
| `GET` | `/api/v1/admin/metrics` | `cs_manager`, `admin` |
| `GET` | `/api/v1/audit` | `auditor`, `admin` |
| `GET` | `/healthz`, `/readyz` | público |

## Seguridad en desarrollo

- `.env` no se versiona.
- `JWT_SECRET` e `IP_HASH_SALT` deben cambiarse antes de producción.
- `REFRESH_COOKIE_SECURE=true` es obligatorio con HTTPS.
- `ENABLE_DOCS=false` en producción.
- No subir documentos reales de clientes al repositorio ni a la demo pública.

## Problemas frecuentes

**`ConnectionRefusedError` en tests o API**  
PostgreSQL no está corriendo. Ejecuta `docker compose up -d` en `infra` y espera a que el contenedor esté `healthy`.

**`sentence_transformers` no instalado**  
Ejecuta `uv sync --extra embeddings` o usa `EMBEDDING_BACKEND=hashing` solo para tests.

**`LLM_UNAVAILABLE`**  
Comprueba `ollama list`, que `qwen2.5:3b` esté descargado y que `OLLAMA_BASE_URL` apunte al servicio.

## Smoke test validado (Fase 5)

Ejecución real sobre PostgreSQL + `sentence-transformers` + Ollama, sin dobles:

1. `POST /documents` con un Markdown de política de devoluciones → `202`.
2. `uv run python -m app.workers.ingest --once` → documento `indexed`, `chunks=1`, `page_count=1`.
3. `POST /chat` con la pregunta "¿Cuántos días hay para devolver un producto?" → `200`, `status=answered`, respuesta `30` y 1 cita con título y página.
4. `DELETE /documents/{id}` → `204`.

Las citas se validan contra el texto del chunk recuperado; si el modelo devuelve una cita vacía, se deriva de la evidencia almacenada y nunca se inventa texto.
