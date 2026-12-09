# ADR-003: Cálculo espacial *on-the-fly* en PostGIS y análisis de sensibilidad Monte Carlo

- **Fecha:** 2026-12-02
- **Estado:** Aceptado
- **Iteración / Referencia:** Commits `127a577` (scoring espacial), `08c3821` (PR #29 `scoring`), `e024ffe` (PR #34 `monte-carlo`), `42930fc` (certificación de carga Locust)
- **Restricciones asociadas:** Consistencia inmediata al calibrar ponderaciones (RF-4), aplicación rigurosa de ciencias de la ingeniería (KPI 1.2) y RNF de rendimiento (`p95 ≤ 800 ms`, throughput `≥ 50 req/s`, 0 % fallos).

## Contexto y disparador

El sistema de soporte a la decisión (DSS) municipal permite al administrador recalibrar las ponderaciones del índice de riesgo vial y consultar de inmediato su efecto sobre el ranking de >2.000 puntos críticos, incorporando la tendencia interanual real 2020–2025 y factores de contexto urbano (colegios y paraderos OSM). Adicionalmente, era necesario respaldar matemáticamente la estabilidad del ranking frente a perturbaciones en los pesos, en lugar de asignar ponderaciones arbitrarias.

## Alternativas consideradas

1. **Recálculo *batch* nocturno en tablas materializadas:** ofrece latencias mínimas en lectura, pero impide ver el efecto inmediato de una calibración de ponderaciones (rompe el flujo interactivo del DSS municipal).
2. **Cálculo del índice de riesgo en el cliente web:** descarga trabajo del servidor, pero duplica lógica de negocio entre web y móvil, incrementa el tamaño de la respuesta y dificulta garantizar consistencia auditable.
3. **Cálculo espacial *on-the-fly* en FastAPI + PostGIS con evaluación de sensibilidad Monte Carlo:** centraliza la fórmula auditable en el backend, refleja calibraciones al instante y cuantifica la estabilidad del ranking mediante simulaciones Monte Carlo.

## Decisión

Se consolidó el motor de cálculo espacial *on-the-fly* en `packages/backend-api/app/services/spatial_service.py` sobre PostgreSQL/PostGIS, integrando:

- Tendencia interanual real basada en registros CONASET 2020–2025.
- Evaluaciones de proximidad cinemática en PostGIS para `/api/v1/alerts`.
- Módulo de análisis de sensibilidad Monte Carlo para verificar la robustez del ranking ante variaciones de ponderaciones.

## Trade-off asumido

> **Se sacrificó** una menor latencia media en `/ranking` (frente a un caché precalculado por lotes) **para obtener** recalibración inmediata de ponderaciones en el DSS y trazabilidad estadística del índice mediante simulación Monte Carlo, **por la restricción** de consistencia en tiempo real del flujo de calibración municipal y el cumplimiento verificado del RNF de rendimiento (`p95 ≤ 800 ms`).

## Efecto verificado con evidencia

- **Certificación de carga Locust (2026-12-08)** registrada en `packages/backend-api/tests/load/reports/certification_summary.json` (commit `42930fc`):
  - **3.148 peticiones totales**, **0 fallos** (`zero_failures: true`).
  - **Throughput:** `80,71 req/s` (objetivo `≥ 50 req/s`, cumplido).
  - **Latencia p95 global:** `450 ms` (objetivo `≤ 800 ms`, cumplido).
  - `/alerts` (evaluación cinemática PostGIS): `p50 = 6 ms`, `p95 = 210 ms`, `0` fallos.
  - `/ranking` (cálculo *on-the-fly* >2.000 puntos): `p50 = 380 ms`, `p95 = 470 ms`, `0` fallos.
- **Reglas de negocio y Monte Carlo:** verificados en `packages/backend-api/tests/unit/test_business_rules.py` y `packages/backend-api/tests/test_services.py` (PR #34).
