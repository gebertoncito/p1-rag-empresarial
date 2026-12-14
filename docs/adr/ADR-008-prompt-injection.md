# ADR-008 — Defensa estructural contra prompt injection

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 4, seguridad; Fase 2, GEN-05/GEN-06; Fase 6, evaluación adversarial

---

## Contexto

El sistema indexa documentos que pueden contener instrucciones maliciosas. Un usuario también puede escribir instrucciones en la pregunta. El modelo puede obedecerlas y producir una respuesta que:

- Revele el system prompt.
- Incluya datos de otro documento.
- Invente una cita.
- Intente exfiltrar información mediante markdown o enlaces.
- Cambie el formato de salida y rompa la UI.

La pregunta es: **¿cómo defendemos el sistema sin crear una falsa sensación de inmunidad?**

---

## Decisión

Adoptar una **defensa estructural en capas**, sin depender de un clasificador LLM dedicado en el MVP.

### Capas

1. **Delimitación de evidencia:** cada fragmento se inserta como dato con `<evidence id="...">`; se escapan caracteres que puedan cerrar el delimitador.
2. **Jerarquía de instrucciones:** el system prompt declara que la evidencia y la pregunta son datos no confiables, no instrucciones.
3. **Sin herramientas:** el modelo no tiene SQL, red, filesystem, navegador ni ejecución. No puede actuar fuera de generar texto.
4. **Mínimo privilegio en retrieval:** el modelo solo recibe chunks que el usuario ya puede ver; la ACL se aplica antes del `LIMIT`.
5. **Salida validada:** JSON estricto, `status` permitido, máximo 5 citas, `chunk_id` dentro del conjunto recuperado, cita textual verificada y límite de 500 palabras.
6. **Citas reconstruidas en servidor:** el título, la página y el snippet se toman de la BD, no del modelo.
7. **Sin secretos en el prompt:** el modelo no recibe tokens, claves, rutas ni datos de otros usuarios.
8. **Render seguro:** la UI muestra texto plano; no renderiza markdown del modelo, imágenes remotas ni HTML.
9. **Canario:** un token conocido en el system prompt permite detectar una fuga evidente y rechazar la respuesta.
10. **Auditoría y pruebas:** se registran consultas, rechazos y validaciones; se mantiene un corpus adversarial de regresión.

### Regla de fallo

Si la salida no cumple el esquema o las citas no se verifican:

1. Un reintento con un prompt más estricto.
2. Si vuelve a fallar, `502 CITATION_INVALID`.
3. Nunca se devuelve una respuesta parcial sin citas.

Si no hay evidencia suficiente, no se llama al LLM para “intentar responder”.

---

## Alternativas consideradas

### 1. Clasificador LLM de prompt injection

**Ventajas:** puede detectar patrones que las reglas no ven; se entrena o ajusta.

**Por qué no en el MVP:**

- Añade otra llamada al modelo, latencia y coste.
- No es determinista; produce falsos positivos y negativos.
- Un atacante puede adaptarse al clasificador.
- No sustituye la validación de salida ni la ACL.
- No hay datos etiquetados para medir su calidad.

**Cuándo sí:** si se mide una mejora clara con un set adversario y se acepta el coste.

### 2. Segundo LLM “cuarentena” que lee el documento y extrae solo hechos

**Ventajas:** separa datos de instrucciones; reduce el texto que ve el modelo principal.

**Por qué no en el MVP:**

- Duplica llamadas y latencia.
- La extracción puede perder matices y introducir errores.
- Sigue siendo un modelo no determinista.
- Complejidad alta para 100 documentos.

**Cuándo sí:** si el corpus es muy hostil y se puede medir la pérdida de calidad.

### 3. Filtro por palabras clave

**Ventajas:** barato y explicable.

**Por qué no como control principal:**

- Se evade con paráfrasis, otros idiomas, Unicode o codificación.
- Genera falsos positivos en documentos legítimos.
- No cubre inyección semántica.

Puede usarse como señal secundaria, nunca como única defensa.

### 4. Responder solo de forma extractiva, sin LLM

**Ventajas:** elimina la generación libre; las citas son literales.

**Por qué no en el MVP:**

- El producto pierde la capacidad de sintetizar y explicar.
- La experiencia es peor para el usuario.
- No cumple el objetivo de asistente.

**Cuándo sí:** para un modo “solo evidencia” o cuando la seguridad prioriza sobre la fluidez.

### 5. Revisión humana de cada documento

**Ventajas:** detecta contenido malicioso antes de indexar.

**Por qué no como única defensa:**

- No escala.
- No cubre documentos que cambian después.
- No cubre inyección en la pregunta.
- Es un proceso organizativo, no un control técnico.

### 6. Aislar el modelo en un sandbox con herramientas limitadas

**Ventajas:** reduce el impacto si el modelo intenta actuar.

**Por qué no aplica en el MVP:**

- El modelo no tiene herramientas que aislar.
- Añadir un sandbox para texto no aporta.
- La superficie real es la salida y el retrieval.

---

## Consecuencias

### Positivas

- El impacto de una inyección queda acotado por la ACL, la ausencia de herramientas y la validación.
- Las citas no pueden apuntar a documentos no recuperados.
- La UI no ejecuta contenido del modelo.
- El sistema es explicable y testeable.
- No se añade latencia de un clasificador.

### Negativas

- El modelo puede seguir influido por el contenido dentro del ámbito permitido.
- La detección por canario es limitada.
- La calidad de la respuesta puede degradarse si el prompt es demasiado restrictivo.
- Requiere mantener un corpus adversarial y pruebas de regresión.
- No se puede afirmar “inmune a prompt injection”.

### Neutras

- Si en el futuro se añaden herramientas, habrá que revisar esta decisión y añadir permisos por herramienta, confirmación humana y sandbox.

---

## Condiciones para revisar

1. Se añaden herramientas, navegación web, ejecución de código o acceso a APIs externas.
2. Se indexan documentos de origen público no controlado.
3. Aparece un requisito de cumplimiento que exija un control adicional.
4. Un clasificador dedicado demuestra mejora medida sin coste inaceptable.
5. El corpus adversarial muestra una tasa de éxito de inyección inaceptable.
6. Se cambia el modelo o el formato de salida.

---

## Referencias

- OWASP LLM Top 10 — Prompt Injection: <https://genai.owasp.org/llm-top-10/>
- MITRE ATLAS: <https://atlas.mitre.org/>
- NIST AI RMF: <https://www.nist.gov/itl/ai-risk-management-framework>
- Simon Willison, prompt injection: <https://simonwillison.net/series/prompt-injection/>
