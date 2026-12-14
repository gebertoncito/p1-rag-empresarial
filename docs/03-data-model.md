# Modelo de datos — Fase 3

> **Estado:** propuesta para revisión y cierre — 2026-12-14  
> **Proyecto:** P1 — Asistente RAG empresarial  
> **Motor:** PostgreSQL 18 + pgvector 1.0.0  
> **Fuente:** [`02-requirements.md`](02-requirements.md)

---

## 1. Principios

1. **UUIDv4 opacos** para todas las entidades expuestas por API.
2. **UTC** en todas las fechas (`timestamptz`).
3. **La ACL vive en `documents`.** Los chunks heredan permisos por join; no se duplica la ACL.
4. **`allowed_roles` es el único campo de enforcement.** `department` y `sensitivity` son metadata de clasificación.
5. **No se usa soft delete genérico.** Documentos se archivan con `archived_at`; conversaciones usan `deleted_at`; la auditoría se conserva.
6. **Las citas guardan una instantánea mínima** para que el historial sea legible, pero se revalida la ACL al leer.
7. **Migraciones con Alembic.** Ningún cambio de esquema se hace a mano en producción.
8. **La dimensión del vector es fija por columna.** El valor provisional es 384; si cambia el modelo, se migra y se reindexa.

---

## 2. Enums

```sql
CREATE TYPE user_role AS ENUM (
  'support_agent',
  'cs_manager',
  'knowledge_admin',
  'auditor',
  'admin'
);

CREATE TYPE document_status AS ENUM (
  'pending',
  'processing',
  'indexed',
  'failed',
  'archived'
);

CREATE TYPE sensitivity_level AS ENUM (
  'public',
  'internal',
  'confidential',
  'restricted'
);

CREATE TYPE ingestion_status AS ENUM (
  'pending',
  'processing',
  'retry',
  'done',
  'failed'
);

CREATE TYPE ingestion_job_type AS ENUM (
  'ingest',
  'reindex'
);

CREATE TYPE message_role AS ENUM (
  'user',
  'assistant'
);

CREATE TYPE message_status AS ENUM (
  'answered',
  'insufficient_evidence',
  'error'
);
```

---

## 3. ERD

```mermaid
erDiagram
  USERS ||--o{ REFRESH_TOKENS : has
  USERS ||--o{ DOCUMENTS : uploads
  USERS ||--o{ CONVERSATIONS : owns
  USERS ||--o{ AUDIT_EVENTS : acts
  DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
  DOCUMENTS ||--o{ INGESTION_JOBS : processed_by
  CONVERSATIONS ||--o{ MESSAGES : contains
  MESSAGES ||--o{ MESSAGE_CITATIONS : cites
  DOCUMENT_CHUNKS ||--o{ MESSAGE_CITATIONS : referenced
  DOCUMENTS ||--o{ MESSAGE_CITATIONS : source

  USERS {
    uuid id PK
    text username
    text password_hash
    user_role role
    boolean is_active
    integer token_version
    timestamptz created_at
    timestamptz updated_at
    timestamptz last_login_at
  }

  REFRESH_TOKENS {
    uuid id PK
    uuid user_id FK
    text token_hash
    uuid family_id
    uuid replaced_by_id FK
    timestamptz expires_at
    timestamptz revoked_at
    timestamptz created_at
    timestamptz last_used_at
  }

  DOCUMENTS {
    uuid id PK
    text title
    text original_filename
    text storage_key
    text mime_type
    bigint size_bytes
    text sha256
    text department
    sensitivity_level sensitivity
    user_role_array allowed_roles
    document_status status
    text error_code
    integer page_count
    integer chunk_count
    uuid created_by FK
    timestamptz created_at
    timestamptz updated_at
    timestamptz indexed_at
    timestamptz archived_at
  }

  DOCUMENT_CHUNKS {
    uuid id PK
    uuid document_id FK
    integer chunk_index
    text content
    text search_text
    text content_hash
    integer page_start
    integer page_end
    text section
    integer token_count
    vector384 embedding
    text embedding_model
    integer embedding_version
    tsvector tsv
    timestamptz created_at
  }

  INGESTION_JOBS {
    uuid id PK
    uuid document_id FK
    ingestion_job_type job_type
    ingestion_status status
    integer attempts
    integer max_attempts
    timestamptz run_after
    timestamptz locked_at
    text locked_by
    text last_error
    timestamptz created_at
    timestamptz updated_at
    timestamptz finished_at
  }

  CONVERSATIONS {
    uuid id PK
    uuid user_id FK
    text title
    timestamptz created_at
    timestamptz updated_at
    timestamptz deleted_at
  }

  MESSAGES {
    uuid id PK
    uuid conversation_id FK
    message_role role
    text content
    message_status status
    text model
    text prompt_version
    integer prompt_tokens
    integer completion_tokens
    integer latency_ms
    timestamptz created_at
  }

  MESSAGE_CITATIONS {
    uuid id PK
    uuid message_id FK
    uuid document_id FK
    uuid chunk_id FK
    integer rank
    text document_title_snapshot
    text snippet_snapshot
    integer page
    text section
    timestamptz created_at
  }

  AUDIT_EVENTS {
    uuid id PK
    timestamptz created_at
    uuid actor_id
    user_role actor_role
    text action
    text resource_type
    uuid resource_id
    text outcome
    text request_id
    text ip_hash
    jsonb metadata
  }
```

