# ADR-001: Migración de Leaflet a MapLibre GL JS con estilos CARTO

- **Fecha:** 2026-11-11
- **Estado:** Aceptado
- **Iteración / Referencia:** Commit `beafa7b` (`feat(mapa): migrar a CARTO vectorial con MapLibre`)
- **Restricciones asociadas:** Presupuesto de licencias cartográficas (\$0), rendimiento de interfaz con >2.000 puntos críticos, coherencia tecnológica entre Web DSS y App Android.

## Contexto y disparador

En la especificación inicial (E1) se contempló Leaflet para el visor cartográfico del sistema web municipal (`apps/web-municipal`). Al integrar el volumen real de puntos críticos de Concepción (>2.000 puntos georreferenciados) junto con filtros dinámicos y leyendas de severidad, se evidenció la necesidad de renderizado acelerado por WebGL y de alinear el motor de mapas web con MapLibre Native utilizado en la aplicación Android, evitando depender de proveedores comerciales con costo por carga de mapa.

## Alternativas consideradas

1. **Mantener Leaflet con teselas raster OSM:** baja curva de aprendizaje inicial, pero renderizado basado en DOM/Canvas que degrada fluidez ante miles de marcadores interactivos y diverge tecnológicamente del cliente Android.
2. **Adoptar Mapbox GL JS:** alto rendimiento WebGL y ecosistema maduro, pero sujeto a licencia propietaria, token obligatorio y límites de cuota comercial que vulneran la restricción de costo \$0.
3. **Migrar a MapLibre GL JS (`maplibre-gl`) con estilos/teselas CARTO Positron:** motor open-source (BSD-3-Clause) con aceleración WebGL, fuentes GeoJSON nativas y paridad directa con MapLibre Native en Android.

## Decisión

Se migró el visor cartográfico web a **`maplibre-gl` (`6.17.0`)** utilizando estilos minimalistas de CARTO Positron y capas GeoJSON declarativas centralizadas en:

- `apps/web-municipal/src/components/Map/RiskMapClient.tsx`
- `apps/web-municipal/src/components/Map/maplibre-points.ts`
- `apps/web-municipal/src/config/map.ts`
- `apps/web-municipal/src/app/globals.css`

Se eliminó por completo la dependencia de Leaflet del `package.json` del proyecto web.

## Trade-off asumido

> **Se sacrificó** la simplicidad inicial y menor curva de aprendizaje de Leaflet **para obtener** renderizado WebGL fluido sobre más de 2.000 puntos críticos y paridad tecnológica con MapLibre Native en Android, **por la restricción** de costo \$0 en licencias de cartografía y los requisitos de rendimiento y usabilidad de la interfaz.

## Efecto verificado con evidencia

- `apps/web-municipal/package.json` declara `maplibre-gl` (`6.17.0`) y cero dependencias de Leaflet.
- El flujo de visualización pública y filtrado en mapa fue validado de extremo a extremo en los tres motores de navegador (Chromium, Firefox y WebKit) mediante `e2e/tests/mapa-publico.spec.ts` (CI E2E cross-browser, commit `568a7bd`).
- La cartografía web mantiene consistencia visual con el mapa ciudadano en Android (`MapaAlervi.kt`).
