# ADR-004 — Embeddings locales en proceso con modelo pequeño

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 3, arquitectura; Fase 5, benchmark de embeddings

---

## Contexto

El sistema necesita embeddings para:

- Indexar chunks durante la ingesta.
- Embeber la consulta del usuario en cada chat.

Restricciones:

- 16 GB de RAM, sin GPU.
- Coste 0 obligatorio en desarrollo.
- Documentos internos que no deben enviarse a terceros por defecto.
- Modelos multilingües, con español como idioma principal.
- ~10 000 chunks en el MVP.
- La dimensión del vector debe fijarse antes de la primera migración.

La pregunta es: **¿qué modelo usamos, dónde se ejecuta y cómo se versiona?**

---

## Decisión

### Modelo provisional

Usar `intfloat/multilingual-e5-small`:

- 384 dimensiones.
- Multilingüe; adecuado para español.
- Ejecutable en CPU.
- Prefijos obligatorios: `query: ` y `passage: `.
- Vectores normalizados; similitud coseno.

**Estado:** provisional. Se compara en Fase 5 con al menos:

- `intfloat/multilingual-e5-small` (384).
- `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (384).
- Opcionalmente `BAAI/bge-m3` (1024) si el tiempo/CPU lo permiten.

La decisión final se toma con `Recall@5`, `MRR`, latencia y memoria medidos, no por popularidad.

### Runtime

- `sentence-transformers` en proceso, tanto en API como en worker.
- El modelo se carga una vez al arrancar.
- `EMBEDDING_DEVICE=cpu`.
- `EMBEDDING_BATCH_SIZE=32` para ingesta; lotes pequeños para consulta.
- La inferencia CPU-bound se ejecuta fuera del event loop (`asyncio.to_thread` o thread pool).
- Semáforo para limitar concurrencia y evitar saturar la CPU.

### Versionado

Cada chunk guarda:

- `embedding_model`.
- `embedding_version`.

Si cambia el modelo o la dimensión:

1. Se crea una migración con nueva columna/tabla.
2. Se reindexa todo el corpus.
3. Se compara calidad y latencia.
4. Se elimina la versión anterior solo después de validar.

Nunca se mezclan vectores de modelos distintos en la misma columna.

### Contrato

```text
EmbeddingProvider.embed_passages(texts: list[str]) -> list[list[float]]
EmbeddingProvider.embed_query(text: str) -> list[float]
```

El dominio no importa `sentence-transformers`; solo la interfaz.

---

## Alternativas consideradas

### 1. Servicio de embeddings separado

**Ventajas:** un solo modelo en memoria, escalado independiente, menor acoplamiento.

**Por qué no en el MVP:**

- Añade un contenedor, un contrato HTTP y otro punto de fallo.
- Duplicar el modelo en API y worker es aceptable con un modelo pequeño.
- La latencia de red no aporta ventaja en un solo host.

**Cuándo sí:** varias réplicas de API, memoria ajustada, necesidad de escalar embeddings por separado o usar GPU.

### 2. `BAAI/bge-m3` como modelo principal

**Ventajas:** muy buen rendimiento multilingüe, 1024 dimensiones, soporte denso y sparse.

**Por qué no por defecto:**

- Más pesado en CPU y memoria.
- 1024 dimensiones aumentan el índice y el coste de cálculo.
- El MVP prioriza latencia y viabilidad en 16 GB sin GPU.
- Se evalúa como alternativa, no se descarta por prejuicio.

### 3. API de embeddings externa (OpenAI, Cohere, etc.)

**Ventajas:** calidad alta, sin carga de CPU, mantenimiento mínimo.

**Por qué no por defecto:**

- Coste recurrente y envío de documentos internos a un tercero.
- No cumple “0 USD obligatorios” ni privacidad por defecto.
- Se puede ofrecer como opción explícita en Fase 9 para una demo.

### 4. `fastembed`/ONNX en lugar de `sentence-transformers`

**Ventajas:** menor dependencia, inferencia CPU más ligera, imagen más pequeña.

**Por qué no por defecto:**

- Menos conocido y con menos ejemplos para el portfolio.
- La disponibilidad del modelo concreto debe verificarse.
- Se puede evaluar si `torch` pesa demasiado o la latencia no cumple.

### 5. Fine-tuning del modelo

**Ventajas:** adaptación al dominio.

**Por qué no:**

- No hay datos etiquetados suficientes.
- RAG debe resolver el conocimiento cambiante; el fine-tuning no sustituye al retrieval.
- Añade coste y riesgo sin evidencia.

---

## Consecuencias

### Positivas

- Coste 0 y privacidad por defecto.
- Un modelo pequeño cabe en CPU y memoria.
- El contrato permite cambiar de implementación.
- El versionado evita mezclar vectores incompatibles.
- Se puede explicar el trade-off dimensión/calidad/latencia.

### Negativas

- La calidad puede ser inferior a modelos grandes.
- Duplicar el modelo en API y worker consume memoria.
- La primera carga del modelo tarda y debe ocurrir antes de aceptar tráfico.
- `sentence-transformers`/`torch` aumenta el tamaño de la imagen.
- El benchmark es obligatorio; no se puede asumir que e5-small es suficiente.

### Neutras

- La dimensión 384 es provisional; la migración está diseñada.

---

## Plan de benchmark (Fase 5)

1. Corpus sintético en español con 100 documentos y preguntas gold.
2. Indexar con cada modelo candidato.
3. Medir `Recall@5`, `MRR`, latencia de query p50/p95 y tiempo de ingesta.
4. Medir memoria del proceso.
5. Elegir el mejor equilibrio calidad/latencia para el hardware.
6. Registrar commit, modelo, dimensión, configuración y fecha.
7. Reindexar si cambia la elección.

No se elige el modelo por una demo de 5 preguntas.

---

## Condiciones para revisar

1. `Recall@5` < 0,80 con el mejor chunking y modelo pequeño.
2. Latencia de query > 100 ms p95 solo por el embedding.
3. Memoria del proceso > 50 % de la RAM disponible.
4. Necesidad de varias réplicas o GPU.
5. Cambio a un modelo de otra dimensión.
6. Requisito de embeddings multimodales.

---

## Referencias

- E5: <https://huggingface.co/intfloat/multilingual-e5-small>
- Sentence Transformers: <https://www.sbert.net/>
- BGE-M3: <https://huggingface.co/BAAI/bge-m3>
- fastembed: <https://github.com/qdrant/fastembed>
