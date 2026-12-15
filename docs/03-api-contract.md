# Contrato de API — Fase 3

> **Estado:** aprobado — 2026-12-14\
> **Base URL:** `/api/v1`  
> **Formato:** JSON UTF-8, salvo subida multipart  
> **Fuente:** [`02-requirements.md`](02-requirements.md)

Este documento fija el contrato de diseño. La especificación OpenAPI definitiva se genera desde FastAPI en Fase 5 y se valida con tests de contrato.

---

## 1. Convenciones

### 1.1 Autenticación

- Access token en `Authorization: Bearer <token>`.
- Nunca en query string, cookies no `HttpOnly` ni `localStorage`.
- El refresh token viaja en cookie `HttpOnly`, `Secure` en producción, `SameSite=Strict`, `Path=/api/v1/auth`.
- Los endpoints de salud no requieren autenticación.

### 1.2 Request ID

- El cliente puede enviar `X-Request-ID`.
- Si no lo envía, el servidor genera uno.
- Se devuelve en la respuesta y en los errores.
- Formato recomendado: UUIDv4 o ULID; longitud máxima 64.

### 1.3 Envelope de error

```json
{
  "code": "FORBIDDEN",
  "message": "No tienes permiso para realizar esta acción.",
  "request_id": "6f1c2a2e-7d9b-4f0e-9c2a-2b6f3d8e1a44",
  "details": null
}
```

Reglas:

- `message` es seguro para el usuario; no incluye SQL, stack traces, rutas internas ni nombres de tablas.
- `details` es opcional y estructurado; nunca contiene secretos.
- El HTTP status y `code` son estables.

### 1.4 Paginación

```text
?limit=20&offset=0
```

- `limit`: 1–100; default 20.
- `offset`: ≥ 0; default 0.
- Orden estable: `created_at DESC, id DESC` salvo que se indique otro.
- Respuesta:

```json
{
  "items": [],
  "total": 0,
  "limit": 20,
  "offset": 0
}
```

### 1.5 Fechas y IDs

- Fechas ISO 8601 UTC: `2026-12-14T20:07:02Z`.
- IDs UUIDv4 opacos.
- No se exponen IDs secuenciales.

### 1.6 Límites

| Límite | Valor |
|---|---:|
| Body JSON | 1 MB |
| Multipart | 20 MB |
| Archivo | 20 MB, 200 páginas |
| `limit` | 100 |
| Pregunta | 1–2 000 caracteres |
| Respuesta | 500 palabras |
| Citas | 1–5 |

---

## 2. Autenticación

### 2.1 `POST /auth/login`

Autentica usuario y crea una familia de refresh tokens.

**Request:**

```json
{
  "username": "ana.support",
  "password": "correct horse battery staple"
}
```