`user_role_array` y `vector384` son notaciones del diagrama; en PostgreSQL son `user_role[]` y `vector(384)`.

---

## 4. Tablas

### 4.1 `users`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK, default `gen_random_uuid()` | Opaco |
| `username` | `text` | NOT NULL, longitud 3–100 | Se compara en minúsculas |
| `password_hash` | `text` | NOT NULL | Argon2id |
| `role` | `user_role` | NOT NULL | Un rol por usuario en MVP |
| `is_active` | `boolean` | NOT NULL, default true | Desactivar, no borrar |
| `token_version` | `integer` | NOT NULL, default 1 | Invalida access tokens |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | UTC |
| `updated_at` | `timestamptz` | NOT NULL, default `now()` | UTC |
| `last_login_at` | `timestamptz` | NULL | UTC |

Índices:

```sql
CREATE UNIQUE INDEX users_username_lower_uidx ON users (lower(username));
CREATE INDEX users_role_idx ON users (role) WHERE is_active;
```

Reglas:

- No se borran usuarios con documentos o auditoría; se desactivan.
- `token_version` se incrementa al cambiar rol, desactivar o forzar logout global.
- El último `admin` activo no puede degradarse ni desactivarse.

### 4.2 `refresh_tokens`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `user_id` | `uuid` | FK `users(id)` ON DELETE CASCADE | |
| `token_hash` | `text` | NOT NULL, UNIQUE | SHA-256 del token opaco |
| `family_id` | `uuid` | NOT NULL | Agrupa la cadena de rotación |
| `replaced_by_id` | `uuid` | FK self, NULL | Trazabilidad de rotación |
| `expires_at` | `timestamptz` | NOT NULL | 7 días |
| `revoked_at` | `timestamptz` | NULL | Revocación |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |
| `last_used_at` | `timestamptz` | NULL | |
| `user_agent` | `text` | NULL | Sanitizado, longitud limitada |
| `ip_hash` | `text` | NULL | Hash, no IP en claro |

Índices:

```sql
CREATE UNIQUE INDEX refresh_tokens_hash_uidx ON refresh_tokens (token_hash);
CREATE INDEX refresh_tokens_user_family_idx ON refresh_tokens (user_id, family_id);
CREATE INDEX refresh_tokens_expires_idx ON refresh_tokens (expires_at);
```

Reglas:

- Solo se guarda el hash; el token original nunca se almacena.
- Reutilizar un token ya rotado revoca toda la familia.
- Los tokens expirados se purgan después de 30 días.

