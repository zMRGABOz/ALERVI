# Bitácora de Decisiones de Arquitectura (ADR) — ALERVI

Este directorio registra de forma cronológica y fechada las decisiones de arquitectura e iteraciones de diseño relevantes adoptadas durante el desarrollo del proyecto **ALERVI** (Evaluación de Riesgo Vial y Alertas Preventivas para la Comuna de Concepción).

Cada registro documenta: **fecha**, **estado**, **disparador/contexto**, **alternativas consideradas**, **decisión tomada**, **trade-off asumido** (en el formato *"Se sacrificó X para obtener Y, por la restricción Z"*) y **efecto verificado con evidencia** en el repositorio.

## Índice cronológico

| ID | Fecha | Decisión / Iteración | Estado | Restricción principal | Evidencia verificada |
| :--- | :--- | :--- | :--- | :--- | :--- |
| [ADR-001](./ADR-001-migracion-leaflet-a-maplibre-gl.md) | 2026-11-11 | Migración de Leaflet a MapLibre GL JS + CARTO | Aceptado | Presupuesto (\$0 en licencias) y rendimiento UI | Commit `beafa7b`; E2E cross-browser (`e2e/tests/mapa-publico.spec.ts`) |
| [ADR-002](./ADR-002-almacenamiento-dual-fotos-y-sanitizacion-exif.md) | 2026-11-14 | Almacenamiento dual de fotografías y sanitización EXIF | Aceptado | Legal (privacidad) y despliegue reproducible | Commit `0f32c86`; `storage_service.py` y suite de pruebas backend |
| [ADR-003](./ADR-003-scoring-espacial-postgis-y-sensibilidad-montecarlo.md) | 2026-12-02 | Cálculo espacial *on-the-fly* en PostGIS y análisis Monte Carlo | Aceptado | Consistencia en tiempo real y RNF rendimiento | Commits `e024ffe`, `42930fc`; Locust **80,7 req/s**, **p95 450 ms**, **0 fallos** |
| [ADR-004](./ADR-004-control-sesion-version-sesion-primer-acceso-y-mfa.md) | 2026-12-06 | Control de sesión (`version_sesion`), primer acceso y MFA admin | Aceptado | Seguridad (RNF-S-1 / RNF-S-4) y simplicidad operativa | Commits `8a1033f`, `fc723c1`; `test_lt5_auth_usuarios_inspections.py`, `test_auth_security.py` |
| [ADR-005](./ADR-005-arquitectura-local-first-y-corredor-alertas-android.md) | 2026-12-07 | Sincronización *local-first* y corredor direccional en Android | Aceptado | Privacidad GNSS (RNF-S-8) y conectividad móvil | Commits `044bc75`, `6ab379c`; `TC28PrivacidadInstrumentadoTest.kt` y pruebas unitarias/instrumentadas |
