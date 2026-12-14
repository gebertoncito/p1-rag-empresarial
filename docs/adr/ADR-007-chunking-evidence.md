# ADR-007 — Chunking estructural y umbral de evidencia

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 3, arquitectura; Fase 5, benchmark; Fase 6, evaluación

---

## Contexto

El retrieval solo funciona si los chunks contienen unidades de significado útiles y si el sistema distingue “recuperé algo” de “tengo evidencia suficiente”.

Dos errores frecuentes:

1. Usar `chunk_size=512` porque es el default de un tutorial, sin evaluar el dominio.
2. Llamar al LLM siempre, aunque el retrieval no haya encontrado evidencia, y confiar en que “se porte bien”.

La pregunta es: **¿cómo dividimos documentos y cuándo decidimos que no hay evidencia suficiente?**

---

## Decisión

### Chunking inicial

- **Estructural:** respetar páginas y encabezados.
- **Objetivo:** 600 tokens.
- **Máximo:** 800 tokens.
- **Solape:** 100 tokens.
- **Tokenizador:** el del modelo de embeddings (`multilingual-e5-small`), no una estimación por caracteres.
- **Cortes:** encabezado → párrafo → frase → corte duro.
- **Metadata:** `chunk_index`, `page_start`, `page_end`, `section`, `token_count`, `content_hash`.
- **Sin mezclar documentos:** cada chunk pertenece a un documento y una versión.
- **Sin OCR:** PDF sin texto se rechaza.

Estos valores son un punto de partida. En Fase 5 se comparan:

| Variable | Valores a probar |
|---|---|
| Tamaño | 400, 600, 800 tokens |
| Solape | 0, 100, 150 tokens |
| Corte | párrafo vs frase |
| Sección | con y sin encabezado en el texto |

La decisión final se basa en `Recall@5`, `MRR`, precisión de citas y latencia.

### Evidence gate

Antes de llamar al LLM:

1. Si no hay candidatos autorizados → `insufficient_evidence`.
2. Si el mejor candidato no supera los umbrales calibrados → `insufficient_evidence`.
3. Solo si hay evidencia suficiente se genera respuesta.

Los umbrales:

```text
EVIDENCE_MIN_VECTOR_SIMILARITY
EVIDENCE_MIN_FTS_RANK
```

- Viven en configuración.
- Se calibran con el set de desarrollo.
- Se registran en los resultados de evaluación.
- No se presentan como valores universales.

**No se usa el score RRF como umbral absoluto.** RRF mide posición relativa, no relevancia. Un chunk puede quedar primero con RRF bajo. El gate usa los scores crudos del mejor candidato (similitud vectorial y `ts_rank_cd`) además de la existencia de candidatos.

### Rechazo

Si no hay evidencia:

- No se llama al LLM para “intentar responder”.
- Se guarda `status=insufficient_evidence`.
- Se devuelve `answer=""`, `citations=[]`.
- Se audita el rechazo sin guardar la pregunta completa.

---

## Alternativas consideradas

### 1. Chunk size 512 fijo

**Ventajas:** simple, común en tutoriales.

**Por qué no:**

- No respeta estructura ni páginas.
- Puede cortar tablas, listas y explicaciones.
- No se adapta a documentos técnicos o legales.
- El default no es una decisión de ingeniería.

### 2. Chunking semántico con LLM

**Ventajas:** límites más coherentes.

**Por qué no en el MVP:**

- Coste y latencia extra en ingesta.
- No determinista; difícil de reproducir.
- Añade otra llamada al LLM por documento.
- Se puede evaluar después si el chunking estructural no basta.

### 3. Sentence-window retrieval

**Ventajas:** recupera frases y expande contexto.

**Por qué no en el MVP:**

- Más complejo de implementar y citar.
- El chunk estructural con página/sección ya da contexto.
- Se puede evaluar en Fase 6.

### 4. Parent-document retrieval

**Ventajas:** recupera chunks pequeños y devuelve secciones grandes.

**Por qué no en el MVP:**

- Añade tablas/relaciones y lógica de expansión.
- Aumenta el contexto y el coste del LLM.
- No es necesario para 100 documentos.

### 5. Responder siempre con el top-k

**Ventajas:** nunca decepciona al usuario con un rechazo.

**Por qué no:**

- Inventa respuestas cuando no hay evidencia.
- Rompe la confianza y la seguridad.
- Es peor que decir “no encontré información suficiente”.
- El requisito exige rechazo correcto ≥ 0,90.

### 6. Umbral solo por RRF

**Ventajas:** simple.

**Por qué no:**

- RRF depende del número de candidatos y de las posiciones.
- No refleja similitud semántica ni calidad léxica.
- Un top-1 con RRF 0,016 puede ser irrelevante.
- Se necesitan scores crudos calibrados.

---

## Consecuencias

### Positivas

- Chunks con contexto de página/sección para citas.
- Mejor recuperación que un corte ciego.
- El rechazo evita alucinaciones.
- Los parámetros son medibles y ajustables.
- El gate se puede evaluar con precisión/recall de rechazo.

### Negativas

- El chunking estructural requiere parsers por formato.
- Los parámetros iniciales pueden no ser óptimos.
- El gate puede rechazar preguntas respondibles si los umbrales son altos.
- Calibrar umbrales requiere un set de evaluación representativo.
- El solape aumenta el número de chunks y el coste de embeddings.

### Neutras

- El chunking se puede cambiar y reindexar sin cambiar la API.

---

## Plan de evaluación

1. Crear 60 preguntas con evidencia gold y 15 unanswerable.
2. Indexar con cada configuración de chunking.
3. Medir `Recall@5`, `MRR`, validez de citas y latencia.
4. Medir cuántas preguntas respondibles se rechazan (falsos negativos).
5. Medir cuántas preguntas no respondibles se contestan (falsos positivos).
6. Elegir la configuración con mejor equilibrio.
7. Congelar el set held-out y no tunear con él.

---

## Condiciones para revisar

1. `Recall@5` < 0,80 con el mejor modelo/embedding.
2. El gate rechaza >20 % de preguntas respondibles.
3. El gate acepta >10 % de preguntas no respondibles.
4. Los chunks cortan tablas o listas críticas.
5. La latencia de ingesta supera el target.
6. Se añade un reranker o chunking semántico con evidencia de mejora.

---

## Referencias

- E5: <https://huggingface.co/intfloat/multilingual-e5-small>
- RRF: <https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf>
- PostgreSQL `ts_rank_cd`: <https://www.postgresql.org/docs/18/textsearch-controls.html>
