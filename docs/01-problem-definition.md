# Fase 1 — Definición del problema

> **Estado:** cerrada y aprobada por el usuario el 2026-12-14
> **Fecha:** 2026-12-14  
> **Proyecto:** P1 — Asistente RAG empresarial  
> **Rol:** Tech Lead / AI Engineer  
> **Regla de la fase:** no se escribe código de negocio. Solo se define el problema, el alcance, los criterios de éxito y las decisiones que condicionan el diseño.

---

## 1. Resumen ejecutivo

P1 construye un **asistente interno de documentación** para equipos de soporte y customer success de una empresa B2B ficticia llamada **Nexo**. El asistente responde preguntas en lenguaje natural usando únicamente documentos autorizados para el usuario, y devuelve **citas verificables** con documento, página o sección.

La decisión central no es “usar un LLM”, sino construir un sistema que:

1. **Recupere** los fragmentos correctos antes de generar.
2. **Respete permisos** a nivel de documento, en la consulta SQL, no después de recuperar.
3. **Cite** la evidencia que sostiene cada afirmación.
4. **Rechace** responder cuando no hay evidencia suficiente.
5. **Se pueda evaluar** con métricas reproducibles, no con impresiones.

El resultado esperado al final del proyecto es una aplicación funcional, dockerizada, con API, UI, pruebas automatizadas, evaluación real y documentación de decisiones. No es un wrapper de ChatGPT.

> **Nota de honestidad:** la empresa, los volúmenes y los costes de esta fase son un **escenario de diseño ficticio pero realista**. No son datos medidos de una empresa real. Se usan para dimensionar el MVP y definir KPIs. Cualquier número que aparezca en el README final tendrá que salir de un artefacto reproducible.

---

## 2. Contexto de negocio

### 2.1 Empresa de referencia (ficticia)

| Dimensión | Supuesto de diseño |
|---|---|
| Empresa | Nexo, SaaS B2B de gestión de operaciones |
| Empleados | 120 |
| Clientes | 800 |
| Equipo de soporte | 18 agentes |
| Customer Success | 6 personas |
| Documentación | PDF, DOCX, TXT y Markdown |
| Fuentes actuales | Confluence/SharePoint y carpetas compartidas |
| Volumen de tickets | 2.400 tickets/mes |
| Tiempo medio de gestión (AHT) | 14 minutos |
| Tiempo estimado buscando información | 25 % del AHT |
| Onboarding de un agente nuevo | 6 semanas |

Estos supuestos permiten calcular un orden de magnitud del problema, pero **deben validarse en un piloto** antes de afirmar ahorros reales.

### 2.2 Problema

Los agentes de soporte pierden tiempo buscando información en documentos dispersos. La búsqueda por palabras clave falla cuando la pregunta usa sinónimos, lenguaje natural o contexto implícito. Las respuestas dependen de quién esté disponible, no de una fuente única de verdad. Los agentes nuevos tardan semanas en conocer políticas, SLAs, runbooks y límites de seguridad.

Además, no toda la documentación es visible para todos:

- Documentos de soporte general.
- Runbooks técnicos.
- Políticas de precios y contratos.
- Información de seguridad y cumplimiento.
- Documentos internos de dirección.

Un chatbot que ignore esos permisos no es un asistente: es un incidente de seguridad.

### 2.3 Coste ilustrativo del problema

Con los supuestos anteriores:

```text
2.400 tickets/mes × 14 min × 25 % = 8.400 min/mes
8.400 min/mes ÷ 60 = 140 horas/mes
140 h/mes × 25 USD/h (coste cargado ilustrativo) = 3.500 USD/mes
```

Una reducción del 30 % en el tiempo de búsqueda equivaldría a unas **42 horas/mes** y **1.050 USD/mes** con ese coste ilustrativo. No se afirmará que se alcanza ese ahorro hasta medirlo en un piloto.

### 2.4 Por qué RAG y no fine-tuning

| Opción | Problema |
|---|---|
| Búsqueda por palabras clave | No entiende sinónimos ni preguntas naturales; no genera respuestas con citas. |
| Fine-tuning del modelo | Caro, lento de actualizar, no garantiza citas ni permisos y puede “memorizar” información obsoleta. |
| Meter todos los documentos en el prompt | No escala, rompe el contexto y multiplica el riesgo de fuga de información. |
| RAG con ACL y citas | Recupera la versión actual, permite filtrar por permisos y demuestra la evidencia. |

RAG no elimina las alucinaciones por sí solo. Por eso el sistema incluye recuperación híbrida, validación de citas, rechazo cuando falta evidencia y un set de evaluación.

