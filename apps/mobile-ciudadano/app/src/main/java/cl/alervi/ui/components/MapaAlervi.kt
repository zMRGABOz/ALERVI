package cl.alervi.ui.components

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.annotation.SuppressLint
import android.view.Gravity
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.materialIcon
import androidx.compose.material.icons.materialPath
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import cl.alervi.R
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.PuntoCritico
import com.google.gson.JsonObject
import com.google.gson.JsonPrimitive
import kotlinx.coroutines.delay
import org.maplibre.android.MapLibre
import org.maplibre.android.camera.CameraUpdateFactory
import org.maplibre.android.geometry.LatLng
import org.maplibre.android.location.LocationComponent
import org.maplibre.android.location.LocationComponentActivationOptions
import org.maplibre.android.location.LocationComponentOptions
import org.maplibre.android.location.modes.CameraMode
import org.maplibre.android.maps.MapLibreMap
import org.maplibre.android.maps.MapView
import org.maplibre.android.maps.Style
import org.maplibre.android.style.expressions.Expression
import org.maplibre.android.style.layers.CircleLayer
import org.maplibre.android.style.layers.PropertyFactory
import org.maplibre.android.style.sources.GeoJsonSource
import org.maplibre.geojson.Feature
import org.maplibre.geojson.FeatureCollection
import org.maplibre.geojson.Point

/**
 * Mapa público de puntos críticos (RF-2).
 *
 * Decisiones técnicas:
 *  - Base CARTO Positron. La atribución nativa de
 *    MapLibre queda SIEMPRE habilitada (REF-10 OSM + REF-11 CARTO).
 *  - Código de color por `nivel_riesgo` homologado con el mapa web:
 *    CRITICO #8B1E3F, ALTO #D9481B, MEDIO #DDAA11, BAJO #0369A1.
 *  - Marcadores = `GeoJsonSource` + `CircleLayer`, con la propiedad "color" en
 *    cada feature; los puntos se actualizan en caliente sin recrear el mapa.
 *    `circle-radius` y `circle-stroke-width` son PÍXELES de pantalla en
 *    MapLibre: se multiplican por la densidad para verse como dp reales.
 *  - Si el estilo no carga (sin red), el mapa queda vacío sin crashear; los
 *    datos de puntos ya son locales (fixtures según flavor).
 *  - Privacidad (RNF-S-8): no se registran coordenadas en logs.
 */
private const val URL_ESTILO_POSITRON = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"

/** Identificador de la fuente GeoJSON de puntos críticos. */
private const val FUENTE_PUNTOS = "fuente-puntos-criticos"

/** Identificador de la capa de círculos de puntos críticos (clic consultable). */
private const val CAPA_PUNTOS = "capa-puntos-criticos"

/** Cámara inicial del mapa público: Concepción (RB-1, zona piloto). */
private const val MODELO_CONCEPCION_LAT = -36.8270

private const val MODELO_CONCEPCION_LON = -73.0503

private const val ZOOM_INICIAL: Double = 12.5

private const val ZOOM_MINI_MAPA: Double = 16.0

/**
 * Escalado dinámico de marcadores por nivel de zoom (ADR-005):
 * evita solapamiento visual en vista comunal (zoom 11–13) de los 2.671 puntos
 * de Concepción y amplía el área táctil al acercarse a nivel de calle (zoom 15–17).
 */
private const val ZOOM_ESCALA_1 = 11f
private const val ZOOM_ESCALA_2 = 13f
private const val ZOOM_ESCALA_3 = 15f
private const val ZOOM_ESCALA_4 = 17f

private const val RADIO_ZOOM_11_DP = 1.2f
private const val RADIO_ZOOM_13_DP = 2.4f
private const val RADIO_ZOOM_15_DP = 4.0f
private const val RADIO_ZOOM_17_DP = 5.5f

private const val BORDE_ZOOM_11_DP = 0.4f
private const val BORDE_ZOOM_13_DP = 0.6f
private const val BORDE_ZOOM_15_DP = 1.0f
private const val BORDE_ZOOM_17_DP = 1.3f

private const val COLOR_BORDE_MARCADOR = "#FFFFFF"

/**
 * Rojo de riesgo para el marcador del mini mapa (la llamada de la
 * pantalla no entrega el nivel; se usa el color de CRITICO, máxima urgencia).
 */
