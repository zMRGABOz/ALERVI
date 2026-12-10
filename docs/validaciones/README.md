# Validaciones con Usuarios y Auditoría de Accesibilidad — ALERVI

Este directorio respalda los artefactos de validación empírica y verificación de accesibilidad documentados en el Informe Final de Ingeniería (E4 — secciones `§2.4`, `§4.4`, `§10.3`, `§11`, `Anexo A` y `Anexo B`).

## Índice de artefactos

| Archivo | Contenido | Referencia en Informe E4 |
| :--- | :--- | :--- |
| [pauta_entrevistas.md](./pauta_entrevistas.md) | Pauta semiestructurada aplicada en las tres sesiones presenciales | Anexo A |
| [ENT-01_conductor.md](./ENT-01_conductor.md) | Sesión `ENT-01` (`P-01` — Ciudadano conductor, 29/09/2026) | Anexo B.2.1 |
| [ENT-02_municipal.md](./ENT-02_municipal.md) | Sesión `ENT-02` (`P-02` — Personal municipal de análisis e inspección vial, 16/10/2026) | Anexo B.2.2 |
| [ENT-03_peaton_ciclista.md](./ENT-03_peaton_ciclista.md) | Sesión `ENT-03` (`P-03` — Peatón y ciclista, 04/10/2026) | Anexo B.2.3 |
| [auditoria_accesibilidad_wcag.md](./auditoria_accesibilidad_wcag.md) | Auditoría automatizada `ESLint jsx-a11y` + `axe-core 4.14.0` (WCAG 2.1 A/AA) y estado TalkBack Android (08/12/2026) | `§4.4` (`RNF-U-1`) y `§10` |

---

## Registro consolidado de sesiones ejecutadas

| Código | Fecha | Sujeto | Perfil representado | Modalidad | Estado |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `ENT-01` | 29/09/2026 | `P-01` | Ciudadano conductor de la zona piloto | Presencial | Ejecutada |
| `ENT-02` | 16/10/2026 | `P-02` | Personal municipal de análisis e inspección vial (Dirección de Tránsito, Concepción) | Presencial (audio autorizado) | Ejecutada (cierra brecha E1) |
| `ENT-03` | 04/10/2026 | `P-03` | Peatón y ciclista de la zona piloto | Presencial | Ejecutada |

---

## Síntesis transversal de hallazgos (`HAL-01` a `HAL-11`)

| ID | Origen | Hallazgo identificado | Requisitos / Reglas | Tratamiento aplicado en ALERVI |
| :--- | :--- | :--- | :--- | :--- |
| `HAL-01` | `ENT-01`: P08, P15 | Avisos breves comprensibles por voz sin mirar ni manipular el teléfono en marcha. | `RF-8`, `RNF-U-4`, `RD-04`, `RB-13` | Emisión sonora automática y aviso visual conciso sin interacción táctil. |
| `HAL-02` | `ENT-01`: P16 | La repetición del aviso en detenciones y congestión genera fatiga acústica. | `RF-8`, `RB-13`, `RB-14` | Supresión bajo velocidad mínima (`RB-13`) y deduplicación por sesión/punto (`RB-14`). |
| `HAL-03` | `ENT-03`: P08 | Consulta de información pública sin obligatoriedad de instalar la app móvil. | `RF-2`, `RNF-U-1` | Mapa público accesible desde navegador web sin autenticación ni descarga. |
| `HAL-04` | `ENT-03`: P02, P03, P05 | Riesgo peatonal agravado por bloqueo visual en paraderos colapsados y colegios. | `RF-3`, `RB-5` | Ponderación de cercanía a colegios (128) y paraderos (681) OSM en el componente contextual. |
| `HAL-05` | `ENT-01`: P12; `ENT-03`: P09 | Riesgo de falsa seguridad si la falta de avisos se interpreta como vía segura. | `RF-2`, `RNF-U-3`, `RNF-U-4`, `RB-2`, `RB-6` | Advertencias visibles sobre naturaleza relativa del índice, cobertura temporal y procedencia oficial. |
| `HAL-06` | `ENT-02`: P02, P08, P11, P12 | Ausencia de plataforma centralizada municipal: notas, fichas y conteos quedan dispersos por profesional. | `RF-1`, `RF-5`, `RF-6`, `RF-7`, `RF-9` | Centralización de fichas georreferenciadas con fotografías, historial consultable y edición controlada con auditoría. |
| `HAL-07` | `ENT-02`: P04, P06, P13, P18 | Priorización por gravedad (fallecidos/lesionados) y ventana histórica mínima de 5 años para justificar semáforos. | `RF-1`, `RF-3`, `RF-4`, `RB-5` | Ingesta CONASET 2020–2025 (6 años, 4.895 registros anuales en 2.671 puntos) y desglose explicable por gravedad. |
| `HAL-08` | `ENT-02`: P05, P14, P15, P16 | CONASET omite variables del parte policial (clima, hora exacta, causa detallada), lo que puede inducir diagnósticos incompletos. | `RF-2`, `RF-4`, `RF-5`, `RNF-U-3`, `RB-2` | Fuente CONASET y límites declarados explícitamente; fichas de terreno complementan contexto cualitativo. Integración directa con partes policiales fuera de alcance (`RD-02`). |
| `HAL-09` | `ENT-02`: P09, P14, P17, P19 | Necesidad de capturar fotografías desde la perspectiva del conductor y documentar obstáculos de visibilidad (kioscos, vegetación, paraderos). | `RF-5`, `RF-6`, `RNF-U-1` | Fichas admiten hasta 3 fotografías y observaciones de entorno/geometría; perspectiva del conductor integrada como criterio operativo. |
| `HAL-10` | `ENT-02`: P07, P20 | Carácter público de los datos técnicos viales frente a la prohibición estricta de exponer datos personales de involucrados (RUT, nombres). | `RF-2`, `RF-9`, `RF-10`, `RF-11`, `RNF-S-1..4`, `RD-03` | Mapa público solo con indicadores agregados y anonimizados; gestión interna bajo RBAC (`Inspector` / `Administrador`), sin datos personales de víctimas (Ley 19.628 / 21.719). |
| `HAL-11` | `ENT-02`: P03, P05, P09 | Relevancia de equipamiento vulnerable (escuelas, centros de salud, paraderos) y virajes de buses en puntos críticos reales de Concepción. | `RF-3`, `RF-4`, `RB-5` | Confirmación del factor contextual (colegios y paraderos OSM) con pesos calibrables vía `RF-4`. |