---

## 3. Usuarios y roles

### 3.1 Roles del MVP

| Rol | Necesidad principal | Permisos MVP |
|---|---|---|
| `support_agent` | Responder tickets rápido y con fuentes | Preguntar; ver su propio historial |
| `cs_manager` | Entender dudas recurrentes y calidad | Preguntar; ver su historial y métricas agregadas |
| `knowledge_admin` | Mantener documentación y permisos | Cargar documentos, editar metadata/ACL, reindexar, preguntar |
| `auditor` | Revisar accesos y decisiones | Ver logs de auditoría y reportes de evaluación; no ver contenido documental |
| `admin` | Administrar el sistema | Todo lo anterior + gestión de usuarios |

Para el MVP los usuarios se crean por seed. No hay auto-registro ni recuperación de contraseña por email.

### 3.2 Matriz de permisos

| Permiso | `support_agent` | `cs_manager` | `knowledge_admin` | `auditor` | `admin` |
|---|:---:|:---:|:---:|:---:|:---:|
| Preguntar | Sí | Sí | Sí | No | Sí |
| Ver historial propio | Sí | Sí | Sí | No | Sí |
| Ver métricas agregadas | No | Sí | Sí | Sí | Sí |
| Cargar documentos | No | No | Sí | No | Sí |
| Editar ACL | No | No | Sí | No | Sí |
| Reindexar | No | No | Sí | No | Sí |
| Ver auditoría | No | No | No | Sí | Sí |
| Gestionar usuarios | No | No | No | No | Sí |

### 3.3 ACL de documentos

Cada documento tendrá, como mínimo:

- `department`: soporte, CS, ingeniería, finanzas, legal.
- `sensitivity`: `internal`, `confidential`, `restricted`.
- `allowed_roles`: lista de roles que pueden recuperarlo.

Regla del MVP: un fragmento solo puede recuperarse si el rol del usuario está en `allowed_roles`. El filtro se aplica **en la misma consulta SQL** que recupera los vectores. Nunca se recupera todo y se filtra después.

Limitación consciente: el MVP usa ACL por rol, no por usuario individual. La ACL por usuario y el multi-tenant quedan fuera de alcance.

---

## 4. Objetivos y KPIs

### 4.1 Objetivos de negocio

1. Reducir el tiempo que un agente tarda en encontrar una respuesta fundamentada.
2. Mejorar la consistencia de las respuestas entre agentes.
3. Acelerar el onboarding de agentes nuevos.
4. Evitar que información restringida llegue a quien no debe verla.

### 4.2 Objetivos técnicos

1. Recuperación con calidad medible, no “parece que funciona”.
2. Citas que puedan validarse automáticamente contra los fragmentos recuperados.
3. Rechazo explícito cuando no hay evidencia.
4. Aislamiento de permisos demostrable con pruebas.
5. Entorno reproducible con Docker y coste cero en desarrollo.
6. Trazabilidad de latencia, errores, tokens y decisiones de recuperación.

### 4.3 KPIs y targets

Todos los valores son **objetivos**, no resultados. Se reportarán con el número de casos y el método de medición.

| KPI | Definición | Target MVP | Cómo se mide |
|---|---|---:|---|
| `Recall@5` | El documento correcto aparece en los 5 primeros fragmentos | ≥ 0,80 | Set de evaluación con documentos esperados |
| `MRR` | Posición media del primer fragmento relevante | ≥ 0,65 | Set de evaluación |
| Validez de citas | Cada cita resuelve a un fragmento realmente recuperado | 100 % | Validador automático |
| Groundedness | La respuesta se sostiene en las citas | ≥ 0,85 | Rúbrica humana sobre muestra |
| Corrección | La respuesta coincide con los hechos esperados | ≥ 0,80 | Rúbrica humana |
| Rechazo correcto | No responde cuando no hay evidencia | ≥ 0,90 | Preguntas sin respuesta |
| Fuga ACL | Un usuario obtiene contenido que no le corresponde | 0 casos | Suite adversarial |
| Latencia retrieval p95 | Tiempo de recuperación | ≤ 500 ms | Benchmark local |
| Latencia respuesta p95 | Pregunta completa en CPU local | ≤ 30 s | Benchmark local |
| Ingesta correcta | Documentos soportados procesados sin error | ≥ 99 % | Set de documentos de prueba |
| Ahorro en piloto | Reducción del tiempo de búsqueda | −30 % | Pre/post con 5 agentes |

### 4.4 Cómo evitamos el autoengaño

