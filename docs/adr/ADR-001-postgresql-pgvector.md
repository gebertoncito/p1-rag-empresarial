# ADR-001 — Usar PostgreSQL + pgvector como almacén vectorial del MVP

- **Estado:** Aceptado
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Reemplaza a:** ninguno
- **Relacionado con:** Fase 1, definición del problema

---

## Contexto

P1 necesita almacenar documentos, fragmentos, embeddings, metadata de permisos y relaciones de auditoría. El asistente debe recuperar únicamente fragmentos que el usuario puede ver y devolver citas verificables.

Restricciones del MVP:

- Un solo tenant.
- Hasta 100 documentos y ~10.000 chunks.
- PostgreSQL ya está disponible en Docker y es una tecnología conocida por el usuario.
- Presupuesto de desarrollo: 0 USD.
- 16 GB de RAM, sin GPU.
- Necesidad de filtros de ACL, transacciones, backups y joins.
- No se quiere operar un servicio adicional solo para vectores.

La pregunta es: **¿usamos una base de datos vectorial dedicada o PostgreSQL con pgvector?**

---

## Decisión

Usar **PostgreSQL 18 + pgvector 1.0.0** como almacén único de documentos, chunks, embeddings, metadata y ACL.

Detalles:

- Embeddings en una columna `vector(n)`; `n` se decide en Fase 3 según el modelo.
- Índice **HNSW** para búsqueda aproximada; parámetros iniciales `m=16`, `ef_construction=64`, `ef_search=40`, a ajustar con benchmark.
- Búsqueda híbrida:
  - Vectorial con `<=>` (distancia coseno) o el operador que corresponda al modelo.
  - Full-text de PostgreSQL con `tsvector`/`tsquery`.
  - Fusión de rankings con **Reciprocal Rank Fusion (RRF)** en la aplicación.
- Filtro de ACL en la misma consulta SQL, usando `allowed_roles` y un índice GIN.
- `pg_trgm` y `unaccent` para búsqueda tolerante a acentos y errores tipográficos.
- Migraciones con Alembic.
- Backups y restore con las herramientas estándar de PostgreSQL.

---

## Alternativas consideradas

### 1. Chroma

**Ventajas:** fácil de empezar, modo embebido, API sencilla, buena para prototipos.

**Por qué no:**

- Añade otro almacén que hay que operar, respaldar y mantener coherente con PostgreSQL.
- La ACL y los metadatos relacionales quedan duplicados o delegados a un sistema menos maduro para joins y transacciones.
- Para un portfolio empresarial, “un solo motor” es más defendible que “otra dependencia porque era fácil”.

### 2. Qdrant

**Ventajas:** motor vectorial especializado, buen filtrado, escalado horizontal, API madura.

**Por qué no:**

- Es la mejor opción si el problema fuera escala masiva o multi-tenant con millones de vectores.
- Para 10.000 chunks es infraestructura innecesaria.
- Obliga a duplicar ACL y a mantener dos sistemas consistentes.
- Añade coste operativo y otra cosa que aprender en el MVP.

### 3. Pinecone u otro servicio gestionado

**Ventajas:** poco mantenimiento, escala gestionada.

**Por qué no:**

- Coste recurrente y datos fuera del entorno local.
- Vendor lock-in.
- No encaja con el objetivo de coste 0 y privacidad por defecto.
- No demuestra comprensión de retrieval; demuestra saber contratar un servicio.

### 4. OpenSearch

**Ventajas:** búsqueda híbrida madura, análisis de texto, filtros.

**Por qué no:**

- Cluster JVM pesado para 16 GB de RAM.
- Overkill operativo para el MVP.
- Más tiempo en infraestructura que en el problema de RAG.

### 5. SQLite + sqlite-vec

**Ventajas:** cero infraestructura, muy simple, suficiente para un prototipo local.

**Por qué no:**

- Menos adecuado para concurrencia, RBAC y operación multi-usuario.
- El usuario ya tiene PostgreSQL y Docker.
- No demuestra las decisiones de ACL, transacciones y backups que un puesto backend + IA valora.

---

## Consecuencias

### Positivas

- **Un solo motor:** documentos, chunks, embeddings, ACL y auditoría viven juntos.
- **ACL en SQL:** el filtro de permisos se aplica antes de recuperar, no después.
- **Transacciones:** una ingesta puede fallar sin dejar datos a medias.
- **Joins:** citas, documentos, usuarios y auditoría se consultan sin sincronización entre sistemas.
- **Backups y restore:** herramientas estándar y conocidas.
- **Coste 0:** ya está en Docker.
- **Defendible en entrevista:** se puede explicar por qué no se añadió una base vectorial dedicada.

### Negativas

- Hay que tunear el índice y medir latencia.
- Menos funcionalidades especializadas que un motor vectorial dedicado.
- El rendimiento a gran escala no está garantizado.
- El equipo debe cuidar vacuum, estadísticas, índices y memoria.

### Neutras

- El modelo de embeddings puede cambiar; la columna y el índice se migran.
- La búsqueda híbrida se implementa en la aplicación, no “gratis” en la base.

---

## Condiciones para revisar esta decisión

Revisar ADR-001 si ocurre cualquiera de estas condiciones:

1. Más de **1 millón de chunks**.
2. Más de **50 usuarios concurrentes** con latencia de retrieval p95 > 200 ms después de tunear.
3. Necesidad real de **multi-tenant** con aislamiento fuerte.
4. Necesidad de búsqueda vectorial distribuida o sharding.
5. Coste de operación de PostgreSQL mayor que el de un servicio especializado.
6. Requisitos de compliance que obliguen a separar el almacén vectorial.

Mientras no ocurra, añadir otra base de datos sería complejidad sin evidencia.

---

## Notas de implementación

- La dimensión del vector se decide en Fase 3/5; no se hardcodea antes de elegir el modelo.
- El índice HNSW se crea después de la ingesta inicial, no antes de cada documento.
- Las consultas de recuperación deben incluir el filtro de ACL en el `WHERE`; nunca recuperar y filtrar en Python.
- El benchmark debe medir `Recall@5` y latencia, no solo “funciona”.
- Si el modelo de embeddings cambia, se reindexa en una migración controlada.
- Los parámetros de HNSW son un punto de partida, no una verdad revelada.

---

## Referencias

- pgvector: <https://github.com/pgvector/pgvector>
- PostgreSQL 18: <https://www.postgresql.org/docs/18/>
- PostgreSQL full-text search: <https://www.postgresql.org/docs/18/textsearch.html>
- pg_trgm: <https://www.postgresql.org/docs/18/pgtrgm.html>
- HNSW: <https://arxiv.org/abs/1603.09320>
- Reciprocal Rank Fusion: <https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf>
