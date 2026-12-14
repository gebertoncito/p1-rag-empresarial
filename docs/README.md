# Documentación — P1 RAG empresarial

Este directorio contiene las decisiones y artefactos del proyecto. La documentación de trabajo está en español; el README de portfolio se traducirá al inglés en la Fase 10.

## Fases

| Fase | Documento | Estado |
|---|---|---|
| 1. Definición del problema | [01-problem-definition.md](01-problem-definition.md) | Completada y aprobada |
| 2. Requisitos | [02-requirements.md](02-requirements.md) | Completada y aprobada |
| 3. Arquitectura y diseño | [03-architecture.md](03-architecture.md) | Completada y aprobada |
| 4. Seguridad y amenazas | [04-security.md](04-security.md) | Completada — pendiente de aprobación |
| 5. Implementación | Pendiente | — |
| 6. Calidad y evaluación | Pendiente | — |
| 7. DevOps y MLOps | Pendiente | — |
| 8. Observabilidad | Pendiente | — |
| 9. Despliegue y operación | Pendiente | — |
| 10. Documentación profesional | Pendiente | — |
| 11. Preparación para el mercado laboral | Pendiente | — |

## Architecture Decision Records

| ADR | Decisión | Estado |
|---|---|---|
| [ADR-001](adr/ADR-001-postgresql-pgvector.md) | PostgreSQL + pgvector como almacén vectorial | Aceptado |
| [ADR-002](adr/ADR-002-ingestion-queue.md) | Cola de ingesta durable en PostgreSQL | Aceptado |
| [ADR-003](adr/ADR-003-document-storage.md) | Almacenamiento local tras interfaz | Aceptado |
| [ADR-004](adr/ADR-004-embedding-runtime.md) | Embeddings locales en proceso | Aceptado |
| [ADR-005](adr/ADR-005-auth-session.md) | JWT corto + refresh rotativo | Aceptado |
| [ADR-006](adr/ADR-006-modular-monolith.md) | Monolito modular con worker | Aceptado |
| [ADR-007](adr/ADR-007-chunking-evidence.md) | Chunking estructural y evidence gate | Aceptado |
| [ADR-008](adr/ADR-008-prompt-injection.md) | Defensa estructural contra prompt injection | Propuesto |

## Artefactos de Fase 3

- [Arquitectura](03-architecture.md)
- [Modelo de datos](03-data-model.md)
- [Contrato de API](03-api-contract.md)

## Artefactos de Fase 4

- [Seguridad y modelo de amenazas](04-security.md)

## Principios

1. La evidencia manda: ningún número del README se escribe a mano.
2. La seguridad no es una fase final: ACL, prompt injection y secretos se diseñan desde el inicio.
3. No se avanza de fase sin criterios de aceptación y preguntas de comprensión.
4. Cada dependencia y cada servicio deben justificar su coste operativo.
5. El proyecto debe poder explicarse en una entrevista sin decir “lo hice con un framework”.
6. Licencia del proyecto: MIT (ver `LICENSE` en la raíz).
