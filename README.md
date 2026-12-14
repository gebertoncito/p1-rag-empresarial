# P1 — Asistente RAG empresarial

Asistente interno de documentación con recuperación aumentada, citas verificables y control de acceso por documento.

> Proyecto de portafolio. La empresa, los usuarios y los volúmenes son ficticios. No se usan datos reales de clientes.

## Estado

| Fase | Estado |
|---|---|
| 1. Definición del problema | Completada y aprobada |
| 2. Requisitos | Completada — pendiente de aprobación |
| 3. Arquitectura y diseño | Pendiente |
| 4. Seguridad y amenazas | Pendiente |
| 5. Implementación | Pendiente |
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

Detalle: [ADR-001 — PostgreSQL + pgvector](docs/adr/ADR-001-postgresql-pgvector.md).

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

## Documentación

- [Índice de documentación](docs/README.md)
- [Fase 1 — Definición del problema](docs/01-problem-definition.md)
- [Fase 2 — Requisitos](docs/02-requirements.md)
- [ADR-001 — PostgreSQL + pgvector](docs/adr/ADR-001-postgresql-pgvector.md)

## Estructura

```text
p1-rag-empresarial/
  docs/
    adr/
    README.md
    01-problem-definition.md
    02-requirements.md
  infra/
    compose.yml
    init/
      01-extensions.sql
  .env.example
  .gitignore
  LICENSE
  README.md
```

La estructura de `app/`, `tests/`, `eval/` y `web/` se creará en la Fase 5, después de cerrar requisitos y arquitectura.

## Seguridad

- Las credenciales de `compose.yml` son solo para desarrollo local.
- `.env` está ignorado por Git.
- Los documentos se tratan como datos no confiables: pueden contener prompt injection.
- La ACL se aplica en SQL; no se recupera contenido no autorizado.
- No se enviarán documentos a APIs externas sin configuración explícita.

## Licencia

MIT. Consulta [LICENSE](LICENSE).
