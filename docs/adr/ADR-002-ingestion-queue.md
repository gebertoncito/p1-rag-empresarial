# ADR-002 — Cola de ingesta durable en PostgreSQL

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 3, arquitectura; Fase 2, DOC-06/DOC-07

---

## Contexto

La subida de un documento no puede bloquear el request HTTP mientras se extrae texto, se chunkiza y se generan embeddings. El MVP necesita:

- Ingesta asíncrona con estados observables.
- Reintentos con backoff.
- Un solo worker procesando un documento a la vez.
- Recuperación si un worker muere.
- Coste 0 y pocos servicios.
- Volumen bajo: ≤100 documentos y ~10 000 chunks.

La pregunta es: **¿usamos una cola dedicada (Redis + ARQ/Celery) o una tabla de jobs en PostgreSQL?**

---

## Decisión

Usar la tabla `ingestion_jobs` en PostgreSQL como cola durable.

### Reclamo de job

```sql
WITH next_job AS (
  SELECT id
  FROM ingestion_jobs
  WHERE status IN ('pending', 'retry')
    AND run_after <= now()
  ORDER BY run_after, created_at
  FOR UPDATE SKIP LOCKED
  LIMIT 1
)
UPDATE ingestion_jobs j
SET
  status = 'processing',
  locked_at = now(),
  locked_by = $1,
  attempts = attempts + 1,
  updated_at = now()
FROM next_job
WHERE j.id = next_job.id
RETURNING j.*;
```

### Reglas

- Un índice parcial garantiza un solo job activo por documento:
  ```sql
  CREATE UNIQUE INDEX ingestion_jobs_one_active_per_document
    ON ingestion_jobs (document_id)
    WHERE status IN ('pending', 'processing', 'retry');
  ```
- `attempts` y `max_attempts` controlan reintentos (3 por defecto).
- Backoff exponencial: `run_after = now() + (2 ^ attempts * 30 seconds)`.
- Un lease de 10 minutos permite recuperar jobs de workers muertos.
- El worker actualiza el job y el documento en una transacción al terminar.
- El payload del job es solo `document_id` y `job_type`; los bytes viven en el volumen, no en la BD.

### Worker

- Proceso separado del API.
- Concurrencia inicial: 1 (CPU compartida con embeddings).
- Polling cada 1–2 segundos; no hay notificaciones push.
- Apagado ordenado: termina el job actual y no reclama otro.

---

## Alternativas consideradas

### 1. Redis + ARQ

**Ventajas:** cola especializada, reintentos, workers ligeros, latencia baja.

**Por qué no:**

- Añade un servicio, una dependencia y un punto de fallo.
- Hay que respaldar/operar Redis además de PostgreSQL.
- Para 100 documentos, la cola en PostgreSQL es suficiente.
- La transacción documento + job es más simple en un solo motor.

**Cuándo sí:** >50 000 documentos/día, varios workers, necesidad de prioridades o rate limiting distribuido.

### 2. Redis + Celery

**Ventajas:** ecosistema maduro, tareas periódicas, monitoreo.

**Por qué no:**

- Más configuración y superficie operativa que ARQ.
- El MVP no necesita beat, chains ni colas múltiples.
- La complejidad no aporta valor demostrable al problema.

### 3. `BackgroundTasks` de FastAPI

**Ventajas:** cero infraestructura nueva.

**Por qué no:**

- No es durable: si el proceso muere, la tarea se pierde.
- No hay reintentos ni estado observable.
- Compite con el event loop y la CPU del API.
- No permite escalar ingesta por separado.

### 4. Trigger/`LISTEN/NOTIFY`

**Ventajas:** el worker se despierta al instante.

**Por qué no:**

- `NOTIFY` no es durable; si el worker está caído, se pierde.
- Se puede añadir como optimización sobre el polling, pero no reemplaza la tabla.
- No es necesario para el volumen del MVP.

---

## Consecuencias

### Positivas

- Una sola base de datos; backup y transacciones coherentes.
- Estado de ingesta visible y auditable.
- Reintentos y recuperación sin servicios extra.
- Fácil de probar con PostgreSQL real.
- El candidato puede explicar `SKIP LOCKED`, leases e idempotencia.

### Negativas

- Polling añade latencia de hasta 2 s.
- La tabla y los locks compiten con el tráfico de lectura si hay muchos workers.
- No es una cola de propósito general; no soporta prioridades complejas.
- Hay que limpiar jobs antiguos.

### Neutras

- Si se migra a Redis, el contrato `JobQueue` se mantiene y solo cambia la implementación.

---

## Condiciones para revisar

1. >50 000 documentos/día o >10 workers concurrentes.
2. Latencia de inicio de ingesta inaceptable (>30 s) por contención.
3. Necesidad de prioridades, delays largos o rate limiting distribuido.
4. Varias réplicas de API que necesiten coordinación de jobs fuera de PostgreSQL.

---

## Referencias

- PostgreSQL `FOR UPDATE SKIP LOCKED`: <https://www.postgresql.org/docs/18/sql-select.html#SQL-FOR-UPDATE-SHARE>
- ARQ: <https://arq-docs.helpmanual.io/>
- Celery: <https://docs.celeryq.dev/>