---

## Validación de uso con usuarios representativos (`U-01` a `U-04`, 7 y 9/12/2026)

Adicionalmente a las 3 entrevistas cualitativas de concepto (`ENT-01..03`), los días 7 y 9 de diciembre de 2026 se ejecutaron **4 sesiones individuales moderadas** sobre el prototipo funcional (web local + app Android, duración media 17 min; detalle completo en `§10.3` del informe E4):

- **Participantes:** `U-01` (conductor habitual, 14 min), `U-02` (conductor ocasional, 16 min), `U-03` (Administrador Municipal, 18 min) y `U-04` (Inspector Municipal, 20 min). Todas las sesiones se documentaron mediante notas de observación, sin grabación de audio ni video.
- **Resultados:** **8 de 9 intentos completados sin ayuda (`88,9 %` global)**: `T-01` (`TC-24`: 2/2, 60 s), `T-02` (1/2 = 50 %, hallazgo `HU-01` severidad alta), `T-03` (`RNF-U-4`: 2/2), `T-04` (`TC-25`/`RNF-U-5`: 1/1, 88 s), `T-05` (1/1, 164 s) y `T-06` (`TC-26`: 1/1, 232 s).
- **Veredicto `RNF-U-2`:** cumplido en 5 de 6 tareas principales e **incumplido en `T-02`** (50 % frente al 100 % exigido por tarea).

---

## Límites metodológicos declarados
1. **Naturaleza y muestra:** Las 3 entrevistas (`ENT-01..03`, $n = 3$) y las 4 sesiones moderadas de uso (`U-01..04`, $n = 4$ en entorno controlado con cuentas de ensayo) conforman una validación exploratoria; no constituyen inferencia poblacional ni demuestran reducción empírica de siniestralidad.
2. **Cobertura de roles:** El rol `Administrador Municipal` participó en la validación de uso del prototipo (`U-03`), aunque no contó con una entrevista de levantamiento dedicada con un encargado TI municipal; sus requisitos (`RF-9`, `RF-10`, `RF-11`) fueron verificados además mediante pruebas automatizadas RBAC e inmutabilidad SQL.
3. **Contraste ranking vs. fichas reales por sector:** No se ejecutó comparación cuantitativa entre el ranking y fichas de inspección levantadas en un piloto municipal en operación real (las fichas en BD son de prueba y suites E2E/integración).
4. **Alcance institucional:** La participación de `P-02` refleja su criterio técnico profesional y no implica adopción formal ni convenio vinculante con la municipalidad.