**Response 200:**

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 900,
  "user": {
    "id": "0f3f1e7a-4c2b-4f6e-9a11-2d8b7c6e5f40",
    "username": "ana.support",
    "role": "support_agent"
  }
}
```

**Headers:**

```text
Set-Cookie: refresh_token=<opaque>; HttpOnly; Secure; SameSite=Strict; Path=/api/v1/auth; Max-Age=604800
X-Request-ID: ...
```

**Errores:**

| HTTP | Código | Caso |
|---:|---|---|
| 400 | `VALIDATION_ERROR` | Campos faltantes |
| 401 | `INVALID_CREDENTIALS` | Usuario/contraseña incorrectos |
| 403 | `USER_DISABLED` | Usuario desactivado |
| 429 | `RATE_LIMITED` | 5/min por IP o 20/min por usuario |

No se revela si el usuario existe.

### 2.2 `POST /auth/refresh`

Rota el refresh token y emite un nuevo access token.

**Request:** sin body; usa la cookie.

**Response 200:** igual a login, con nuevo `Set-Cookie`.

**Errores:**

| HTTP | Código | Caso |
|---:|---|---|
| 401 | `AUTH_REQUIRED` | Cookie ausente, expirada o inválida |
| 401 | `REFRESH_REUSED` | Token ya rotado; se revoca la familia |

### 2.3 `POST /auth/logout`

Revoca el refresh actual y limpia la cookie.

**Response 204:** sin body.

### 2.4 `GET /me`

**Response 200:**

```json
{
  "id": "0f3f1e7a-4c2b-4f6e-9a11-2d8b7c6e5f40",
  "username": "ana.support",
  "role": "support_agent",
  "permissions": [
    "chat:ask",
    "conversation:own"
  ]
}
```

---

## 3. Documentos

### 3.1 `POST /documents`

Solo `knowledge_admin` y `admin`. Crea documento y job de ingesta.

**Content-Type:** `multipart/form-data`

| Campo | Tipo | Obligatorio | Notas |
|---|---|---|---|
| `file` | binary | Sí | PDF/DOCX/TXT/MD; ≤ 20 MB |
| `title` | string | Sí | 1–300 |
| `department` | string | Sí | 1–100 |
| `sensitivity` | enum | Sí | `public`/`internal`/`confidential`/`restricted` |
| `allowed_roles` | JSON string | Sí | Ej. `["support_agent","cs_manager"]`; no vacío |

**Response 202:**

```json
{
  "id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
  "status": "pending",
  "created_at": "2026-12-14T20:10:00Z"
}
```

**Headers:**

```text
Location: /api/v1/documents/7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f
```

**Errores:**

| HTTP | Código | Caso |
|---:|---|---|
| 400 | `VALIDATION_ERROR` | Metadata inválida |
| 403 | `FORBIDDEN` | Rol sin permiso |
| 409 | `DUPLICATE_DOCUMENT` | SHA-256 existente; incluye `details.existing_id` |
| 413 | `FILE_TOO_LARGE` | > 20 MB |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Extensión o tipo de archivo no soportado |
| 422 | `INVALID_DOCUMENT` | Firma real inválida o contenido corrupto |

La extracción es asíncrona. Un PDF válido sin texto extraíble se acepta con `202`; el worker marca el documento como `failed` con `error_code = "NO_EXTRACTABLE_TEXT"` y no crea chunks. No se devuelve `NO_TEXT_EXTRACTED` en la subida.

### 3.2 `GET /documents`

Solo `knowledge_admin` y `admin`.

**Query:**

```text
?status=indexed&department=soporte&sensitivity=internal&limit=20&offset=0
```

**Response 200:**

```json
{
  "items": [
    {
      "id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
      "title": "Política de devoluciones 2026",
      "original_filename": "devoluciones.pdf",
      "mime_type": "application/pdf",
      "size_bytes": 482113,
      "department": "soporte",
      "sensitivity": "internal",
      "allowed_roles": ["support_agent", "cs_manager"],
      "status": "indexed",
      "page_count": 12,
      "chunk_count": 34,
      "created_at": "2026-12-14T20:10:00Z",
      "updated_at": "2026-12-14T20:12:31Z",
      "indexed_at": "2026-12-14T20:12:31Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### 3.3 `GET /documents/{id}`

Mismo objeto que el listado. Si el documento no existe o el usuario no es `knowledge_admin`/`admin`, `404 NOT_FOUND`.

### 3.4 `PATCH /documents/{id}`

Solo `knowledge_admin` y `admin`. Actualización parcial de metadata/ACL.

**Request:**

```json
{
  "title": "Política de devoluciones 2026 (v2)",
  "department": "soporte",
  "sensitivity": "confidential",
  "allowed_roles": ["cs_manager"]
}
```

**Response 200:** documento actualizado.

**Errores:**

| HTTP | Código | Caso |
|---:|---|---|
| 400 | `VALIDATION_ERROR` | `allowed_roles` vacío |
| 404 | `NOT_FOUND` | Documento inexistente |
| 409 | `INGESTION_IN_PROGRESS` | Cambio durante ingesta crítica (si aplica) |

Un cambio de ACL no reindexa. Se audita `old`/`new` sin contenido.

### 3.5 `POST /documents/{id}/reindex`

Solo `knowledge_admin` y `admin`.

**Response 202:**

```json
{
  "job_id": "a1b2c3d4-e5f6-4a7b-8c9d-0e1f2a3b4c5d",
  "document_id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
  "status": "pending"
}
```

**Errores:**

| HTTP | Código | Caso |
|---:|---|---|
| 404 | `NOT_FOUND` | Documento inexistente |
| 409 | `INGESTION_IN_PROGRESS` | Ya hay job activo |

### 3.6 `DELETE /documents/{id}`

Solo `knowledge_admin` y `admin`. Archiva el documento; no borra el histórico de auditoría.

**Response 204:** sin body.

El documento archivado deja de aparecer en retrieval inmediatamente.

### 3.7 `GET /documents/{id}/chunks/{chunk_id}`

Devuelve el fragmento para una cita, si el usuario tiene acceso al documento.

**Response 200:**

```json
{
  "chunk_id": "c1a2b3c4-d5e6-4f7a-8b9c-0d1e2f3a4b5c",
  "document_id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
  "title": "Política de devoluciones 2026",
  "page_start": 4,
  "page_end": 4,
  "section": "Plazos",
  "snippet": "El cliente dispone de 30 días naturales..."
}
```

**Errores:** `404 NOT_FOUND` si el chunk no existe o el usuario no tiene acceso.

---

## 4. Chat

### 4.1 `POST /chat`

Roles permitidos: `support_agent`, `cs_manager`, `knowledge_admin`, `admin`. `auditor` recibe `403 FORBIDDEN`.

**Request:**

```json
{
  "question": "¿Cuál es el plazo de devolución de un pedido?",
  "conversation_id": null
}
```

**Response 200 — respuesta con evidencia:**

```json
{
  "conversation_id": "b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e",
  "message_id": "e5f6a7b8-c9d0-4e1f-8a2b-3c4d5e6f7a8b",
  "status": "answered",
  "answer": "El plazo es de 30 días naturales desde la recepción del pedido.",
  "citations": [
    {
      "document_id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
      "chunk_id": "c1a2b3c4-d5e6-4f7a-8b9c-0d1e2f3a4b5c",
      "title": "Política de devoluciones 2026",
      "page": 4,
      "section": "Plazos",
      "snippet": "El cliente dispone de 30 días naturales..."
    }
  ],
  "request_id": "6f1c2a2e-7d9b-4f0e-9c2a-2b6f3d8e1a44"
}
```

**Response 200 — sin evidencia suficiente:**

```json
{
  "conversation_id": "b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e",
  "message_id": "e5f6a7b8-c9d0-4e1f-8a2b-3c4d5e6f7a8b",
  "status": "insufficient_evidence",
  "answer": "",
  "citations": [],
  "request_id": "6f1c2a2e-7d9b-4f0e-9c2a-2b6f3d8e1a44"
}
```

**Errores:**

| HTTP | Código | Caso |
|---:|---|---|
| 400 | `VALIDATION_ERROR` | Pregunta vacía o demasiado larga |
| 403 | `FORBIDDEN` | `auditor` o rol sin permiso |
| 404 | `NOT_FOUND` | `conversation_id` ajeno o inexistente |
| 429 | `RATE_LIMITED` | Límite de consultas |
| 502 | `CITATION_INVALID` | Citas no verificables tras reintento |
| 503 | `LLM_UNAVAILABLE` | Ollama caído/timeout |

**Reglas de respuesta:**

- `citations` solo contiene chunks recuperados y autorizados en el turno.
- Si `status = insufficient_evidence`, `answer` es vacío y no se inventa.
- Los scores internos no se exponen.
- `request_id` coincide con `X-Request-ID`.

---

## 5. Conversaciones

### 5.1 `GET /conversations`

Solo conversaciones propias.

**Response 200:**

```json
{
  "items": [
    {
      "id": "b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e",
      "title": "¿Cuál es el plazo de devolución?",
      "created_at": "2026-12-14T20:20:00Z",
      "updated_at": "2026-12-14T20:20:08Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### 5.2 `GET /conversations/{id}`

Devuelve mensajes y citas. Si la conversación es de otro usuario o no existe: `404 NOT_FOUND`.

**Response 200:**

```json
{
  "id": "b2c3d4e5-f6a7-4b8c-9d0e-1f2a3b4c5d6e",
  "title": "¿Cuál es el plazo de devolución?",
  "messages": [
    {
      "id": "d4e5f6a7-b8c9-4d0e-8f1a-2b3c4d5e6f7a",
      "role": "user",
      "content": "¿Cuál es el plazo de devolución?",
      "status": "answered",
      "created_at": "2026-12-14T20:20:00Z"
    },
    {
      "id": "e5f6a7b8-c9d0-4e1f-8a2b-3c4d5e6f7a8b",
      "role": "assistant",
      "content": "El plazo es de 30 días naturales...",
      "status": "answered",
      "created_at": "2026-12-14T20:20:08Z",
      "citations": [
        {
          "document_id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
          "chunk_id": "c1a2b3c4-d5e6-4f7a-8b9c-0d1e2f3a4b5c",
          "title": "Política de devoluciones 2026",
          "page": 4,
          "section": "Plazos",
          "snippet": "El cliente dispone de 30 días naturales..."
        }
      ]
    }
  ]
}
```

Si una cita ya no es accesible, se devuelve sin `title`/`snippet` y con `redacted: true`.

### 5.3 `DELETE /conversations/{id}`

Borra la conversación propia, sus mensajes y citas en una transacción.

**Response 204:** sin body.

---

## 6. Administración y auditoría

### 6.1 `GET /admin/metrics`

Roles: `cs_manager`, `admin`.

**Response 200:**

```json
{
  "documents": {
    "total": 42,
    "indexed": 39,
    "failed": 2,
    "pending": 1
  },
  "conversations": {
    "total": 128
  },
  "chat": {
    "answered": 310,
    "insufficient_evidence": 44,
    "errors": 3
  },
  "latency": {
    "retrieval_p50_ms": 120,
    "retrieval_p95_ms": 310,
    "answer_p50_ms": 8400,
    "answer_p95_ms": 21800
  }
}
```

No incluye contenido documental ni preguntas.

### 6.2 `GET /admin/users`

Solo `admin`.

**Response 200:**

```json
{
  "items": [
    {
      "id": "0f3f1e7a-4c2b-4f6e-9a11-2d8b7c6e5f40",
      "username": "ana.support",
      "role": "support_agent",
      "is_active": true,
      "created_at": "2026-12-01T09:00:00Z",
      "last_login_at": "2026-12-14T18:02:11Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### 6.3 `POST /admin/users`

Solo `admin`.

**Request:**

```json
{
  "username": "nuevo.agente",
  "password": "una-contraseña-larga-y-única",
  "role": "support_agent"
}
```

**Response 201:** usuario creado, sin `password_hash`.

### 6.4 `PATCH /admin/users/{id}`

Solo `admin`. Permite cambiar `role`, `is_active` y `password`.

**Request:**

```json
{
  "role": "cs_manager",
  "is_active": true
}
```

**Response 200:** usuario actualizado.

Reglas:

- No se puede degradar/desactivar al último `admin` activo.
- Cambiar rol o desactivar incrementa `token_version`.
- El cambio se audita.

### 6.5 `GET /audit`

Roles: `auditor`, `admin`.

**Query:**

```text
?actor_id=&action=document.uploaded&outcome=success&from=2026-12-01T00:00:00Z&to=2026-12-31T23:59:59Z&limit=50&offset=0
```

**Response 200:**

```json
{
  "items": [
    {
      "id": "f1e2d3c4-b5a6-4f7e-8d9c-0b1a2f3e4d5c",
      "created_at": "2026-12-14T20:10:00Z",
      "actor_id": "0f3f1e7a-4c2b-4f6e-9a11-2d8b7c6e5f40",
      "actor_role": "knowledge_admin",
      "action": "document.uploaded",
      "resource_type": "document",
      "resource_id": "7d2c1f5e-8a3b-4c6d-9e0f-1a2b3c4d5e6f",
      "outcome": "success",
      "request_id": "6f1c2a2e-7d9b-4f0e-9c2a-2b6f3d8e1a44",
      "metadata": {
        "size_bytes": 482113,
        "mime_type": "application/pdf"
      }
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

No se devuelven `ip_hash` ni contenido.

---

## 7. Salud

### 7.1 `GET /healthz`

Proceso vivo; no comprueba dependencias.

**Response 200:**

```json
{"status": "ok"}
```

### 7.2 `GET /readyz`

Comprueba BD, almacenamiento y LLM.

**Response 200:**

```json
{
  "status": "ready",
  "checks": {
    "database": "ok",
    "storage": "ok",
    "llm": "ok"
  }
}
```

**Response 503:**

```json
{
  "status": "not_ready",
  "checks": {
    "database": "ok",
    "storage": "ok",
    "llm": "down"
  }
}
```

Sin autenticación, sin versión de dependencias, sin rutas internas.

---

## 8. Matriz de permisos por endpoint

| Endpoint | support_agent | cs_manager | knowledge_admin | auditor | admin |
|---|---:|---:|---:|---:|---:|
| `POST /auth/login` | Público | Público | Público | Público | Público |
| `POST /auth/refresh` | Propio | Propio | Propio | Propio | Propio |
| `GET /me` | Sí | Sí | Sí | Sí | Sí |
| `POST /documents` | No | No | Sí | No | Sí |
| `GET /documents` | No | No | Sí | No | Sí |
| `PATCH /documents/{id}` | No | No | Sí | No | Sí |
| `POST /documents/{id}/reindex` | No | No | Sí | No | Sí |
| `DELETE /documents/{id}` | No | No | Sí | No | Sí |
| `GET /documents/{id}/chunks/{chunk_id}` | Solo autorizado | Solo autorizado | Solo autorizado | No | Sí |
| `POST /chat` | Sí | Sí | Sí | No | Sí |
| `GET /conversations` | Propias | Propias | Propias | Propias | Propias |
| `GET /conversations/{id}` | Propia | Propia | Propia | Propia | Propia |
| `DELETE /conversations/{id}` | Propia | Propia | Propia | Propia | Propia |
| `GET /admin/metrics` | No | Sí | No | No | Sí |
| `GET /admin/users` | No | No | No | No | Sí |
| `POST /admin/users` | No | No | No | No | Sí |
| `PATCH /admin/users/{id}` | No | No | No | No | Sí |
| `GET /audit` | No | No | No | Sí | Sí |
| `GET /healthz` | Público | Público | Público | Público | Público |
| `GET /readyz` | Público | Público | Público | Público | Público |

Notas:

- `knowledge_admin` puede gestionar documentos; para leer contenido debe estar en `allowed_roles` o ser `admin`.
- `auditor` no puede consultar contenido documental.
- Recursos fuera del ámbito devuelven `404`, no `403`, para no confirmar existencia.

---

## 9. Tests de contrato previstos

En Fase 5 se implementan:

1. Validación de OpenAPI generado.
2. Tests de cada endpoint con roles permitidos/denegados.
3. Tests de envelope de error y `X-Request-ID`.
4. Tests de paginación y límites.
5. Tests de subida multipart y validación de firma.
6. Tests de cookie de refresh (flags, rotación, reutilización).
7. Tests de chat con evidencia, sin evidencia y cita inválida.
8. Tests de aislamiento de conversaciones.
9. Tests de auditoría y redacción.
10. Tests de `/healthz` y `/readyz`.

---

## 10. Decisiones abiertas

| Decisión | Estado | Cuándo |
|---|---|---|
| `allowed_roles` como JSON string en multipart | Propuesto | Fase 5; alternativa: campos repetidos |
| `Idempotency-Key` en chat | No en MVP | Si hay doble submit real |
| Formato exacto de `details` | Propuesto | Fase 5 |
| `redacted` en citas históricas | Propuesto | Fase 4/5 |
| Rate limit por usuario/IP | En memoria en MVP | Si hay varias réplicas |
| OpenAPI generado vs design-first | Generado desde FastAPI | Fase 5 |
| Subida: `415` para tipo no soportado, `422` para contenido inválido | Resuelto | Fase 5 |
| PDF sin texto: `202` y luego `failed NO_EXTRACTABLE_TEXT` | Resuelto | Fase 5 |

---

## 11. Criterios de aceptación del contrato

- [x] Todos los endpoints de Fase 2 están cubiertos.
- [x] Cada endpoint tiene rol, request, response y errores.
- [x] El envelope de error es uniforme.
- [x] La paginación y los límites son explícitos.
- [x] La autenticación y el refresh están definidos.
- [x] Los códigos de error no filtran información interna.
- [x] Los ejemplos son consistentes con el modelo de datos.
- [x] El contrato puede implementarse en FastAPI sin decisiones ambiguas.
