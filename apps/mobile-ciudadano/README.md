# ALERVI — App ciudadana Android

[![Kotlin](https://img.shields.io/badge/Kotlin-2.0.21-7F52FF?logo=kotlin&logoColor=white)](https://kotlinlang.org/)
[![Jetpack Compose](https://img.shields.io/badge/Jetpack%20Compose-Material%203-4285F4?logo=jetpackcompose&logoColor=white)](https://developer.android.com/compose)
[![Hilt](https://img.shields.io/badge/DI-Hilt%202.52-3DDC84?logo=android&logoColor=white)](https://dagger.dev/hilt/)
[![MapLibre Native](https://img.shields.io/badge/Map-MapLibre%20Native-396CB2)](https://maplibre.org/)
[![Android API](https://img.shields.io/badge/Android-API%2028--35-3DDC84?logo=android&logoColor=white)](https://developer.android.com/)
[![CI Mobile](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-mobile.yml/badge.svg?branch=main)](https://github.com/zMRGABOz/ALERVI/actions/workflows/ci-mobile.yml)

Aplicación Android ciudadana de ALERVI (ALERVI · Alerta y Evaluación de Riesgo Vial)
para la comuna de Concepción: consulta pública de puntos críticos (RF-2) y alertas
de proximidad sonoras y visuales durante la conducción (RF-8), conforme al contrato
`packages/shared-contracts/openapi.yaml`.

## Demostración en dispositivo real

<table>
  <tr>
    <td align="center" width="50%">
      <img src="../../docs/assets/mobile_demo_alerta.gif" width="265" alt="Alertas de proximidad en recorrido por Av. Los Carrera" />
      <br />
      <sub><strong>Alertas direccionales en conducción:</strong> disparo por corredor cónico-acotado, atenuación en gris de puntos ya advertidos (RB-14) y rechazo de falsos positivos en calles paralelas.</sub>
    </td>
    <td align="center" width="50%">
      <img src="../../docs/assets/mobile_demo_filtros.gif" width="265" alt="Filtros acumulativos de severidad y zoom dinamico en Concepcion" />
      <br />
      <sub><strong>Exploración y filtros en MapLibre Native:</strong> conmutación instantánea sobre 2.671 puntos CONASET con escalado dinámico de marcadores por nivel de zoom.</sub>
    </td>
  </tr>
</table>

<table>
  <tr>
    <td align="center" width="33%">
      <img src="../../docs/assets/mobile_mapa_corredor.png" width="215" alt="Mapa ciudadano filtrado en Av. Los Carrera" />
      <br />
      <sub>Mapa ciudadano (Crítico + Alto)</sub>
    </td>
    <td align="center" width="33%">
      <img src="../../docs/assets/mobile_alerta_proximidad.png" width="215" alt="Pantalla de alerta preventiva de alto contraste" />
      <br />
      <sub>Alerta visual y sonora (RB-13)</sub>
    </td>
    <td align="center" width="33%">
      <img src="../../docs/assets/mobile_configuracion.png" width="215" alt="Configuracion pre-viaje de umbrales y atenuacion" />
      <br />
      <sub>Configuración pre-viaje</sub>
    </td>
  </tr>
</table>

## Arquitectura y aspectos técnicos destacados

- **Arquitectura *Local-First* y sincronización resiliente:** catálogo semilla embebido de 2.671 puntos para operación offline inmediata, estrategia *Stale-While-Revalidate* con *backoff* y clientes HTTP separados para catálogo y alertas ([ADR-005](../../docs/adr/ADR-005-arquitectura-local-first-y-corredor-alertas-android.md)).
- **Indexación espacial UTM 18S (serie de Krüger):** pre-proyección en celdas de 250 m x 250 m para consultar únicamente la vecindad local de 9 celdas sin recorrer todo el catálogo en cada lectura GNSS.
- **Corredor direccional en RAM y operación en segundo plano:** `ForegroundService` (`location`) con `FusedLocationProviderClient`, estimación de rumbo sobre el terreno en memoria cuando la precisión del sensor se degrada, y avisos sonoros sobre `STREAM_ALARM` sin requerir interacción táctil.
- **Privacidad verificada y calidad automatizada:** cero persistencia de coordenadas GPS en almacenamiento local o Logcat (validado por `TC28PrivacidadInstrumentadoTest`), Android Lint con 0 errores y cobertura JaCoCo >= 80 % en líneas y ramas verificada en CI.

## Requisitos

- JDK 17 **completo (JDK, no solo JRE)**. El JRE del sistema no sirve: `hiltJavaCompile`
  falla con «does not provide the required capabilities: [JAVA_COMPILER]». En este
  equipo usar el Temurin que descarga Gradle:
  `export JAVA_HOME=$HOME/.gradle/jdks/eclipse_adoptium-17-amd64-linux.2`
  (o cualquier JDK 17 con `javac`).
- Android SDK con platform 35 y build-tools (se descargan automáticamente al compilar si hay licencias aceptadas)

## Product flavors (ejecución 100 % local, sin claves ni servicios de pago)

| Flavor | Comportamiento |
|--------|----------------|
| `mock`  | Funciona **sin backend ni red**: fixtures JSON locales que cumplen `openapi.yaml`. |
| `local` | Consume `http://10.0.2.2:8000` (contenedor FastAPI del repo con `docker compose up`). HTTP cleartext **solo** hacia `10.0.2.2`/`localhost` y **solo en debug** (RNF-S-3). |

## Comandos verificados

```bash
# Desde este directorio (apps/mobile-ciudadano), con JAVA_HOME apuntando a JDK 17:
export JAVA_HOME=$HOME/.gradle/jdks/eclipse_adoptium-17-amd64-linux.2

./gradlew :app:assembleMockDebug      # APK flavor mock (demostración sin red)
./gradlew :app:assembleLocalDebug     # APK flavor local (backend en 10.0.2.2:8000)
./gradlew :app:testMockDebugUnitTest  # Pruebas JVM mock (RNF-M-1)
./gradlew :app:testLocalDebugUnitTest # Pruebas JVM local (RNF-M-1)
./gradlew :app:lintMockDebug          # Android Lint (RNF-M-2: 0 errores/fatales)

# Cobertura JaCoCo de lógica propia: informes por flavor + umbral ≥80 % líneas/ramas.
./gradlew :app:verificarCobertura

# Pruebas instrumentadas/E2E (requiere emulador API 34 encendido; ver abajo).
./gradlew :app:connectedMockDebugAndroidTest
```

APK generados:

- `app/build/outputs/apk/mock/debug/app-mock-debug.apk`
- `app/build/outputs/apk/local/debug/app-local-debug.apk`

Informes:

- Cobertura: `app/build/reports/jacoco/jacocoMockDebugReport/` y
  `app/build/reports/jacoco/jacocoLocalDebugReport/` (HTML/XML/CSV).
- Instrumentadas: `app/build/reports/androidTests/connected/debug/flavors/mock/index.html`.

El workflow `.github/workflows/ci-mobile.yml` ejecuta los mismos comandos: build,
pruebas JVM de ambos flavors, lint y umbral de cobertura en un job, y las
instrumentadas en un emulador API 34 en paralelo.

## Ejecución en emulador o dispositivo

El flavor `mock` es el recomendado para la demostración (no requiere backend).

1. Abrir la carpeta `apps/mobile-ciudadano` en Android Studio y esperar la
   sincronización de Gradle.
2. Elegir la variante `mockDebug` en el selector de *build variants* y ejecutar
   en el emulador o dispositivo conectado.
3. Instalación por consola:

   ```bash
   adb install -r app/build/outputs/apk/mock/debug/app-mock-debug.apk
   adb shell am start -n cl.alervi.ciudadano.mock/cl.alervi.ui.MainActivity
   ```

4. Aceptar el consentimiento, pulsar «Activar alertas» y conceder ubicación
   precisa y notificaciones.
5. La app sigue evaluando con la pantalla bloqueada gracias al
   `ServicioAlertasProximidad` (tipo `location`). En el emulador, simular el
   recorrido con `adb emu geo fix <lon> <lat> 10 12 29.16 0`
   (velocidad ≈ 15 m/s hacia el norte; el AVD debe tener `hw.gps=yes`):

   ```bash
   # Punto 101 en (-73.0543, -36.8271). Acercarse desde el sur:
   adb emu geo fix -73.0543 -36.8295 10 12 29.16 0   # ~265 m: TTC > 12 s, sin aviso
   adb emu geo fix -73.0543 -36.8283 10 12 29.16 0   # ~133 m: aviso sonoro + notificación
   ```

   En un teléfono real el GPS requiere movimiento real o una app de ubicación
   simulada de desarrollo; con el dispositivo quieto no se generan avisos
   (velocidad < 1,38 m/s).

## Notas de privacidad (E1 §5.3, Ley 21.719)

- El mapa público **no** solicita permiso de ubicación (§5.3 L837).
- El permiso `ACCESS_FINE_LOCATION` se solicita solo tras el consentimiento informado
  («Activar alertas»); se registra localmente versión del texto + fecha.
- La posición del ciudadano viaja únicamente en el cuerpo JSON de `POST /api/v1/alerts`,
  nunca se almacena localmente ni se escribe en Logcat (RNF-S-8).
- Mapa: MapLibre Native + teselas raster CARTO Positron, con atribución visible de
  OpenStreetMap (REF-10) y CARTO (REF-11). Sin Google Maps SDK ni Mapbox SDK.
