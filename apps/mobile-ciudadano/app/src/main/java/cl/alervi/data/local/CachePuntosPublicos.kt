package cl.alervi.data.local

import cl.alervi.data.api.dto.GeoJsonFeatureCollectionDto
import cl.alervi.data.mapper.Mapeadores
import cl.alervi.domain.model.PuntoCritico
import cl.alervi.domain.usecase.GrillaEspacialPuntos
import java.io.File
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json

/**
 * Caché local de puntos críticos PÚBLICOS (R-8, E1 §12).
 *
 * Respaldo del modo degradado: la capa `GET /api/v1/publico/riesgo` se
 * descarga al iniciar con conexión y se conserva localmente para calcular
 * el TTC en el cliente si `POST /api/v1/alerts` no responde en 3 s.
 *
 * RNF-S-8: aquí SOLO se persisten datos públicos de los puntos (id, nombre,
 * nivel, coordenadas de PUNTOS). Ninguna coordenada del dispositivo se
 * escribe en archivos.
 *
 * La instancia la provee el módulo Hilt con `filesDir` de la app; el
 * constructor con directorio permite probarla en JVM.
 */
class CachePuntosPublicos(
    private val json: Json,
    directorioBase: File,
    private val proveedorSemilla: (() -> String?)? = null,
) {
    private val archivo = File(directorioBase, NOMBRE_ARCHIVO)
    private var memoria: List<PuntoCritico> = emptyList()
    private var grillaMemoria: GrillaEspacialPuntos? = null
    private val mutex = Mutex()

    /** Guarda la capa recibida (memoria + grilla UTM + archivo). */
    suspend fun guardar(fc: GeoJsonFeatureCollectionDto): Unit =
        mutex.withLock {
            val puntos = Mapeadores.aPuntos(fc)
            memoria = puntos
            grillaMemoria = if (puntos.isNotEmpty()) GrillaEspacialPuntos(puntos) else null
            withContext(Dispatchers.IO) {
                runCatching { archivo.parentFile?.mkdirs(); archivo.writeText(json.encodeToString(fc)) }
            }
        }

    /**
     * Devuelve la caché: memoria si existe; si no, el archivo persistido;
     * si tampoco existe archivo en disco, intenta cargar la semilla inicial
     * embebida en assets (modo offline permanente, ADR-004).
     */
    suspend fun cargar(): List<PuntoCritico> =
        mutex.withLock {
            if (memoria.isNotEmpty()) return@withLock memoria
            withContext(Dispatchers.IO) {
                val puntos = cargarDesdeDiscoOSemilla()
                memoria = puntos
                grillaMemoria = if (puntos.isNotEmpty()) GrillaEspacialPuntos(puntos) else null
                puntos
            }
        }

    /**
     * Devuelve la grilla espacial UTM 18S pre-calculada para el catálogo actual
     * ($\mathcal{O}(1)$ tras la primera indexación), o `null` si el catálogo está vacío.
     */
    suspend fun cargarGrilla(): GrillaEspacialPuntos? {
        cargar()
        return mutex.withLock { grillaMemoria }
    }

    private fun cargarDesdeDiscoOSemilla(): List<PuntoCritico> {
        val textoArchivo = runCatching { archivo.readText() }.getOrNull()
        if (textoArchivo != null) {
            val fc =
                runCatching { json.decodeFromString<GeoJsonFeatureCollectionDto>(textoArchivo) }
                    .getOrNull() ?: return emptyList()
            return Mapeadores.aPuntos(fc)
        }
        val textoSemilla =
            runCatching { proveedorSemilla?.invoke() }.getOrNull()
                ?: return emptyList()
        val fcSemilla =
            runCatching { json.decodeFromString<GeoJsonFeatureCollectionDto>(textoSemilla) }
                .getOrNull() ?: return emptyList()
        return Mapeadores.aPuntos(fcSemilla)
    }

    private companion object {
        const val NOMBRE_ARCHIVO = "cache_puntos_publicos.json"
    }
}