private const val COLOR_RIESGO = "#8B1E3F"

private const val COLOR_CRITICO = "#8B1E3F"

private const val COLOR_ALTO = "#D9481B"

private const val COLOR_MEDIO = "#DDAA11"

private const val COLOR_BAJO = "#0369A1"

/** Gris pizarra atenuado para puntos ya advertidos en la sesión activa (nunca verde, RB-6). */
private const val COLOR_ADVERTIDO = "#6B7280"

// ---------------------------------------------------------------------------
// "Mi ubicación" (brecha #3) y márgenes de controles nativos (bugs #1/#2)
// ---------------------------------------------------------------------------

/** Acento institucional del punto azul y del botón "Mi ubicación" (#245A81 web). */
private const val COLOR_ACENTO_UBICACION = "#245A81"

/** Zoom de centrado al pulsar "Mi ubicación" (nivel de calle). */
private const val ZOOM_MI_UBICACION: Double = 15.5

/** Duración de la animación de centrado; corta para consulta en conducción (RD-04). */
private const val DURACION_CENTRADO_MS = 600

/**
 * Sondeo barato de la última posición conocida. Se lee el campo en memoria del
 * `LocationComponent` (sin llamadas al sistema), solo para habilitar el botón.
 */
private const val INTERVALO_CONSULTA_UBICACION_MS = 1_500L

/**
 * Margen superior de la brújula nativa: deja libre la franja de chips de
 * severidad (Bug #1). La pantalla puede ampliarlo cuando el chip offline
 * ocupa una segunda fila.
 */
private val MARGEN_SUPERIOR_CONTROLES_DP = 64.dp

/** Margen derecho común de brújula y controles nativos. */
private val MARGEN_DERECHO_CONTROLES_DP = 12.dp

/** Margen izquierdo del logo de MapLibre sobre el borde del mapa. */
private val MARGEN_IZQUIERDO_LOGO_DP = 8.dp

/**
 * Margen izquierdo del botón (i) de atribución: el logo mide 88 dp y arranca
 * en 8 dp, así que 100 dp los separa 4 dp sin solaparlos.
 */
private val MARGEN_IZQUIERDO_ATRIBUCION_DP = 100.dp

/** Separación entre la franja nativa (logo/atribución) y la tarjeta inferior. */
private val SEPARACION_SOBRE_TARJETA_DP = 4.dp

/** Separación entre el botón "Mi ubicación" y la tarjeta de información. */
private val SEPARACION_BOTON_TARJETA_DP = 12.dp

/** Tamaño táctil del botón "Mi ubicación" (objetivo mínimo accesible). */
private val TAMANO_BOTON_UBICACION_DP = 48.dp

/**
 * Icono `my_location` de Material. `material-icons-extended` no es dependencia
 * del proyecto (solo `material-icons-core`), así que se declara aquí el mismo
 * trazado oficial para no agregar artefactos ni recursos fuera del alcance.
 */
private val IconoMiUbicacion: ImageVector by lazy {
    materialIcon(name = "Alervi.MiUbicacion") {
        materialPath {
            moveTo(12f, 8f)
            curveToRelative(-2.21f, 0f, -4f, 1.79f, -4f, 4f)
            reflectiveCurveToRelative(1.79f, 4f, 4f, 4f)
            reflectiveCurveToRelative(4f, -1.79f, 4f, -4f)
            reflectiveCurveToRelative(-1.79f, -4f, -4f, -4f)
            close()
            moveTo(20.94f, 11f)
            curveToRelative(-0.46f, -4.17f, -3.77f, -7.48f, -7.94f, -7.94f)
            verticalLineTo(1f)
            horizontalLineToRelative(-2f)
            verticalLineToRelative(2.06f)
            curveTo(6.83f, 3.52f, 3.52f, 6.83f, 3.06f, 11f)
            horizontalLineTo(1f)
            verticalLineToRelative(2f)
            horizontalLineToRelative(2.06f)
            curveToRelative(0.46f, 4.17f, 3.77f, 7.48f, 7.94f, 7.94f)
            verticalLineTo(23f)
            horizontalLineToRelative(2f)
            verticalLineToRelative(-2.06f)
            curveToRelative(4.17f, -0.46f, 7.48f, -3.77f, 7.94f, -7.94f)
            horizontalLineTo(23f)
            verticalLineToRelative(-2f)
            horizontalLineToRelative(-2.06f)
            close()
            moveTo(12f, 19f)
            curveToRelative(-3.87f, 0f, -7f, -3.13f, -7f, -7f)
            reflectiveCurveToRelative(3.13f, -7f, 7f, -7f)
            reflectiveCurveToRelative(7f, 3.13f, 7f, 7f)
            reflectiveCurveToRelative(-3.13f, 7f, -7f, 7f)
            close()
        }
    }
}