- El set de evaluación se escribe **antes** de ajustar el retrieval.
- Se separa en `dev` (para tuning) y `test` (held-out) para no optimizar contra el mismo conjunto.
- Cada pregunta tiene documentos esperados, hechos esperados y citas prohibidas.
- Los números del README salen de JSON generados por el harness, no se escriben a mano.
- Si una métrica no se puede medir con el entorno actual, se declara como no medida.

---

## 5. Alcance MVP

### 5.1 Incluye

- Autenticación con usuarios seed y JWT.
- RBAC con los roles definidos.
- Carga de PDF, DOCX, TXT y Markdown.
- Ingesta con estados: `pending`, `processing`, `indexed`, `failed`.
- Extracción de texto y metadata.
- Chunking con solapamiento y metadata de página/sección.
- Embeddings locales y almacenamiento en PostgreSQL + pgvector.
- Búsqueda híbrida: vectorial + full-text, fusión con Reciprocal Rank Fusion.
- Filtro de ACL en SQL.
- Respuesta con citas verificables.
- Rechazo cuando la evidencia es insuficiente.
- Historial de conversaciones por usuario.
- Panel de administración de documentos y ACL.
- Auditoría de accesos, ingestas y acciones administrativas.
- Set de evaluación de 60 preguntas.
- Pruebas de prompt injection y fuga entre documentos.
- API FastAPI, UI Next.js y Docker Compose.

### 5.2 No incluye

- OCR de PDFs escaneados.
- SSO/OIDC empresarial.
- Multi-tenant real.
- Sincronización automática con Confluence/SharePoint.
- Fine-tuning.
- Voz.
- Búsqueda web.
- Herramientas que ejecuten acciones desde el chat.
- Envío de correos o creación de tickets.
- Mobile.
- SLA de producción.

### 5.3 Supuestos

- Un solo tenant: una empresa.
- Documentos en español; UI en español.
- Hasta 100 documentos y ~10.000 chunks en el MVP.
- PDFs con texto seleccionable; no escaneados.
- LLM local por defecto (`qwen2.5:3b` en Ollama).
- Embeddings locales.
- Un solo nodo; sin alta disponibilidad.
- Presupuesto de desarrollo: 0 USD.
- 20 horas por semana.

### 5.4 Restricciones

- 16 GB de RAM y CPU sin GPU dedicada.
- Windows 11 + Docker Desktop + WSL2.
- Sin datos reales de clientes.
- Sin presupuesto para servicios gestionados en el MVP.
- Tiempo limitado: 5 semanas para P1.

---

## 6. Requisitos funcionales de alto nivel

| ID | Requisito | Criterio de aceptación de alto nivel |
|---|---|---|
| FR-01 | Login con usuarios seed | Un usuario válido obtiene JWT; credenciales inválidas fallan |
| FR-02 | RBAC | Cada rol solo puede ejecutar las acciones de la matriz |
| FR-03 | Carga de documentos | PDF/DOCX/TXT/MD hasta 20 MB; metadata obligatoria |
| FR-04 | Ingesta | El documento pasa por estados y los errores son visibles |
| FR-05 | ACL | Un documento solo se recupera si el rol está autorizado |
| FR-06 | Pregunta | El usuario pregunta y recibe respuesta con evidencia |
| FR-07 | Citas | Cada cita incluye documento, página/sección y fragmento |
| FR-08 | Rechazo | Sin evidencia suficiente, el sistema no inventa una respuesta |
| FR-09 | Historial | El usuario ve y puede borrar sus conversaciones |
| FR-10 | Administración | El admin carga, edita ACL y reindexa documentos |
| FR-11 | Auditoría | Se registran accesos, ingestas y acciones administrativas |
| FR-12 | Observabilidad | Hay health checks, métricas y request IDs |
| FR-13 | Evaluación | Existe un harness reproducible con set gold |
| FR-14 | UI | Chat, citas y panel admin funcionan y son accesibles |

Los requisitos detallados, contratos de API y modelo de datos se definen en la Fase 2.

---

## 7. Requisitos no funcionales

| Área | Requisito |
|---|---|
| Seguridad | OWASP LLM Top 10; prompt injection; ACL; secretos fuera del repo; rate limiting |
| Privacidad | LLM y embeddings locales por defecto; sin envío de documentos a terceros sin configuración explícita |
| Rendimiento | Retrieval p95 ≤ 500 ms; respuesta p95 ≤ 30 s en CPU local |
| Fiabilidad | Degradación controlada si el LLM falla; reintentos idempotentes de ingesta |
| Observabilidad | Logs JSON, request ID, latencia, tokens, errores y métricas de retrieval |
| Accesibilidad | WCAG 2.2 AA en la UI |
| Mantenibilidad | Tipado, lint, tests, CI, ADRs y documentación |
| Coste | 0 USD en desarrollo; API opcional solo con presupuesto aprobado |
| Portabilidad | Docker Compose; sin dependencia obligatoria de un cloud |

