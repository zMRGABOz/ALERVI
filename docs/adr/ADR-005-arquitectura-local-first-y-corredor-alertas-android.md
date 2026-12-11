# ADR-005: Arquitectura *local-first* y filtrado direccional por corredor de alertas en Android

- **Fecha:** 2026-12-07
- **Estado:** Aceptado
- **Iteración / Referencia:** Commits `044bc75` (PR #44 `feat/mobile-corredor-alertas`), `6ab379c` (PR #47 `refactor/mobile-sync-local-first`), `78f4783`, `4f0a69a`, `0e6f1bb`
- **Restricciones asociadas:** Privacidad estricta de telemetría GNSS ciudadana (RNF-S-8 / TC-28: cero persistencia de ubicación), operación en movilidad con conectividad celular intermitente y reducción de distracción al conducir.

## Contexto y disparador

Durante las pruebas de la aplicación ciudadana Android (`apps/mobile-ciudadano`) en escenarios de conducción simulada sobre Concepción se detectaron dos problemas de diseño:

1. **Conectividad y acoplamiento de red:** depender de llamadas remotas síncronas para cargar el catálogo de puntos y evaluar alertas bloqueaba la interfaz ante caídas de red o latencias móviles.
2. **Falsas alertas en intersecciones y calles paralelas:** la evaluación puramente radial disparaba avisos por puntos críticos ubicados detrás del vehículo o en calzadas paralelas sin relación con la trayectoria real, afectando la seguridad y usabilidad del conductor.

Además, cualquier mejora debía respetar estrictamente que las coordenadas GNSS se procesaran únicamente en memoria RAM, sin persistirse en disco ni enviarse como trazas identificables.

## Alternativas consideradas

1. **Consultas HTTP síncronas al backend por cada actualización GNSS:** mantiene datos siempre frescos, pero falla en zonas sin señal, aumenta el consumo de batería/datos y eleva la exposición de ubicación del ciudadano.
2. **Evaluación local puramente radial (distancia euclidiana/Haversine sin rumbo):** sencilla de implementar, pero genera alta tasa de falsos positivos en tramas urbanas densas como el centro de Concepción.
3. **Estrategia *local-first / cache-first* con sincronización en segundo plano con *backoff* + clientes HTTP separados + corredor direccional en RAM:** separa el tráfico de catálogo y alertas, mantiene operatividad offline con el último catálogo válido y filtra alertas según rumbo sobre terreno (`RumboSobreTerreno`) sin persistir coordenadas.

## Decisión

Se refactorizó la capa de datos y dominio de la aplicación Android en tres ejes:

- **Separación de clientes HTTP** para catálogo y alertas (`ModuloRedLocal.kt`).
- **Carga *local-first / cache-first*** del catálogo y detalle de puntos con sincronización en segundo plano mediante *backoff* exponencial (`PuntosRepository.kt`, `RemotePuntosRepository.kt`, `MapaViewModel.kt`).
- **Evaluación de proximidad por corredor direccional** usando rumbo sobre terreno (`RumboSobreTerreno.kt`, `EvaluarProximidadUseCase.kt`, `ServicioAlertasProximidad.kt`), procesando la telemetría de `FusedLocationProvider` únicamente en RAM.

## Trade-off asumido

> **Se sacrificó** la actualización instantánea del catálogo de puntos críticos en el dispositivo (asumiendo consistencia eventual mediante sincronización en segundo plano con *backoff*) **para obtener** continuidad operativa ante pérdida de señal móvil, menor tasa de falsas alertas en calles paralelas y cero persistencia de trazas GNSS, **por la restricción** legal de privacidad ciudadana (RNF-S-8) y las condiciones reales de conectividad y seguridad vial durante la conducción.

## Efecto verificado con evidencia

- **Pruebas unitarias de corredor y sincronización:** `EvaluarProximidadUseCaseTest.kt`, `RumboSobreTerrenoTest.kt`, `RemotePuntosRepositoryTest.kt`, `MapaViewModelTest.kt` y `ModuloRedLocalTest.kt` validan el filtrado direccional, el *fallback* a caché local y el *backoff*.
- **Pruebas instrumentadas y privacidad (TC-28):** `AlertasProximidadInstrumentadoTest.kt` y `TC28PrivacidadInstrumentadoTest.kt` confirman la emisión de alertas sobre la ruta reproducible de Concepción (`ruta_demo_concepcion.gpx`) y la ausencia de persistencia de coordenadas GPS en almacenamiento local.
