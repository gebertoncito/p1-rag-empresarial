# ADR-005 — Sesión JWT corta + refresh rotativo en cookie

- **Estado:** Aceptado — 2026-12-14
- **Fecha:** 2026-12-14
- **Proyecto:** P1 — Asistente RAG empresarial
- **Decisores:** Tech Lead + usuario
- **Relacionado con:** Fase 3, arquitectura; Fase 2, AUTH-01…AUTH-11

---

## Contexto

La aplicación tiene una API FastAPI y una UI Next.js. Necesita:

- Autenticación de usuarios internos.
- Roles y permisos.
- Revocación tras cambio de rol o desactivación.
- Protección contra XSS y CSRF.
- Sesiones que sobrevivan a un refresco de página.
- Coste 0 y operación simple.

La pregunta es: **¿sesiones de servidor, JWT en localStorage, JWT + refresh en cookie, o un proveedor como NextAuth?**

---

## Decisión

Usar:

- **Access token JWT** de 15 minutos, firmado con HS256.
- **Refresh token opaco** de 7 días, rotativo, en cookie `HttpOnly`.
- **Argon2id** para contraseñas.
- **Access token en memoria** del cliente; nunca en `localStorage`.
- **Refresh en cookie** `HttpOnly`, `Secure` en producción, `SameSite=Strict`, `Path=/api/v1/auth`.
- **Rotación de refresh** con detección de reutilización y revocación de familia.
- **`token_version`** en `users` para invalidar access tokens tras cambio de rol/desactivación.
- **Rate limit** de login en memoria por proceso en el MVP (5/min IP, 20/min usuario).
- **CSRF** mitigado con `SameSite=Strict` + validación de `Origin` en refresh/logout; no hay estado en GET.

### Claims del access token

```json
{
  "sub": "user-uuid",
  "role": "support_agent",
  "token_version": 3,
  "iss": "p1-rag",
  "aud": "p1-rag-web",
  "iat": 1765742400,
  "exp": 1765743300,
  "jti": "uuid"
}
```

No se incluyen datos sensibles ni permisos completos; el rol se revalida contra la BD.

### Flujo

1. `POST /auth/login` valida credenciales y crea refresh.
2. El servidor devuelve access token en JSON y refresh en cookie.
3. El cliente guarda el access token en memoria.
4. Al recargar, llama a `/auth/refresh`; la cookie viaja sola.
5. Si el access token expira, reintenta refresh una vez.
6. Logout revoca el refresh y limpia la cookie.

---

## Alternativas consideradas

### 1. Sesiones de servidor con cookie

**Ventajas:** revocación inmediata, sin token en JavaScript, simple de razonar.

**Por qué no:**

- Requiere almacenar sesiones y limpiarlas.
- La API tendría que consultar la sesión en cada request (igual que ahora consulta el usuario).
- JWT + `token_version` ya da revocación razonable.
- Para una API que podría consumir otro cliente, JWT es más flexible.

**Cuándo sí:** si se prioriza revocación instantánea y no hay clientes externos.

### 2. JWT en `localStorage`

**Ventajas:** simple.

**Por qué no:**

- Cualquier XSS puede leer el token.
- No hay `HttpOnly`.
- Es un antipatrón para sesiones de larga duración.

### 3. NextAuth/Auth.js

**Ventajas:** integración con proveedores, sesiones, UI.

**Por qué no:**

- El usuario quiere entender y controlar el backend.
- Añade una capa de abstracción y configuración.
- Para credenciales propias y RBAC, el flujo es pequeño y educativo.
- Se puede migrar a OIDC/SSO en el futuro sin reescribir la autorización.

### 4. JWT RS256

**Ventajas:** verificación con clave pública, útil con múltiples servicios.

**Por qué no en el MVP:**

- Un solo servicio firma y verifica.
- HS256 con secreto fuerte es suficiente y más simple.
- RS256 añade gestión de claves y rotación.
- Si aparecen múltiples servicios, se migra.

### 5. Cookies para todo (access + refresh)

**Ventajas:** no hay token en JS.

**Por qué no:**

- La API tendría que proteger todos los endpoints contra CSRF.
- El access token en `Authorization` es explícito y fácil de testear.
- La cookie de refresh está limitada a `/api/v1/auth`.

---

## Consecuencias

### Positivas

- Access token de vida corta; menos ventana si se filtra.
- Refresh `HttpOnly` no legible por XSS.
- Rotación detecta reutilización.
- `token_version` permite invalidar sesiones tras cambios de rol.
- El flujo es entendible y testeable.

### Negativas

- Hay que gestionar refresh tokens en BD y su rotación.
- La revocación de access tokens no es instantánea; depende de `token_version` y de la consulta al usuario.
- El rate limit en memoria no es consistente con varias réplicas.
- `SameSite=Strict` puede complicar enlaces desde otros dominios; es aceptable para una app interna.
- HS256 exige un secreto bien gestionado.

### Neutras

- La UI y la API deben ser same-site en producción; en desarrollo, CORS con credenciales.

---

## Reglas de seguridad

1. Contraseñas con Argon2id y parámetros actuales.
2. Respuesta de login genérica; no revelar si el usuario existe.
3. Refresh token opaco de al menos 256 bits; guardar solo SHA-256.
4. Revocar familia al detectar reutilización.
5. `Secure` obligatorio en producción.
6. `Origin` validado en refresh/logout.
7. No permitir access token por query string.
8. No registrar tokens ni contraseñas.
9. Invalidar sesiones al desactivar usuario o cambiar rol.
10. Último admin no puede autodegradarse.

---

## Condiciones para revisar

1. Necesidad de SSO/OIDC empresarial.
2. Varias réplicas que requieran rate limit compartido.
3. Clientes móviles o terceros que necesiten otro flujo.
4. Requisito de revocación instantánea de access tokens.
5. Múltiples servicios que verifiquen tokens (RS256).
6. Auditoría que exija sesiones de servidor.

---

## Referencias

- OWASP Password Storage Cheat Sheet: <https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html>
- OWASP Session Management Cheat Sheet: <https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html>
- RFC 7519 JWT: <https://datatracker.ietf.org/doc/html/rfc7519>
- Argon2: <https://www.rfc-editor.org/rfc/rfc9106>