/** Color de riesgo del nivel como hex (paleta de la app). */
internal fun NivelRiesgo.colorHexRiesgo(): String =
    when (this) {
        NivelRiesgo.CRITICO -> COLOR_CRITICO
        NivelRiesgo.ALTO -> COLOR_ALTO
        NivelRiesgo.MEDIO -> COLOR_MEDIO
        NivelRiesgo.BAJO -> COLOR_BAJO
    }

/** Construye la colección GeoJSON de los puntos críticos con color por nivel o atenuado en gris. */
private fun construirColeccion(
    puntos: List<PuntoCritico>,
    puntosAdvertidos: Set<Int> = emptySet(),
    atenuarPuntosAdvertidos: Boolean = false,
): FeatureCollection =
    FeatureCollection.fromFeatures(
        puntos.map { punto ->
            val colorHex =
                if (atenuarPuntosAdvertidos && punto.idPunto in puntosAdvertidos) {
                    COLOR_ADVERTIDO
                } else {
                    punto.nivelRiesgo.colorHexRiesgo()
                }
            val propiedades =
                JsonObject().apply {
                    addProperty("id_punto", punto.idPunto)
                    addProperty("color", colorHex)
                    addProperty("nombre", punto.nombreInterseccion)
                }
            Feature.fromGeometry(
                Point.fromLngLat(punto.longitud, punto.latitud),
                propiedades,
            )
        },
    )

private fun coleccionVacia(): FeatureCollection = FeatureCollection.fromFeatures(ArrayList())

/** Feature puntual de un solo marcador con su color de riesgo. */
private fun featurePunto(
    latitud: Double,
    longitud: Double,
    color: String,
): Feature =
    Feature.fromGeometry(
        Point.fromLngLat(longitud, latitud),
        JsonObject().apply { addProperty("color", color) },
    )

/**
 * Capa de círculos con interpolación lineal por nivel de zoom (ADR-005):
 * color por propiedad "color" y borde blanco. Los valores en dp se multiplican
 * por [densidad] porque MapLibre interpreta `circle-radius` y `circle-stroke-width`
 * en píxeles físicos.
 */
private fun crearCapaPuntos(
    idCapa: String,
    idFuente: String,
    densidad: Float,
): CircleLayer {
    val expresionRadio =
        Expression.interpolate(
            Expression.linear(),
            Expression.zoom(),
            Expression.stop(ZOOM_ESCALA_1, RADIO_ZOOM_11_DP * densidad),
            Expression.stop(ZOOM_ESCALA_2, RADIO_ZOOM_13_DP * densidad),
            Expression.stop(ZOOM_ESCALA_3, RADIO_ZOOM_15_DP * densidad),
            Expression.stop(ZOOM_ESCALA_4, RADIO_ZOOM_17_DP * densidad),
        )
    val expresionBorde =
        Expression.interpolate(
            Expression.linear(),
            Expression.zoom(),
            Expression.stop(ZOOM_ESCALA_1, BORDE_ZOOM_11_DP * densidad),
            Expression.stop(ZOOM_ESCALA_2, BORDE_ZOOM_13_DP * densidad),
            Expression.stop(ZOOM_ESCALA_3, BORDE_ZOOM_15_DP * densidad),
            Expression.stop(ZOOM_ESCALA_4, BORDE_ZOOM_17_DP * densidad),
        )
    return CircleLayer(idCapa, idFuente).withProperties(
        PropertyFactory.circleRadius(expresionRadio),
        PropertyFactory.circleColor(Expression.get("color")),
        PropertyFactory.circleStrokeWidth(expresionBorde),
        PropertyFactory.circleStrokeColor(COLOR_BORDE_MARCADOR),
        PropertyFactory.circleOpacity(0.92f),
    )
}