### 4.3 `documents`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `title` | `text` | NOT NULL, 1–300 | Visible en citas |
| `original_filename` | `text` | NOT NULL, 1–255 | Solo metadata; nunca se usa como ruta |
| `storage_key` | `text` | NOT NULL, UNIQUE | Clave opaca |
| `mime_type` | `text` | NOT NULL | Validado por firma |
| `size_bytes` | `bigint` | NOT NULL, > 0 | ≤ 20 MB |
| `sha256` | `text` | NOT NULL, UNIQUE, CHECK 64 hex | Deduplicación |
| `department` | `text` | NOT NULL | Metadata de clasificación |
| `sensitivity` | `sensitivity_level` | NOT NULL | Metadata |
| `allowed_roles` | `user_role[]` | NOT NULL, cardinalidad > 0 | Enforcement |
| `status` | `document_status` | NOT NULL, default `pending` | |
| `error_code` | `text` | NULL | Sanitizado |
| `page_count` | `integer` | NULL, ≥ 1 | PDF |
| `chunk_count` | `integer` | NOT NULL, default 0 | |
| `created_by` | `uuid` | FK `users(id)` ON DELETE RESTRICT | |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |
| `updated_at` | `timestamptz` | NOT NULL, default `now()` | |
| `indexed_at` | `timestamptz` | NULL | Última indexación correcta |
| `archived_at` | `timestamptz` | NULL | Archivado |

Índices:

```sql
CREATE UNIQUE INDEX documents_sha256_uidx ON documents (sha256);
CREATE UNIQUE INDEX documents_storage_key_uidx ON documents (storage_key);
CREATE INDEX documents_allowed_roles_gin ON documents USING gin (allowed_roles);
CREATE INDEX documents_status_created_idx ON documents (status, created_at DESC);
CREATE INDEX documents_department_idx ON documents (department);
CREATE INDEX documents_sensitivity_idx ON documents (sensitivity);
```

Reglas:

- `allowed_roles` no puede estar vacío.
- `archived_at` no nulo implica `status = 'archived'`.
- Un documento archivado no aparece en retrieval.
- El borrado físico se documenta y elimina archivo, chunks y jobs; la auditoría se conserva.
- `storage_key` se genera con UUID y extensión validada, nunca con el nombre original.

### 4.4 `document_chunks`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `document_id` | `uuid` | FK `documents(id)` ON DELETE CASCADE | |
| `chunk_index` | `integer` | NOT NULL, ≥ 0 | Orden dentro del documento |
| `content` | `text` | NOT NULL | Texto original del chunk |
| `search_text` | `text` | NOT NULL | Texto normalizado para FTS |
| `content_hash` | `text` | NOT NULL, CHECK 64 hex | Detección de duplicados internos |
| `page_start` | `integer` | NULL, ≥ 1 | PDF |
| `page_end` | `integer` | NULL, ≥ `page_start` | PDF |
| `section` | `text` | NULL | Encabezado/sección |
| `token_count` | `integer` | NOT NULL, > 0 | Tokenizador del modelo |
| `embedding` | `vector(384)` | NOT NULL | Provisional |
| `embedding_model` | `text` | NOT NULL | Modelo usado |
| `embedding_version` | `integer` | NOT NULL, default 1 | Versionado |
| `tsv` | `tsvector` | GENERATED ALWAYS AS (`to_tsvector('spanish', search_text)`) STORED | Full-text |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |

Índices:

```sql
CREATE UNIQUE INDEX chunks_document_index_uidx
  ON document_chunks (document_id, chunk_index);

CREATE INDEX chunks_document_idx ON document_chunks (document_id);

CREATE INDEX chunks_embedding_hnsw
  ON document_chunks USING hnsw (embedding vector_cosine_ops)
  WITH (m = 16, ef_construction = 64);

CREATE INDEX chunks_tsv_gin ON document_chunks USING gin (tsv);
```

Reglas:

- `search_text` se calcula en la ingesta como `lower(unaccent(content))`; el `tsv` se genera desde ahí.
- `embedding_model` y `embedding_version` permiten detectar chunks obsoletos.
- No se mezclan dimensiones ni modelos en la misma columna.
- Si cambia la dimensión, se crea una migración con nueva columna/tabla y reindexación controlada.

### 4.5 `ingestion_jobs`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `document_id` | `uuid` | FK `documents(id)` ON DELETE CASCADE | |
| `job_type` | `ingestion_job_type` | NOT NULL | `ingest` o `reindex` |
| `status` | `ingestion_status` | NOT NULL, default `pending` | |
| `attempts` | `integer` | NOT NULL, default 0 | |
| `max_attempts` | `integer` | NOT NULL, default 3 | |
| `run_after` | `timestamptz` | NOT NULL, default `now()` | Backoff |
| `locked_at` | `timestamptz` | NULL | Lease |
| `locked_by` | `text` | NULL | Worker ID |
| `last_error` | `text` | NULL | Sanitizado |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |
| `updated_at` | `timestamptz` | NOT NULL, default `now()` | |
| `finished_at` | `timestamptz` | NULL | |

