# Auditoría de Accesibilidad Web (WCAG 2.1 A/AA) y Revisión Móvil (TalkBack) — ALERVI

- **Fecha de ejecución:** 08/12/2026
- **Versión evaluada:** `origin/main` (`e97e7aa`) / `test/06-e2e-cross-browser`
- **Requisitos asociados:** `RNF-U-1` (`§4.4`), `§7.2`, `§10`

---

## 1. Interfaz Web (`apps/web-municipal`)

### Método reproducible
1. **Análisis estático (`ESLint` + `eslint-plugin-jsx-a11y`):** ejecución de `npm run lint` en `apps/web-municipal` (integrado además en `.github/workflows/ci-web.yml`).
2. **Auditoría automatizada WCAG 2.1 niveles A y AA (`axe-core 4.14.0`):** ejecutada mediante el script reproducible `node e2e/scripts/wcag_audit.mjs`, que levanta `apps/web-municipal` en modo `mock`, inyecta `apps/web-municipal/node_modules/axe-core/axe.min.js` (presente en el árbol de dependencias lockeadas de `apps/web-municipal/package-lock.json`) en Playwright Chromium (viewport `1440×900`) y ejecuta `axe.run(document, { runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] } })` sobre las 7 vistas principales.

### Resultados obtenidos

- **`npm run lint` (`ESLint` + `jsx-a11y`):** **0 errores / 0 advertencias**.
- **`axe-core 4.14.0` (WCAG 2.1 A y AA):**

| Ruta | Vista | Reglas aprobadas | Incompletas | Violaciones críticas | Violaciones totales | Detalle de hallazgo |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `/` (redirige a `/mapa`) | Mapa público | 30 | 1 | 0 | 1 | `label-content-name-mismatch` (`serious`, 1 nodo) |
| `/login` | Inicio de sesión | 23 | 1 | 0 | 1 | `label-content-name-mismatch` (`serious`, 1 nodo) |
| `/resumen` | Resumen municipal (Inspector) | 28 | 3 | 0 | 1 | `label-content-name-mismatch` (`serious`, 7 nodos) |
| `/ranking` | Ranking de puntos (Inspector) | 30 | 1 | 0 | 1 | `label-content-name-mismatch` (`serious`, 1 nodo) |
| `/terreno` | Fichas de terreno (Inspector) | 26 | 1 | 0 | 1 | `label-content-name-mismatch` (`serious`, 4 nodos) |
| `/ponderaciones` | Ponderaciones (Administrador) | 27 | 1 | 0 | 1 | `label-content-name-mismatch` (`serious`, 1 nodo) |
| `/inspectores` | Gestión de inspectores (Administrador) | 24 | 1 | 0 | 1 | `label-content-name-mismatch` (`serious`, 1 nodo) |

### Conclusión y veredicto web (`RNF-U-1`)
- **Veredicto:** **Parcial (sin violaciones críticas ni fallos de contraste)**.
- **Hallazgo declarado:** 1 defecto de severidad `serious` en `axe-core` (`label-content-name-mismatch`, criterio WCAG 2.5.3 *Label in Name*, 16 nodos en las 7 vistas; 188 reglas aprobadas acumuladas) donde el `aria-label` descriptivo no contiene literalmente el texto visible corto del control. En la taxonomía DoD corresponde a severidad **Media** (no bloquea navegación por teclado ni flujos principales, pero debe armonizarse para navegación por voz en fase de mantención).
- **Limitación declarada:** No se ejecutó auditoría manual completa con lector de pantalla sobre el 100 % de los criterios WCAG 2.1 AA, por lo que no se declara conformidad certificada integral.

---

## 2. Aplicación Móvil Android (`apps/mobile-ciudadano`)

### Revisión en código y CI
- **Controles verificados en código Compose:** uso de `semantics { contentDescription = ... }`, ocultamiento de íconos decorativos (`contentDescription = null`), encabezados navegables para TalkBack y respeto al escalado tipográfico del sistema en `Theme.kt`, `MapaScreen.kt`, `AlertaScreen.kt`, `AlerviBarraInferior.kt` y `TituloSeccion.kt`.
- **Análisis estático:** `Android Lint` integrado en `.github/workflows/ci-mobile.yml` sin errores fatales.
- **Limitación declarada:** No se realizó prueba empírica con usuarios reales dependientes de TalkBack; la validación con usuarios queda declarada pendiente de piloto.