/**
 * Estado interno del mapa (no recreable al cambiar los datos): conserva la
 * referencia al mapa y permite publicar la colección vigente en la fuente
 * GeoJSON cuando el estilo esté cargado.
 */
private class ControladorMapaPuntos(
    val fuente: GeoJsonSource,
) {
    var mapa: MapLibreMap? = null

    /** Estilo cargado; se requiere para activar el `LocationComponent`. */
    var estilo: Style? = null

    var coleccion: FeatureCollection = coleccionVacia()

    /** Publica la colección vigente; si el estilo aún no está cargado, queda en cola. */
    fun publicarPuntos() {
        mapa?.getStyle { estilo ->
            estilo.getSourceAs<GeoJsonSource>(fuente.id)?.setGeoJson(coleccion)
        }
    }
}

/**
 * Puente en RAM entre la capa de UI y el `LocationComponent` de MapLibre.
 *
 * RNF-S-8: no guarda ni expone coordenadas; solo lee la última posición que el
 * propio componente mantiene en memoria para centrar la cámara al pulsar el
 * botón. Se destruye junto con el mapa (no se persiste ni se registra).
 */
private class ControlUbicacionMapa {
    private var mapa: MapLibreMap? = null
    private var componente: LocationComponent? = null

    /** Enlaza el mapa y su componente; se invoca tras cada intento de activación. */
    fun enlazar(mapaLibre: MapLibreMap, componenteUbicacion: LocationComponent) {
        mapa = mapaLibre
        componente = componenteUbicacion
    }

    /** Deja de apuntar al componente (permiso revocado o mapa destruido). */
    fun limpiar() {
        mapa = null
        componente = null
    }

    /** Oculta el punto azul sin desmontar la capa del estilo (TC-27). */
    @SuppressLint("MissingPermission")
    fun desactivar() {
        runCatching {
            componente?.takeIf { it.isLocationComponentActivated }?.setLocationComponentEnabled(false)
        }
        componente = null
    }

    /** True si el componente está activo y ya recibió una posición en memoria. */
    fun hayUbicacionConocida(): Boolean =
        runCatching {
            val componenteActual = componente ?: return false
            componenteActual.isLocationComponentActivated && componenteActual.lastKnownLocation != null
        }.getOrDefault(false)

    /**
     * Centra la cámara en la última posición conocida (zoom 15.5).
     * Devuelve false si no hay permiso efectivo, componente activo o posición;
     * en ese caso la UI no promete seguimiento (TC-27, RD-04).
     */
    fun centrarEnUbicacionConocida(): Boolean {
        val mapaActual = mapa ?: return false
        val ubicacion =
            runCatching {
                componente
                    ?.takeIf { it.isLocationComponentActivated }
                    ?.lastKnownLocation
            }.getOrNull() ?: return false
        mapaActual.animateCamera(
            CameraUpdateFactory.newLatLngZoom(
                LatLng(ubicacion.latitude, ubicacion.longitude),
                ZOOM_MI_UBICACION,
            ),
            DURACION_CENTRADO_MS,
        )
        return true
    }
}

/**
 * Desplaza brújula, logo y atribución nativos para que NUNCA queden bajo la
 * barra de filtros ni bajo la tarjeta inferior (bugs #1 y #2, REF-10/REF-11).
 *
 * @param margenSuperiorPx espacio reservado por los chips superiores.
 * @param margenInferiorPx altura total de la tarjeta inferior con su relleno.
 */
private fun aplicarMargenesControlesNativos(
    mapa: MapLibreMap,
    densidad: Float,
    margenSuperiorPx: Int,
    margenInferiorPx: Int,
) {
    val derechaPx = (MARGEN_DERECHO_CONTROLES_DP.value * densidad).toInt()
    val separacionPx = (SEPARACION_SOBRE_TARJETA_DP.value * densidad).toInt()
    val izquierdaLogoPx = (MARGEN_IZQUIERDO_LOGO_DP.value * densidad).toInt()
    val izquierdaAtribucionPx = (MARGEN_IZQUIERDO_ATRIBUCION_DP.value * densidad).toInt()
    val inferiorPx = margenInferiorPx + separacionPx

    mapa.uiSettings.apply {
        // Bug #1: la brújula baja por debajo de la franja de filtros.
        setCompassGravity(Gravity.TOP or Gravity.END)
        setCompassMargins(0, margenSuperiorPx, derechaPx, 0)
        // Bug #2: logo y (i) quedan POR ENCIMA de la tarjeta inferior; ambos
        // abajo a la izquierda para no chocar con el botón "Mi ubicación".
        setLogoGravity(Gravity.BOTTOM or Gravity.START)
        setLogoMargins(izquierdaLogoPx, 0, 0, inferiorPx)
        setAttributionGravity(Gravity.BOTTOM or Gravity.START)
        setAttributionMargins(izquierdaAtribucionPx, 0, 0, inferiorPx)
    }
}

