package cl.alervi.data.repository

import cl.alervi.domain.model.DetallePuntoCritico
import cl.alervi.domain.model.PuntoCritico

/**
 * Repositorio de puntos críticos públicos (RF-2).
 *
 * Implementaciones inyectadas con Hilt según flavor:
 *  - `mock` : fixtures JSON locales que cumplen openapi.yaml (sin red).
 *  - `local`: `PublicoApi` contra http://10.0.2.2:8000.
 *
 * Distinción obligatoria para la UI (TC-06 vs TC-07, E1 §11.2):
 *  - lista vacía  → Result.success(emptyList())  ⇒ «sin puntos disponibles».
 *  - falla de red → Result.failure               ⇒ error + reintentar.
 */
interface PuntosRepository {
    /**
     * Obtiene la capa pública de puntos críticos (opcionalmente filtrada por
     * comuna y bbox "minLon,minLat,maxLon,maxLat", openapi.yaml).
     */
    suspend fun obtenerPuntos(
        comuna: String? = null,
        bbox: String? = null,
    ): Result<List<PuntoCritico>>

    /**
     * Carga inmediata del catálogo local (caché en memoria/disco o semilla
     * embebida) sin ejecutar peticiones HTTP, para renderizado inicial en 0 ms.
     */
    suspend fun obtenerPuntosLocales(comuna: String? = null): List<PuntoCritico> = emptyList()

    /**
     * Indica si la última carga de puntos proviene del catálogo local
     * (caché o semilla offline) debido a una falla o ausencia de red.
     */
    val operandoDesdeCacheLocal: Boolean
        get() = false

    /**
     * Detalle público extendido de un punto. En `local`, resuelve primero desde
     * la caché/catálogo sincronizado (`RESPALDO_LISTA`, 0 ms) y solo consulta
     * `GET /api/v1/publico/riesgo/{id_punto}` si el punto no está en caché.
     */
    suspend fun obtenerDetalle(idPunto: Int): Result<DetallePuntoCritico>
}