Índices:

```sql
CREATE UNIQUE INDEX ingestion_jobs_one_active_per_document
  ON ingestion_jobs (document_id)
  WHERE status IN ('pending', 'processing', 'retry');

CREATE INDEX ingestion_jobs_poll_idx
  ON ingestion_jobs (status, run_after, created_at);
```

Reglas:

- Un solo job activo por documento.
- El worker reclama con `FOR UPDATE SKIP LOCKED`.
- Un lease vencido (> 10 min) se recupera y vuelve a `retry`.
- `last_error` nunca contiene rutas internas ni stack traces completos.
- Los jobs `done`/`failed` se purgan después de 30 días; la auditoría conserva lo relevante.

### 4.6 `conversations`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `user_id` | `uuid` | FK `users(id)` ON DELETE CASCADE | Dueño |
| `title` | `text` | NOT NULL, 1–120 | Derivado de la primera pregunta |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |
| `updated_at` | `timestamptz` | NOT NULL, default `now()` | |
| `deleted_at` | `timestamptz` | NULL | Borrado lógico |

Índices:

```sql
CREATE INDEX conversations_user_updated_idx
  ON conversations (user_id, updated_at DESC)
  WHERE deleted_at IS NULL;
```

Reglas:

- Solo el dueño puede listar/leer/borrar.
- Borrar una conversación borra mensajes y citas en la misma transacción; auditoría se conserva.
- El título se genera con la primera pregunta truncada; no se usa un LLM.

### 4.7 `messages`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `conversation_id` | `uuid` | FK `conversations(id)` ON DELETE CASCADE | |
| `role` | `message_role` | NOT NULL | `user`/`assistant` |
| `content` | `text` | NOT NULL | Texto |
| `status` | `message_status` | NOT NULL | |
| `model` | `text` | NULL | Modelo LLM |
| `prompt_version` | `text` | NULL | Versionado de prompt |
| `prompt_tokens` | `integer` | NULL | Métrica |
| `completion_tokens` | `integer` | NULL | Métrica |
| `latency_ms` | `integer` | NULL | Métrica |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |

Índices:

```sql
CREATE INDEX messages_conversation_created_idx
  ON messages (conversation_id, created_at);
```

Reglas:

- `status = error` no debería persistirse como respuesta visible; se usa para diagnóstico si se decide guardar.
- No se guardan prompts completos ni evidencia; solo la respuesta y sus citas.
- El contenido se escapa al renderizar.

### 4.8 `message_citations`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `message_id` | `uuid` | FK `messages(id)` ON DELETE CASCADE | |
| `document_id` | `uuid` | FK `documents(id)` ON DELETE SET NULL | Puede desaparecer |
| `chunk_id` | `uuid` | FK `document_chunks(id)` ON DELETE SET NULL | Puede desaparecer |
| `rank` | `integer` | NOT NULL, 1–5 | Orden de cita |
| `document_title_snapshot` | `text` | NOT NULL | Instantánea |
| `snippet_snapshot` | `text` | NOT NULL | Instantánea |
| `page` | `integer` | NULL | |
| `section` | `text` | NULL | |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |

Índices:

```sql
CREATE UNIQUE INDEX message_citations_unique_chunk
  ON message_citations (message_id, chunk_id)
  WHERE chunk_id IS NOT NULL;

CREATE INDEX message_citations_message_idx
  ON message_citations (message_id, rank);
```

Reglas:

- La instantánea permite mostrar el historial aunque el chunk se reindexe.
- Al leer historial, se revalida la ACL del documento. Si el usuario ya no tiene acceso, se omite la cita o se muestra “fuente no disponible” sin snippet.
- Si `document_id` es NULL, no se muestra contenido.
- No se guarda el texto completo del documento, solo el snippet citado.

### 4.9 `audit_events`