/** True solo si el sistema realmente otorgó el permiso (evita SecurityException). */
private fun permisoSistemaConcedido(contexto: Context): Boolean =
    ContextCompat.checkSelfPermission(
        contexto,
        Manifest.permission.ACCESS_FINE_LOCATION,
    ) == PackageManager.PERMISSION_GRANTED

/**
 * Activa el punto azul de MapLibre SOLO con permiso concedido (TC-27).
 *
 * Usa `LocationComponentActivationOptions` con el motor por defecto y
 * `LocationComponentOptions` con pulso y tinte institucional (#245A81). La
 * posición la mantiene el propio componente en RAM (RNF-S-8). La cámara no
 * sigue al usuario automáticamente: el centrado es una acción explícita
 * del botón (RD-04).
 */
@SuppressLint("MissingPermission")
private fun activarComponenteUbicacion(
    contexto: Context,
    mapa: MapLibreMap,
    estilo: Style,
    control: ControlUbicacionMapa,
) {
    val componente = mapa.locationComponent ?: return
    control.enlazar(mapa, componente)
    if (componente.isLocationComponentActivated) {
        // Permiso restablecido tras una revocación: solo se vuelve a mostrar.
        runCatching {
            componente.setLocationComponentEnabled(true)
            componente.setCameraMode(CameraMode.NONE)
        }
        return
    }

    val colorAcento = android.graphics.Color.parseColor(COLOR_ACENTO_UBICACION)
    val opcionesComponente =
        LocationComponentOptions
            .builder(contexto)
            .pulseEnabled(true)
            .pulseColor(colorAcento)
            .pulseAlpha(0.35f)
            .accuracyColor(colorAcento)
            .accuracyAlpha(0.12f)
            .foregroundTintColor(colorAcento)
            .build()
    val opcionesActivacion =
        LocationComponentActivationOptions
            .builder(contexto, estilo)
            .locationComponentOptions(opcionesComponente)
            .useDefaultLocationEngine(true)
            .build()

    // Si el permiso real no está (aún) disponible, se ignora: la app no
    // promete seguimiento y el botón permanece deshabilitado.
    runCatching {
        componente.activateLocationComponent(opcionesActivacion)
        componente.setLocationComponentEnabled(true)
        componente.setCameraMode(CameraMode.NONE)
    }
}

/**
 * Envoltorio del [MapView] con destrucción IDEMPOTENTE: MapLibre no tolera
 * llamar `onDestroy()` dos veces (rotación, cierre de actividad), así que la
 * destrucción real ocurre a lo más una vez, sea por el evento ON_DESTROY del
 * ciclo de vida o por la eliminación del Composable.
 */
private class VistaMapaCiclo(
    val vista: MapView,
) {
    private var destruida = false

    fun destruir() {
        if (!destruida) {
            destruida = true
            vista.onDestroy()
        }
    }
}

