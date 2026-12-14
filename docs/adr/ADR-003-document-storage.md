# ADR-003 — Almacenamiento local de originales tras una interfaz

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 3, arquitectura; Fase 2, DOC-01/DOC-10

---

## Contexto

El sistema debe guardar el archivo original para poder reindexar sin pedir una nueva subida. El MVP corre en un solo host, con Docker Compose y ≤100 documentos. No hay requisitos de multi-instancia ni de alta disponibilidad.

La pregunta es: **¿guardamos los originales en un volumen local, en PostgreSQL o en un almacenamiento de objetos (S3/MinIO)?**

---

## Decisión

Guardar los originales en un **volumen local**, detrás de una interfaz `DocumentStorage`.

### Interfaz

```text
save(key: str, stream: BinaryIO) -> None
open(key: str) -> BinaryIO
delete(key: str) -> None
exists(key: str) -> bool
```

### Implementación local

- Raíz configurable: `DOCUMENTS_DIR` (por defecto `/data/documents`).
- Clave opaca: `documents/{document_id}/{uuid}.{ext}`.
- Nunca se usa el nombre original del usuario como ruta.
- Se valida que la ruta resuelta permanezca dentro de la raíz; se rechazan symlinks y `..`.
- Permisos de archivo restrictivos.
- No se sirve el volumen como estático; solo la API lo lee tras autorizar.
- Se guarda `storage_key` en `documents`.

### Borrado

- Archivar un documento no borra el archivo.
- El borrado físico documentado elimina el archivo y los chunks.
- Un job de limpieza elimina huérfanos si la transacción de BD falló después de guardar el archivo.

### Futuro S3/MinIO

Se implementa `S3DocumentStorage` con el mismo contrato. El dominio no cambia. La configuración `STORAGE_BACKEND=local|s3` selecciona la implementación.

---

## Alternativas consideradas

### 1. MinIO/S3 desde el MVP

**Ventajas:** almacenamiento de objetos, URLs prefirmadas, escalado, separación de cómputo.

**Por qué no:**

- Añade un servicio y credenciales que operar.
- No hay varias réplicas en el MVP.
- Un volumen local es suficiente y más fácil de respaldar en un solo host.
- El objetivo es demostrar la interfaz y la seguridad de rutas, no operar object storage.

**Cuándo sí:** varias réplicas de API/worker, >100 GB, necesidad de lifecycle policies o almacenamiento compartido.

### 2. Guardar el archivo en PostgreSQL (`bytea`/large objects)

**Ventajas:** una sola copia, transacciones, backup único.

**Por qué no:**

- Hincha la base de datos y los backups.
- Peor para streaming y para archivos de 20 MB.
- No es el lugar natural para binarios grandes.
- Complica el vacuum y el rendimiento.

### 3. Guardar solo el texto extraído

**Ventajas:** menos almacenamiento.

**Por qué no:**

- No se puede reindexar con un nuevo chunking/modelo sin pedir el original.
- Se pierde la posibilidad de auditar el archivo fuente.
- No cumple el requisito de reindexación.

### 4. Servir el volumen directamente con Nginx

**Ventajas:** simple y rápido.

**Por qué no:**

- Saltaría la autorización de la API.
- Riesgo de path traversal y listado de directorios.
- Las citas deben pasar por control de acceso.

---

## Consecuencias

### Positivas

- Simple, barato y suficiente para el MVP.
- Fácil de probar y respaldar.
- La interfaz evita acoplar el dominio al filesystem.
- Se puede migrar a S3 sin reescribir la ingesta.

### Negativas

- No hay alta disponibilidad; si se pierde el volumen, se pierden los originales.
- No escala horizontalmente sin almacenamiento compartido.
- Hay que gestionar permisos, backups y limpieza de huérfanos.
- El backup debe incluir BD y volumen de forma coordinada.

### Neutras

- El nombre original se guarda solo como metadata; la clave es opaca.

---

## Reglas de seguridad

1. Validar el tipo real por firma, no solo la extensión.
2. Limitar tamaño (20 MB) y páginas (200).
3. Rechazar archivos cifrados, corruptos o sin texto extraíble.
4. No ejecutar macros ni contenido activo.
5. Parsear en el worker, no en el request HTTP.
6. Aplicar límites de memoria/CPU al worker en Docker.
7. No registrar rutas internas en logs de usuario.

---

## Condiciones para revisar

1. Más de una réplica de API o worker.
2. Necesidad de almacenamiento compartido o multi-node.
3. >100 GB de documentos.
4. Requisitos de lifecycle, versionado o cifrado gestionado.
5. Recuperación ante desastre con RPO/RTO definidos.

---

## Referencias

- Docker volumes: <https://docs.docker.com/engine/storage/volumes/>
- AWS S3: <https://docs.aws.amazon.com/s3/>
- MinIO: <https://min.io/docs/minio/linux/index.html>
