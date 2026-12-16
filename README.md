# P1 — Asistente RAG empresarial

Asistente interno de documentación con recuperación aumentada, citas verificables y control de acceso por documento.

> Proyecto de portafolio. La empresa, los usuarios y los volúmenes son ficticios. No se usan datos reales de clientes.

## Estado

| Fase | Estado |
|---|---|
| 1. Definición del problema | Completada y aprobada |
| 2. Requisitos | Completada y aprobada |
| 3. Arquitectura y diseño | Completada y aprobada |
| 4. Seguridad y amenazas | Completada y aprobada |
| 5. Implementación | Implementada; pendiente de revisión |
| 6. Calidad y evaluación | Pendiente |
| 7. DevOps y MLOps | Pendiente |
| 8. Observabilidad | Pendiente |
| 9. Despliegue y operación | Pendiente |
| 10. Documentación profesional | Pendiente |
| 11. Preparación para el mercado laboral | Pendiente |

## Problema

Los equipos de soporte pierden tiempo buscando información en documentos dispersos. La búsqueda por palabras clave no entiende preguntas naturales y no distingue permisos. Un chatbot sin ACL puede filtrar información confidencial.

Este proyecto construye un asistente que:

- Recupera solo documentos autorizados para el rol del usuario.
- Responde con citas a documento y página/sección.
- Rechaza responder cuando no hay evidencia suficiente.
- Se evalúa con un set gold y métricas reproducibles.

## Alcance MVP

Incluye autenticación, RBAC, carga de PDF/DOCX/TXT/MD, ingesta, embeddings locales, PostgreSQL + pgvector, búsqueda híbrida, respuestas con citas, rechazo, historial, panel de administración, auditoría, API FastAPI, UI Next.js, Docker Compose y evaluación.

No incluye OCR, SSO, multi-tenant, conectores a Confluence/SharePoint, fine-tuning, voz, búsqueda web, herramientas que ejecuten acciones, mobile ni SLA de producción.

## Decisiones clave

| Decisión | Razón |
|---|---|
| PostgreSQL + pgvector | Un solo motor para documentos, vectores, ACL y auditoría |
| Pipeline RAG propio | Entender y defender retrieval, citas y evaluación |
| LLM local con Ollama | Coste 0 y privacidad por defecto |
| Embeddings locales | Evitar enviar documentos a terceros |
| ACL en SQL | Nunca recuperar y filtrar después |
| Sin fine-tuning | RAG maneja conocimiento cambiante y permisos |
| Monolito modular + worker | Simplicidad sin bloquear la ingesta |
| Cola de ingesta en PostgreSQL | Sin Redis en el MVP; jobs durables y observables |
| Archivos en volumen local | Con interfaz para migrar a S3/MinIO |
| Embeddings locales en proceso | Coste 0 y privacidad por defecto |

Detalle: [ADR-001 — PostgreSQL + pgvector](docs/adr/ADR-001-postgresql-pgvector.md).

## Arquitectura