/** Puente entre el ciclo de vida del Composable y el de MapView, sin fugas. */
@Composable
private fun RecordatorioCicloMapa(
    conjunto: VistaMapaCiclo,
    propiedadClave: Any,
) {
    val propietarioCiclo = LocalLifecycleOwner.current
    DisposableEffect(propietarioCiclo, propiedadClave) {
        val vistaMapa = conjunto.vista
        val observador =
            LifecycleEventObserver { _, evento ->
                when (evento) {
                    Lifecycle.Event.ON_START -> vistaMapa.onStart()
                    Lifecycle.Event.ON_RESUME -> vistaMapa.onResume()
                    Lifecycle.Event.ON_PAUSE -> vistaMapa.onPause()
                    Lifecycle.Event.ON_STOP -> {
                        vistaMapa.onLowMemory()
                        vistaMapa.onStop()
                    }
                    Lifecycle.Event.ON_DESTROY -> {
                        vistaMapa.onLowMemory()
                        conjunto.destruir() // idempotente
                    }
                    else -> {}
                }
            }
        propietarioCiclo.lifecycle.addObserver(observador)
        // La composición suele ocurrir con el host ya en STARTED/RESUMED: el
        // observador no recibirá esos eventos pasados, se aplica el estado
        // vigente manualmente (MapView exige onStart/onResume para dibujar).
        val estadoActual = propietarioCiclo.lifecycle.currentState
        when {
            estadoActual.isAtLeast(Lifecycle.State.RESUMED) -> {
                vistaMapa.onStart()
                vistaMapa.onResume()
            }
            estadoActual.isAtLeast(Lifecycle.State.STARTED) -> vistaMapa.onStart()
        }
        onDispose {
            propietarioCiclo.lifecycle.removeObserver(observador)
            conjunto.destruir() // idempotente: no se destruye dos veces
        }
    }
}

/**
 * Mapa interactivo de puntos críticos (pantalla 03, RF-2).
 *
 * Incluye el indicador y el botón "Mi ubicación" (brecha #3): el punto azul
 * del `LocationComponent` solo se activa con `ACCESS_FINE_LOCATION` concedido
 * (TC-27) y la cámara se centra únicamente cuando el usuario lo pide (RD-04).
 * La posición vive solo en RAM (RNF-S-8).
 *
 * @param puntos Puntos críticos a dibujar; cambiarlos NO recrea el mapa.
 * @param onPuntoSeleccionado Invocado con el id del punto tocado.
 * @param permisoUbicacionConcedido Habilita el punto azul y el botón (TC-27).
 * @param margenSuperiorControles Espacio ocupado por los chips superiores:
 *   la brújula nativa se desplaza justo debajo (bug #1).
 * @param margenInferiorControles Altura de la tarjeta inferior: logo y
 *   atribución nativos se desplazan justo por encima (bug #2).
 */