| Columna | Tipo | Restricciones | Notas |
|---|---|---|---|
| `id` | `uuid` | PK | |
| `created_at` | `timestamptz` | NOT NULL, default `now()` | |
| `actor_id` | `uuid` | NULL | Sin FK para conservar historial |
| `actor_role` | `user_role` | NULL | Instantánea |
| `action` | `text` | NOT NULL | Ej. `document.uploaded` |
| `resource_type` | `text` | NULL | |
| `resource_id` | `uuid` | NULL | |
| `outcome` | `text` | NOT NULL | `success`/`denied`/`failure` |
| `request_id` | `text` | NULL | Correlación |
| `ip_hash` | `text` | NULL | Hash |
| `metadata` | `jsonb` | NOT NULL, default `{}` | Sanitizado |

Índices:

```sql
CREATE INDEX audit_events_created_idx ON audit_events (created_at DESC);
CREATE INDEX audit_events_actor_idx ON audit_events (actor_id, created_at DESC);
CREATE INDEX audit_events_action_idx ON audit_events (action, created_at DESC);
CREATE INDEX audit_events_resource_idx ON audit_events (resource_type, resource_id);
CREATE INDEX audit_events_request_idx ON audit_events (request_id);
```

Reglas:

- `metadata` no contiene contenido documental, preguntas/respuestas completas, tokens ni contraseñas.
- `actor_id` no tiene FK para que el evento sobreviva a cualquier cambio de usuario.
- Retención 180 días; purga documentada.
- Acciones administrativas críticas y su evento se escriben en la misma transacción.

---

## 5. Resumen de índices

| Tabla | Índice | Tipo | Propósito |
|---|---|---|---|
| `users` | `lower(username)` | B-tree unique | Login case-insensitive |
| `refresh_tokens` | `token_hash` | B-tree unique | Validación |
| `refresh_tokens` | `(user_id, family_id)` | B-tree | Revocación de familia |
| `documents` | `sha256` | B-tree unique | Duplicados |
| `documents` | `storage_key` | B-tree unique | Archivo |
| `documents` | `allowed_roles` | GIN | ACL |
| `documents` | `(status, created_at)` | B-tree | Listado |
| `document_chunks` | `(document_id, chunk_index)` | B-tree unique | Orden |
| `document_chunks` | `embedding` | HNSW | Vectorial |
| `document_chunks` | `tsv` | GIN | Full-text |
| `ingestion_jobs` | `document_id` parcial | B-tree unique | Un job activo |
| `ingestion_jobs` | `(status, run_after)` | B-tree | Polling |
| `conversations` | `(user_id, updated_at)` parcial | B-tree | Historial |
| `messages` | `(conversation_id, created_at)` | B-tree | Turnos |
| `message_citations` | `(message_id, chunk_id)` | B-tree unique | Citas |
| `audit_events` | `created_at`, `actor_id`, `action` | B-tree | Filtros |

---

## 6. ACL y retrieval

### 6.1 Predicado de autorización

```sql
d.status = 'indexed'
AND d.archived_at IS NULL
AND (
  $1 = 'admin'
  OR d.allowed_roles @> ARRAY[$1]::user_role[]
)
```

- `$1` es el rol del usuario autenticado.
- `admin` ve todo; el resto solo si su rol está en `allowed_roles`.
- `auditor` no llega a este endpoint; se bloquea antes.
- `knowledge_admin` no ve contenido automáticamente: debe estar en `allowed_roles` o ser `admin`. Puede gestionar metadata/ACL sin leer el texto.

### 6.2 Consulta híbrida (esquema)

```sql
WITH authorized AS (
  SELECT
    c.id,
    c.document_id,
    c.content,
    c.embedding,
    c.tsv,
    c.chunk_index
  FROM document_chunks c
  JOIN documents d ON d.id = c.document_id
  WHERE d.status = 'indexed'
    AND d.archived_at IS NULL
    AND ($1 = 'admin' OR d.allowed_roles @> ARRAY[$1]::user_role[])
),
vector_hits AS (
  SELECT
    id,
    row_number() OVER (ORDER BY embedding <=> $2) AS rank
  FROM authorized
  ORDER BY embedding <=> $2
  LIMIT 20
),
text_query AS (
  SELECT websearch_to_tsquery('spanish', unaccent($3)) AS query
),
text_hits AS (
  SELECT
    a.id,
    row_number() OVER (ORDER BY ts_rank_cd(a.tsv, q.query) DESC) AS rank
  FROM authorized a, text_query q
  WHERE a.tsv @@ q.query
  ORDER BY ts_rank_cd(a.tsv, q.query) DESC
  LIMIT 20
),
fused AS (
  SELECT id, SUM(1.0 / (60 + rank)) AS rrf_score
  FROM (
    SELECT id, rank FROM vector_hits
    UNION ALL
    SELECT id, rank FROM text_hits
  ) ranked
  GROUP BY id
)
SELECT
  a.id AS chunk_id,
  a.document_id,
  a.content,
  f.rrf_score
FROM fused f
JOIN authorized a ON a.id = f.id
ORDER BY f.rrf_score DESC, a.id
LIMIT $4;
```