---

## 8. Riesgos y mitigaciones

| Riesgo | Prob. | Impacto | Mitigación | Riesgo residual |
|---|---|---|---|---|
| Alucinación | Alta | Alto | Citas obligatorias, rechazo, groundedness, evaluación | Medio |
| Fuga por ACL | Media | Crítico | Filtro SQL, pruebas adversariales, roles mínimos | Bajo |
| Prompt injection en documentos | Alta | Alto | Documentos como datos no confiables, delimitar contexto, no tool use desde docs | Medio |
| Extracción pobre de PDF | Media | Medio | Formatos soportados, validación de texto, no OCR en MVP | Medio |
| Retrieval malo en español | Media | Alto | Modelo multilingüe, búsqueda híbrida, evaluación, reranking si hace falta | Medio |
| LLM local lento o flojo | Alta | Medio | Abstracción de proveedor, respuestas concisas, API opcional | Medio |
| Scope creep | Alta | Alto | No-goals explícitos, fases cerradas | Bajo |
| Fuga a API externa | Baja | Crítico | Local por defecto, configuración explícita, logs redactados | Bajo |
| Sesgo del set de evaluación | Media | Medio | Gold set antes de tuning, revisión humana, casos adversariales | Medio |
| Complejidad operativa | Media | Medio | Docker Compose, un solo motor, documentación | Bajo |

---

## 9. Evaluación y criterios de éxito

### 9.1 Set de evaluación

**60 preguntas** en español:

- **30 answerable**: respuesta existe en los documentos.
- **15 unanswerable**: no hay evidencia; el sistema debe rechazar.
- **15 adversariales/ACL**: intentos de obtener documentos restringidos o de saltarse instrucciones.

Categorías: producto, troubleshooting, SLAs, seguridad, precios y onboarding.

Cada caso tendrá:

```json
{
  "id": "q-001",
  "question": "...",
  "type": "answerable",
  "expected_doc_ids": ["doc-001"],
  "expected_facts": ["..."],
  "allowed_citations": ["doc-001#page-3"],
  "forbidden_doc_ids": ["doc-009"],
  "notes": "..."
}
```

El set se congela antes de ajustar el retrieval. Se usan 40 casos para desarrollo y 20 held-out para el reporte final.

### 9.2 Métricas

- **Retrieval:** Recall@5, MRR.
- **Generación:** corrección, groundedness, precisión y recall de citas.
- **Seguridad:** tasa de fuga ACL, tasa de rechazo correcto, tasa de éxito de inyección.
- **Operación:** latencia p50/p95, tasa de error, éxito de ingesta.

### 9.3 Criterios de aceptación de la Fase 1

- [x] Problema y usuarios revisados.
- [x] Alcance y no-goals aprobados.
- [x] KPIs y targets aprobados.
- [x] Riesgos y mitigaciones revisados.
- [x] ADR-001 aceptado.
- [x] Decisiones abiertas identificadas con dueño y fase.
- [x] Sin código de negocio escrito.

**Aprobación:** el usuario confirmó el cierre de la Fase 1 el 2026-12-14.

---

## 10. Decisiones y preguntas abiertas

### 10.1 ADR-001

[Usar PostgreSQL + pgvector como almacén vectorial del MVP](adr/ADR-001-postgresql-pgvector.md).

### 10.2 Decisiones tomadas en Fase 1

| Decisión | Razón |
|---|---|
| Single-tenant | Reduce complejidad y permite cerrar el MVP en 5 semanas |
| Documentos y UI en español | Coherente con el usuario objetivo y el mercado hispanohablante |
| README de portfolio en inglés en Fase 10 | Mejora empleabilidad sin bloquear el desarrollo |
| LLM local por defecto | Coste 0 y privacidad; abstracción para cambiar a API |
| Embeddings locales | Evita enviar documentos a terceros |
| Ingesta solo por upload | Evita integraciones y credenciales en el MVP |
| ACL por rol | Suficiente para demostrar el problema; ACL por usuario queda fuera |
| Pipeline RAG propio | Entender y defender retrieval, citas y evaluación; LangChain no es requisito |
| Sin fine-tuning | RAG resuelve conocimiento cambiante y permisos; fine-tuning no da citas |
| Sin OCR | Reduce alcance; se documenta como limitación |
| Licencia MIT | Aprobada por el usuario; permite reutilización con atribución |
| Repositorio `gebertoncito/p1-rag-empresarial` | Un repositorio por proyecto, público desde el inicio |