@Composable
fun MapaAlervi(
    puntos: List<PuntoCritico>,
    onPuntoSeleccionado: (Int) -> Unit,
    modifier: Modifier = Modifier,
    permisoUbicacionConcedido: Boolean = false,
    margenSuperiorControles: Dp = MARGEN_SUPERIOR_CONTROLES_DP,
    margenInferiorControles: Dp = 0.dp,
    puntosAdvertidos: Set<Int> = emptySet(),
    atenuarPuntosAdvertidos: Boolean = false,
) {
    val contexto = LocalContext.current
    // Idempotente: MapLibre.getInstance debe ejecutarse antes de crear MapView
    // AlerviApp.onCreate ya lo inicializó.
    MapLibre.getInstance(contexto)

    // circle-radius/circle-stroke-width son px de pantalla en MapLibre:
    // se escalan por densidad para lograr las cotas en dp de la interpolación por zoom.
    val densidad = LocalDensity.current.density

    val margenSuperiorPx = (margenSuperiorControles.value * densidad).toInt()
    val margenInferiorPx = (margenInferiorControles.value * densidad).toInt()

    val accionSeleccion = rememberUpdatedState(onPuntoSeleccionado)
    val coleccionInicial =
        remember {
            construirColeccion(
                puntos = puntos,
                puntosAdvertidos = puntosAdvertidos,
                atenuarPuntosAdvertidos = atenuarPuntosAdvertidos,
            )
        }
    val controlador = remember { ControladorMapaPuntos(GeoJsonSource(FUENTE_PUNTOS, coleccionInicial)) }
    val controlUbicacion = remember { ControlUbicacionMapa() }
    var mapaListo by remember { mutableStateOf(false) }
    var hayUbicacionConocida by remember { mutableStateOf(false) }
    val vistaMapa =
        remember {
            VistaMapaCiclo(
                MapView(contexto).apply {
                    // MapView exige onCreate antes de cualquier onStart/onResume.
                    onCreate(null)
                },
            )
        }

    RecordatorioCicloMapa(vistaMapa, propiedadClave = Unit)

    // Mapa + estilo + capa de puntos + clic en marcador, UNA sola vez.
    DisposableEffect(Unit) {
        vistaMapa.vista.getMapAsync { mapa ->
            controlador.mapa = mapa
            // REF-10/REF-11: atribución OSM/CARTO siempre visible.
            mapa.uiSettings.setAttributionEnabled(true)
            // Bug #1 y #2: primera aplicación de márgenes; el efecto posterior
            // los recalcula cuando cambia el tamaño de la tarjeta o del chip.
            aplicarMargenesControlesNativos(mapa, densidad, margenSuperiorPx, margenInferiorPx)
            // Cámara inicial: Concepción, zoom 12.5 (RB-1, zona piloto).
            mapa.moveCamera(
                CameraUpdateFactory.newLatLngZoom(
                    LatLng(MODELO_CONCEPCION_LAT, MODELO_CONCEPCION_LON),
                    ZOOM_INICIAL,
                ),
            )
            mapa.setStyle(
                Style.Builder().fromUri(URL_ESTILO_POSITRON),
                Style.OnStyleLoaded { estilo ->
                    controlador.estilo = estilo
                    estilo.addSource(controlador.fuente)
                    estilo.addLayer(crearCapaPuntos(CAPA_PUNTOS, FUENTE_PUNTOS, densidad))
                    controlador.publicarPuntos()
                    // Clic en marcador: se consultan las features renderizadas
                    // en el punto tocado y se extrae id_punto (RF-2). El
                    // listener devuelve true solo si consumió el clic.
                    mapa.addOnMapClickListener { latLng ->
                        val puntoPantalla = mapa.projection.toScreenLocation(latLng)
                        val caracteristicas = mapa.queryRenderedFeatures(puntoPantalla, CAPA_PUNTOS)
                        val idPunto =
                            caracteristicas.firstOrNull()
                                ?.getProperty("id_punto")
                                ?.let { elemento ->
                                    if (elemento is JsonPrimitive && elemento.isNumber) {
                                        elemento.asInt
                                    } else {
                                        null
                                    }
                                }
                        if (idPunto != null) {
                            accionSeleccion.value(idPunto)
                            true
                        } else {
                            false
                        }
                    }
                    mapaListo = true
                },
            )
        }
        onDispose {
            controlUbicacion.limpiar()
            controlador.estilo = null
            controlador.mapa = null
            vistaMapa.destruir() // idempotente junto con el ciclo de vida
        }
    }

    // Bug #1/#2: reaplica los márgenes cuando cambian las franjas de UI o la
    // orientación (la tarjeta puede variar de alto).
    LaunchedEffect(mapaListo, margenSuperiorPx, margenInferiorPx) {
        val mapa = controlador.mapa ?: return@LaunchedEffect
        aplicarMargenesControlesNativos(mapa, densidad, margenSuperiorPx, margenInferiorPx)
    }

    // Brecha #3 (TC-27): activa el punto azul solo con permiso vigente y sondea
    // en RAM si ya hay una posición para habilitar el botón. Sin permiso se
    // desactiva y la UI no promete seguimiento.
    LaunchedEffect(permisoUbicacionConcedido, mapaListo) {
        val mapa = controlador.mapa ?: return@LaunchedEffect
        val estilo = controlador.estilo ?: return@LaunchedEffect
        if (!mapaListo) return@LaunchedEffect
        if (!permisoUbicacionConcedido || !permisoSistemaConcedido(contexto)) {
            controlUbicacion.desactivar()
            hayUbicacionConocida = false
            return@LaunchedEffect
        }
        activarComponenteUbicacion(contexto, mapa, estilo, controlUbicacion)
        while (true) {
            hayUbicacionConocida = controlUbicacion.hayUbicacionConocida()
            delay(INTERVALO_CONSULTA_UBICACION_MS)
        }
    }

    // Actualización de los marcadores y colores sin recrear el mapa (RF-2).
    LaunchedEffect(puntos, puntosAdvertidos, atenuarPuntosAdvertidos) {
        controlador.coleccion =
            construirColeccion(
                puntos = puntos,
                puntosAdvertidos = puntosAdvertidos,
                atenuarPuntosAdvertidos = atenuarPuntosAdvertidos,
            )
        controlador.publicarPuntos()
    }

    Box(modifier = modifier) {
        AndroidView(
            modifier = Modifier.fillMaxSize(),
            factory = { vistaMapa.vista },
        )
        if (permisoUbicacionConcedido) {
            BotonMiUbicacion(
                habilitado = hayUbicacionConocida,
                alPulsar = { controlUbicacion.centrarEnUbicacionConocida() },
                modifier =
                    Modifier
                        .align(Alignment.BottomEnd)
                        .padding(
                            end = 16.dp,
                            bottom = margenInferiorControles + SEPARACION_BOTON_TARJETA_DP,
                        ),
            )
        }
    }
}

