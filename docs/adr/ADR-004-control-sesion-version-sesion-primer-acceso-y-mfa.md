# ADR-004: Control de sesión con `version_sesion`, primer acceso obligatorio y MFA para administradores

- **Fecha:** 2026-12-06
- **Estado:** Aceptado
- **Iteración / Referencia:** Commits `8a1033f` (`feat(users): implementar primer acceso y gestion de inspectores`), `581d331` (PR #43 `LT-5`), `fc723c1` (pruebas JWT expirado, inmutabilidad SQL y auditoría RNF-S-4)
- **Restricciones asociadas:** Requisitos de seguridad (RNF-S-1 autenticación robusta, RNF-S-4 auditoría y revocación inmediata), presupuesto \$0 y simplicidad de infraestructura (sin incorporar servicios de caché adicionales).

## Contexto y disparador

Al incorporar el ciclo de vida completo de cuentas de inspectores municipales (alta con contraseña temporal, cambio de clave y desactivación por el administrador), se identificó que los tokens JWT puramente *stateless* permitían que un inspector dado de baja o con contraseña recién cambiada siguiera operando hasta la expiración natural del token (o durante ventanas de caché de 30 s). Además, era necesario proteger las credenciales iniciales entregadas a nuevos inspectores y mantener el segundo factor de autenticación (MFA) exigido para el rol `administrador`.

## Alternativas consideradas

1. **JWT puramente *stateless* con TTL corto (p. ej., 15 min):** no requiere consultas adicionales a base de datos, pero mantiene una ventana de exposición inaceptable tras la desactivación inmediata de una cuenta comprometida.
2. **Lista negra (*denylist*) de tokens en Redis:** permite revocación inmediata en memoria, pero introduce un nuevo componente de infraestructura a desplegar, monitorear y mantener.
3. **Claim `version_sesion` en JWT validado contra PostgreSQL + ticket de primer acceso de un solo uso + MFA TOTP (RFC 6238) para `administrador`:** revocación instantánea reutilizando PostgreSQL, cambio forzado de contraseña inicial y doble factor sin añadir nuevos servicios.

## Decisión

Se adoptó el esquema combinado de seguridad en `packages/backend-api/app/core/security.py`, `packages/backend-api/app/services/crud_service.py` y `packages/db/migrations/005_gestion_inspectores.sql`:

- Columna `version_sesion` en la tabla `usuario`, incluida como claim en cada JWT y verificada contra BD en cada solicitud autenticada; desactivar un usuario o cambiar su clave incrementa `version_sesion` e invalida al instante cualquier token previo.
- Flujo de **primer acceso obligatorio** (`requiere_cambio_clave`) mediante `ticket_primer_acceso` de un solo uso antes de emitir una sesión Bearer normal.
- **MFA obligatorio para `administrador`** en `POST /api/v1/auth/login` validado mediante TOTP estándar **RFC 6238** (`ADMIN_TOTP_SECRET`, ventana ±30 s) y código canónico únicamente en modo debug (`ADMIN_MFA_DEFAULT_CODE`), más bloqueo temporal tras 5 intentos fallidos y auditoría inmutable.

## Trade-off asumido

> **Se sacrificó** la validación 100 % *stateless* de los tokens JWT (agregando una consulta liviana de `version_sesion` en PostgreSQL por petición autenticada) **para obtener** revocación inmediata de sesiones y protección de primer acceso sin incorporar Redis, **por la restricción** de presupuesto/simplicidad operativa y los requisitos no funcionales de seguridad (RNF-S-1 y RNF-S-4).

## Efecto verificado con evidencia

- `packages/backend-api/tests/unit/test_lt5_auth_usuarios_inspections.py`: verifica revocación inmediata al incrementar `version_sesion` (sin ventana de 30 s) y rechazo HTTP `401` al intentar reutilizar un `ticket_primer_acceso`.
- `packages/backend-api/tests/test_services.py` (`test_verify_mfa_code_unit`, `test_authenticate_user_admin_mfa_unit`): verifica validación RFC 6238 y exigencia de MFA (`401` si falta o es inválido) para administradores.
- `packages/backend-api/tests/integration/test_auth_security.py`: verifica rechazo de JWT expirado (TC-31), bloqueo por intentos fallidos, inmutabilidad SQL y registro de auditoría (`usuario_desactivar`, `usuario_cambiar_clave`, `login_ok`/`login_fallido`).
