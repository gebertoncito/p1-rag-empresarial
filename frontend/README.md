# Frontend — Asistente RAG empresarial

UI mínima en Next.js (App Router) para operar el backend: iniciar sesión, subir documentos, seguir su indexación, preguntar y revisar citas, administrar usuarios y consultar la auditoría.

## Requisitos

- Node.js 20 o superior.
- Backend en marcha en `http://localhost:8000` (ver [`../backend/README.md`](../backend/README.md)).
- PostgreSQL y el worker de ingesta activos para que los documentos pasen de `pending` a `indexed`.

## Puesta en marcha

```powershell
cd C:\Users\evers\proyectos-ia\p1-rag-empresarial\frontend
npm install
Copy-Item .env.example .env.local   # opcional: los valores por defecto ya funcionan
npm run dev
```

Abre `http://localhost:3000`. Usuarios de desarrollo (contraseña `dev-password-12345`):

| Usuario | Rol | Puede |
|---|---|---|
| `admin` | admin | Todo |
| `karla.knowledge` | knowledge_admin | Documentos y consultas |
| `carla.manager` | cs_manager | Consultas y métricas |
| `ana.support` | support_agent | Consultas |
| `arturo.auditor` | auditor | Auditoría |

## Variables de entorno

| Variable | Por defecto | Uso |
|---|---|---|
| `API_PROXY_TARGET` | `http://localhost:8000` | Destino del rewrite interno de Next.js. Solo lo usa el servidor. |
| `NEXT_PUBLIC_API_BASE` | `/api/v1` | Base que usa el cliente en el navegador. |

El navegador habla siempre con el mismo origen (`/api/v1/...`) y Next.js reenvía al backend mediante un rewrite definido en `next.config.ts`. Así la cookie de refresco `HttpOnly` viaja sin problemas de CORS ni de `SameSite`.

El rewrite usa `experimental.proxyTimeout = 180_000` porque la primera consulta tras arrancar el backend tarda ~110 s en cargar los modelos en memoria; en caliente baja a ~15 s. El valor por defecto (30 s) provocaba un `500` del proxy.

## Scripts

| Comando | Qué hace |
|---|---|
| `npm run dev` | Servidor de desarrollo en `http://localhost:3000`. |
| `npm run build` | Build de producción; también valida tipos. |
| `npm run start` | Sirve el build de producción (requiere `npm run build`). |
| `npm run lint` | ESLint con `eslint-config-next`. |

## Modelo de sesión

- El token de acceso (15 min) vive **solo en memoria**; nunca se guarda en `localStorage`.
- La cookie de refresco (7 días, `HttpOnly`, rotativa) la gestiona el backend.
- Al cargar la app se intenta refrescar la sesión; si el backend responde 401, se muestra el login.
- `apiFetch` reintenta una vez tras refrescar cuando recibe 401 (`TOKEN_EXPIRED`), con una sola petición de refresco compartida en vuelo.

## Estructura

```text
app/
  layout.tsx            Layout raíz y metadatos
  page.tsx              Redirección a /chat o /login
  login/page.tsx        Formulario de acceso
  (app)/layout.tsx      Guard de sesión, navegación por rol y logout
  (app)/chat/           Conversaciones, envío de preguntas y citas
  (app)/documents/      Listado, filtros, subida, reintento y archivado
  (app)/admin/          Métricas y gestión de usuarios (admin)
  (app)/audit/          Registro de auditoría con filtros
components/ui.tsx       Botones, tarjetas, campos, badges y paginación
lib/api.ts              Cliente HTTP con refresco de token
lib/auth.tsx            Contexto de autenticación
lib/types.ts            Tipos de la API
lib/labels.ts           Etiquetas y colores en español
lib/format.ts           Fechas, tamaños e identificadores
lib/use-api.ts          Hook de lectura con recarga y estados
```

## Flujo manual de verificación

1. Entra con `karla.knowledge`.
2. En **Documentos**, sube un PDF/TXT/MD con título, departamento, sensibilidad y roles.
3. El documento aparece como *Pendiente*; la vista consulta cada 4 s hasta que pasa a *Indexado* (el worker debe estar corriendo).
4. En **Consultas**, pregunta algo que responda ese documento. La respuesta debe incluir fuentes con título, página o sección y fragmento.
5. Si preguntas algo sin evidencia, la respuesta se marca como *sin evidencia suficiente* y no inventa citas.
6. Entra con `arturo.auditor` y comprueba en **Auditoría** los eventos de subida, consulta y acceso.

## Limitaciones conocidas

- Sin streaming de respuestas ni renderizado Markdown (el texto se muestra tal cual).
- Sin tests de UI todavía: llegan en la fase de calidad.
- El refresco de la lista de documentos se detiene al salir de la página; no hay websockets.
- La primera consulta tras arrancar el backend tarda ~110 s (carga del modelo de embeddings y del LLM). El backend no precarga los modelos al iniciar; está anotado como mejora para la fase de calidad.
- El `proxyTimeout` de 180 s es una configuración de desarrollo. En producción el frontend se sirve detrás de un proxy inverso con su propio timeout.
- El *evidence gate* está calibrado sobre un conjunto sintético pequeño (`backend/eval/evidence_gate.json`: 5 documentos y 29 preguntas) con `EVIDENCE_MIN_VECTOR_SIMILARITY=0.82` y `EVIDENCE_MIN_FTS_RANK=0.005`: 28 de 29 aciertos (17/17 relevantes aceptadas, 11/12 negativas rechazadas). La negativa que se cuela («¿Cuántos días de teletrabajo ofrece la empresa…?», similitud 0.855) es semánticamente cercana a RRHH; endurecer el umbral hasta 0.86 la rechazaría pero perdería varias preguntas relevantes. Reproducible con `uv run --extra embeddings python -m app.scripts.calibrate_evidence`. Queda pendiente calibrar con documentos y preguntas reales.