/**
 * Botón flotante "Mi ubicación" (fondo blanco, borde #D6DEE8, icono #245A81).
 * Si aún no hay una posición en RAM queda deshabilitado con un aviso
 * informativo; nunca solicita permisos por sí solo (RD-04, TC-27).
 */
@Composable
private fun BotonMiUbicacion(
    habilitado: Boolean,
    alPulsar: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val descripcionBoton = stringResource(R.string.mapa_mi_ubicacion_boton)
    val descripcionEspera = stringResource(R.string.mapa_mi_ubicacion_esperando)
    Column(
        modifier = modifier,
        horizontalAlignment = Alignment.End,
    ) {
        if (!habilitado) {
            Surface(
                color = Color.White.copy(alpha = 0.92f),
                shape = RoundedCornerShape(percent = 50),
                border = BorderStroke(1.dp, Color(0xFFD6DEE8)),
                modifier = Modifier.padding(bottom = 4.dp),
            ) {
                Text(
                    text = descripcionEspera,
                    style = MaterialTheme.typography.labelSmall,
                    color = Color(0xFF526173),
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                )
            }
        }
        Surface(
            onClick = alPulsar,
            enabled = habilitado,
            shape = CircleShape,
            color = Color.White.copy(alpha = if (habilitado) 1f else 0.75f),
            border = BorderStroke(1.dp, Color(0xFFD6DEE8)),
            shadowElevation = 2.dp,
        ) {
            Box(
                modifier = Modifier.size(TAMANO_BOTON_UBICACION_DP),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = IconoMiUbicacion,
                    // Descripción accesible desde cadenas_mapa.xml.
                    contentDescription = if (habilitado) descripcionBoton else descripcionEspera,
                    tint = Color(0xFF245A81).copy(alpha = if (habilitado) 1f else 0.45f),
                )
            }
        }
    }
}

/**
 * Mini mapa NO interactivo de un punto crítico (pantalla 04, RF-2): centrado
 * en el punto con zoom fijo, gestos deshabilitados y marcador de riesgo.
 * La atribución nativa de MapLibre permanece habilitada (REF-10/REF-11).
 */
@Composable
fun MiniMapaAlervi(
    latitud: Double,
    longitud: Double,
    modifier: Modifier = Modifier,
) {
    val contexto = LocalContext.current
    MapLibre.getInstance(contexto)

    val densidad = LocalDensity.current.density

    val vistaMapa =
        remember {
            VistaMapaCiclo(
                MapView(contexto).apply { onCreate(null) },
            )
        }

    RecordatorioCicloMapa(vistaMapa, propiedadClave = Unit)

    DisposableEffect(Unit) {
        vistaMapa.vista.getMapAsync { mapa ->
            // Mini mapa de solo lectura: todos los gestos deshabilitados;
            // la atribución se mantiene visible (REF-10 OSM + REF-11 CARTO).
            mapa.uiSettings.setAllGesturesEnabled(false)
            mapa.uiSettings.setAttributionEnabled(true)
            mapa.moveCamera(
                CameraUpdateFactory.newLatLngZoom(
                    LatLng(latitud, longitud),
                    ZOOM_MINI_MAPA,
                ),
            )
            mapa.setStyle(
                Style.Builder().fromUri(URL_ESTILO_POSITRON),
                Style.OnStyleLoaded { estilo ->
                    val fuente =
                        GeoJsonSource(
                            FUENTE_PUNTOS,
                            featurePunto(latitud, longitud, COLOR_RIESGO),
                        )
                    estilo.addSource(fuente)
                    estilo.addLayer(crearCapaPuntos(CAPA_PUNTOS, FUENTE_PUNTOS, densidad))
                },
            )
        }
        onDispose {
            vistaMapa.destruir() // idempotente junto con el ciclo de vida
        }
    }

    AndroidView(
        modifier = modifier,
        factory = { vistaMapa.vista },
    )
}