Notas:

- La ACL se aplica en `authorized` antes de los `LIMIT`.
- `$2` es el vector de consulta; `$3` es la pregunta normalizada.
- `$4` es `top_k` (5 por defecto, máximo 10).
- El evidence gate se evalúa en la aplicación con los scores crudos del mejor candidato; no se usa solo `rrf_score`.

### 6.3 Full-text en español

- `search_text` se guarda normalizado: `lower(unaccent(content))`.
- `tsv` se genera con `to_tsvector('spanish', search_text)`.
- La consulta usa `websearch_to_tsquery('spanish', unaccent($3))`.
- `pg_trgm` se usa para búsqueda administrativa por título y como fallback de consultas muy cortas; no se indexan todos los chunks con trigramas en el MVP.

---

## 7. Retención y borrado

| Dato | Retención | Borrado |
|---|---|---|
| Usuarios | Mientras estén activos | Desactivar; no borrar si tienen historial |
| Refresh tokens | 7 días + 30 días de gracia | Purga programada |
| Documentos | Hasta archivo/borrado físico | Archivo lógico; purga documentada |
| Chunks | Mientras el documento exista | Cascade al borrar documento |
| Conversaciones | Hasta que el usuario las borre | Borrado lógico y luego físico según política |
| Mensajes/citas | Con la conversación | Cascade |
| Jobs | 30 días | Purga |
| Auditoría | 180 días | Purga documentada |
| Logs | 30 días | Rotación local |

La purga de auditoría y documentos debe ser un procedimiento documentado y auditable, no un `DELETE` manual sin registro.

---

## 8. Orden de migraciones

1. Extensiones: `vector`, `pg_trgm`, `unaccent` (ya en `infra/init/01-extensions.sql`).
2. Enums.
3. `users`.
4. `refresh_tokens`.
5. `documents`.
6. `document_chunks`.
7. `ingestion_jobs`.
8. `conversations`.
9. `messages`.
10. `message_citations`.
11. `audit_events`.
12. Índices (incluido HNSW y GIN).
13. Datos semilla de desarrollo (usuarios y documentos sintéticos) solo en scripts de seed, nunca en migraciones.

La primera migración se crea en Fase 5. Esta fase solo fija el diseño.

---

## 9. Decisiones abiertas

| Decisión | Estado | Cuándo |
|---|---|---|
| Dimensión final del embedding | Provisional 384 | Fase 5, tras benchmark |
| Política exacta de redacción de citas históricas | Propuesta: omitir/redactar sin snippet | Fase 4/5 |
| Borrado físico de documentos | Documentado, no endpoint MVP | Fase 9 |
| Rate limit compartido | En memoria en MVP | Si hay varias réplicas |
| Particionado de auditoría | No necesario a este volumen | Si supera millones de eventos |
| `tenant_id` | Fuera de alcance | Multi-tenant futuro |

---

## 10. Criterios de aceptación del modelo

- [ ] Todas las tablas tienen PK UUID y timestamps UTC.
- [ ] `allowed_roles` es el único enforcement de contenido.
- [ ] La ACL se aplica antes del `LIMIT`.
- [ ] Los chunks guardan modelo y versión de embedding.
- [ ] Hay un solo job activo por documento.
- [ ] La reindexación no deja el documento invisible.
- [ ] Las citas guardan instantánea y se revalidan al leer.
- [ ] La auditoría no contiene contenido sensible.
- [ ] Los índices cubren ACL, vector, full-text y polling.
- [ ] Las migraciones están ordenadas y son reproducibles.