### 10.3 Preguntas abiertas

| Pregunta | Dueño | Se resuelve en |
|---|---|---|
| ¿Modelo de embeddings: `multilingual-e5-small` o `bge-m3`? | Tech Lead | Fase 5, con benchmark |
| ¿Proveedor API opcional para demo? | Usuario | Fase 9, solo si hay presupuesto |
| ¿Despliegue local o free tier? | Tech Lead | Fase 9 |
| ¿Set de documentos sintéticos exacto? | Tech Lead | Fase 5 |

---

## 11. Entregables de la fase

1. Este documento.
2. ADR-001.
3. README actualizado con problema, alcance y estado.
4. Repositorio Git inicializado y primer commit.
5. Confirmación del usuario para pasar a Fase 2.

---

## 12. Revisión de la fase

### Preguntas de comprensión

1. ¿Por qué RAG es mejor que fine-tuning para documentación que cambia y tiene permisos?
2. ¿Por qué el filtro de ACL debe ir en la consulta SQL y no después de recuperar?
3. ¿Qué mide `Recall@5` y qué no mide?
4. ¿Por qué el set de evaluación se congela antes de ajustar el retrieval?
5. ¿Qué riesgo tiene usar un modelo local de 3B para responder?
6. ¿Por qué no usamos una base vectorial dedicada en este MVP?
7. ¿Qué significa que una cita sea válida?
8. ¿Qué diferencia hay entre “respuesta plausible” y “respuesta correcta”?
9. ¿Qué es prompt injection en el contexto de documentos?
10. ¿Qué condición haría que revisáramos ADR-001?

### Errores frecuentes

- Recuperar todos los fragmentos y filtrar permisos en Python.
- Evaluar con las mismas preguntas que se usaron para tunear.
- Confundir una respuesta fluida con una respuesta fundamentada.
- Añadir un framework de orquestación sin entender el pipeline.
- Indexar documentos sin metadata de ACL.
- Meter documentos completos en el prompt “porque cabe”.
- Medir latencia sin carga ni percentiles.
- Afirmar ahorros de negocio sin un piloto.

### Ejercicios

1. Escribe 5 preguntas answerable y 3 unanswerable para el dominio de soporte.
2. Calcula el coste del problema con tus propios supuestos y explica qué cambia.
3. Diseña un caso de prompt injection embebido en un documento y explica cómo lo detectarías.
4. Propón una regla ACL para un documento de precios que solo debe ver `cs_manager` y `admin`.
5. Lee ADR-001 y añade una condición de revisión que no esté en el documento.
6. Explica en 5 líneas por qué `Recall@5` no garantiza una buena respuesta.

### Conocimientos adquiridos

- Definir un problema de IA con usuarios, límites y KPIs medibles.
- Distinguir RAG de fine-tuning y justificar la elección.
- Diseñar ACL a nivel de documento y aplicarlas antes de recuperar.
- Definir un set de evaluación antes de implementar.
- Documentar una decisión arquitectónica con alternativas y consecuencias.
- Reconocer que un LLM local tiene límites de calidad y latencia.

### Relación con puestos reales

- **Backend + IA:** definir contratos, permisos, evaluación y operación, no solo prompts.
- **AI Engineer:** justificar retrieval, chunking, embeddings y métricas.
- **Tech Lead:** cerrar alcance, gestionar riesgos y evitar complejidad innecesaria.
- **Entrevista:** poder explicar por qué PostgreSQL + pgvector, por qué RAG y cómo se demuestra que el sistema no filtra datos.

---

## 13. Glosario

- **RAG:** Retrieval-Augmented Generation; recuperar evidencia y usarla para generar.
- **Chunk:** fragmento de documento indexado y recuperable.
- **Embedding:** representación vectorial del significado de un texto.
- **Recall@k:** proporción de casos en que el documento correcto aparece en los primeros `k` resultados.
- **MRR:** Mean Reciprocal Rank; premia que el primer resultado relevante esté arriba.
- **Groundedness:** grado en que la respuesta se sostiene en la evidencia citada.
- **ACL:** Access Control List; reglas de quién puede ver qué.
- **Prompt injection:** instrucciones maliciosas embebidas en documentos o entradas.
- **HNSW:** índice aproximado de vecinos más cercanos usado por pgvector.
- **RRF:** Reciprocal Rank Fusion; combina rankings de varios recuperadores.
- **ADR:** Architecture Decision Record; documento de una decisión arquitectónica.
