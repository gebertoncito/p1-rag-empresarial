# ADR-006 — Monolito modular con worker separado

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 3, arquitectura

---

## Contexto

El proyecto tiene varios dominios: autenticación, usuarios, documentos, ingesta, retrieval, generación, conversaciones, administración y auditoría. También tiene dos tipos de carga:

- Requests HTTP interactivos.
- Ingesta CPU-bound de larga duración.

El equipo es una persona y el plazo es de 5 semanas para el MVP. El despliegue es Docker Compose en un solo host.

La pregunta es: **¿microservicios, monolito clásico o monolito modular con worker separado?**

---

## Decisión

Usar un **monolito modular** para la API, con un **worker separado** para la ingesta.

```text
api (FastAPI) ─┐
               ├─ modules (dominio) ─ repositories/models ─ PostgreSQL
worker ────────┘
```

### Módulos

- `auth`
- `users`
- `documents`
- `ingestion`
- `retrieval`
- `generation`
- `conversations`
- `audit`
- `admin`

### Reglas

- Cada módulo expone servicios y esquemas públicos; no se importan modelos internos de otro módulo.
- `api` no contiene lógica de negocio; orquesta servicios.
- `worker` reutiliza `ingestion` y `documents`; no duplica lógica.
- `repositories` solo acceso a datos.
- `storage`, `llm` y `embeddings` son interfaces; las implementaciones se inyectan.
- Las transacciones se manejan en la capa de servicio.
- La API y el worker comparten imagen y código; solo cambia el comando.

### Por qué el worker es separado

- La ingesta consume CPU y puede tardar minutos.
- Un fallo del worker no tumba la API.
- Se puede escalar la ingesta sin escalar HTTP.
- El worker puede tener límites de memoria/CPU distintos.

No es un microservicio: no tiene API propia ni base de datos propia.

---

## Alternativas consideradas

### 1. Microservicios

**Ventajas:** escalado independiente, aislamiento, equipos autónomos.

**Por qué no:**

- Añade red, contratos, descubrimiento, tracing y operación.
- Duplica datos o exige consistencia distribuida.
- Para 100 documentos y un equipo de una persona, es complejidad sin evidencia.
- No demuestra mejor criterio; demuestra querer usar la tecnología de moda.

**Cuándo sí:** equipos múltiples, escalado independiente medido, dominios con ciclos de despliegue distintos.

### 2. Monolito con `BackgroundTasks`

**Ventajas:** un solo proceso, simple.

**Por qué no:**

- La ingesta bloquea/Compite con el event loop.
- No es durable.
- No se puede escalar ni limitar por separado.
- Dificulta la recuperación de jobs.

### 3. Serverless

**Ventajas:** escala a cero, pago por uso.

**Por qué no:**

- Ollama local y embeddings no encajan en un entorno serverless tradicional.
- Cold starts y límites de tiempo.
- Mayor complejidad de despliegue para el MVP.
- Coste impredecible.

### 4. Monolito clásico en capas

**Ventajas:** conocido, simple.

**Por qué no:**

- Sin límites de módulo, el código se convierte en un “big ball of mud”.
- El objetivo es demostrar diseño de boundaries, no solo capas.
- El monolito modular mantiene la simplicidad sin renunciar a la disciplina.

---

## Consecuencias

### Positivas

- Un solo despliegue y una sola base de datos.
- Transacciones locales y debugging simple.
- Límites de módulo claros.
- El worker se escala/limita por separado.
- Se puede extraer un módulo a servicio si hay evidencia.

### Negativas

- Hay que disciplinar los imports; el lenguaje no impone los límites.
- Un cambio compartido puede afectar a varios módulos.
- La imagen contiene dependencias de ingesta y API.
- No hay aislamiento de fallos a nivel de proceso entre módulos de la API.

### Neutras

- Si se extrae `ingestion` a servicio, el contrato `JobQueue` y los servicios se mantienen.

---

## Condiciones para revisar

1. Un módulo necesita escalar o desplegarse por separado.
2. El equipo crece y los límites de propiedad se vuelven reales.
3. La ingesta compite por CPU con la API de forma sostenida.
4. Se necesita aislamiento de fallos entre dominios.
5. Aparece un requisito de multi-tenant o compliance que exija separación.

---

## Referencias

- Modular monolith: <https://martinfowler.com/bliki/MonolithFirst.html>
- FastAPI: <https://fastapi.tiangolo.com/>
- SQLAlchemy 2.0: <https://docs.sqlalchemy.org/en/20/>