- [Fase 3 — Arquitectura y diseño](docs/03-architecture.md)
- [Modelo de datos](docs/03-data-model.md)
- [Contrato de API](docs/03-api-contract.md)
- [Fase 4 — Seguridad y amenazas](docs/04-security.md)
- [ADRs](docs/README.md#architecture-decision-records)

## Stack

- Python 3.12 + FastAPI + Pydantic v2
- PostgreSQL 18 + pgvector 1.0.0 + `pg_trgm` + `unaccent`
- SQLAlchemy 2 + Alembic
- Ollama + `qwen2.5:3b` para desarrollo local
- Embeddings multilingües locales con `sentence-transformers`
- Next.js + TypeScript para la UI
- pytest + httpx + testcontainers
- Ruff + Pyright + pre-commit
- Docker + Docker Compose
- GitHub Actions

## Infraestructura local

### Levantar PostgreSQL

```powershell
cd C:\Users\evers\proyectos-ia\p1-rag-empresarial\infra
docker compose up -d
docker compose ps
```

Cadena de conexión local:

```text
postgresql://rag:rag_dev_password@localhost:5433/rag
```

El puerto **5433** se usa para no chocar con un PostgreSQL nativo que ya escucha en 5432.

### Verificar pgvector

```powershell
docker compose exec postgres psql -U rag -d rag -c "SELECT extname, extversion FROM pg_extension WHERE extname IN ('vector','pg_trgm','unaccent');"
```

### Detener

```powershell
docker compose down
```

Para borrar también los datos locales:

```powershell
docker compose down -v
```

## Puesta en marcha de la aplicación

Backend y worker (terminales separadas, desde `backend/`):

```powershell
uv sync --group dev
uv sync --extra embeddings
uv run alembic upgrade head
uv run python -m app.scripts.seed
uv run uvicorn app.main:app --reload --port 8000
uv run python -m app.workers.ingest --once
```

Frontend (desde `frontend/`):

```powershell
npm install
npm run dev
```

La UI queda en `http://localhost:3000` y habla con el backend mediante un rewrite interno en `/api/v1`. Instrucciones detalladas, usuarios de prueba y flujo de verificación en [`backend/README.md`](backend/README.md) y [`frontend/README.md`](frontend/README.md).

## Documentación

- [Índice de documentación](docs/README.md)
- [Fase 1 — Definición del problema](docs/01-problem-definition.md)
- [Fase 2 — Requisitos](docs/02-requirements.md)
- [Fase 3 — Arquitectura y diseño](docs/03-architecture.md)
- [Fase 3 — Modelo de datos](docs/03-data-model.md)
- [Fase 3 — Contrato de API](docs/03-api-contract.md)
- [Fase 4 — Seguridad y amenazas](docs/04-security.md)
- [ADR-001 — PostgreSQL + pgvector](docs/adr/ADR-001-postgresql-pgvector.md)
- [ADR-002 — Cola de ingesta](docs/adr/ADR-002-ingestion-queue.md)
- [ADR-003 — Almacenamiento de documentos](docs/adr/ADR-003-document-storage.md)
- [ADR-004 — Embeddings](docs/adr/ADR-004-embedding-runtime.md)
- [ADR-005 — Autenticación y sesión](docs/adr/ADR-005-auth-session.md)
- [ADR-006 — Monolito modular](docs/adr/ADR-006-modular-monolith.md)
- [ADR-007 — Chunking y evidencia](docs/adr/ADR-007-chunking-evidence.md)
- [ADR-008 — Defensa contra prompt injection](docs/adr/ADR-008-prompt-injection.md)

## Estructura

```text
p1-rag-empresarial/
  docs/
    adr/
      ADR-001-postgresql-pgvector.md
      ADR-002-ingestion-queue.md
      ADR-003-document-storage.md
      ADR-004-embedding-runtime.md
      ADR-005-auth-session.md
      ADR-006-modular-monolith.md
      ADR-007-chunking-evidence.md
      ADR-008-prompt-injection.md
    README.md
    01-problem-definition.md
    02-requirements.md
    03-architecture.md
    03-api-contract.md
    03-data-model.md
    04-security.md
  infra/
    compose.yml
    init/
      01-extensions.sql
  .env.example
  .gitignore
  LICENSE
  README.md
```

La estructura de `backend/`, `web/`, `tests/` y `eval/` está definida en la arquitectura y se crea en la Fase 5.

## Seguridad

- Las credenciales de `compose.yml` son solo para desarrollo local.
- `.env` está ignorado por Git.
- Los documentos se tratan como datos no confiables: pueden contener prompt injection.
- La ACL se aplica en SQL; no se recupera contenido no autorizado.
- No se enviarán documentos a APIs externas sin configuración explícita.

## Licencia

MIT. Consulta [LICENSE](LICENSE).
