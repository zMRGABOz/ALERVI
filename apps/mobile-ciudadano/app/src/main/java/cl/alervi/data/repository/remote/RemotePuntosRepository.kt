package cl.alervi.data.repository.remote

import cl.alervi.data.api.PublicoApi
import cl.alervi.data.local.CachePuntosPublicos
import cl.alervi.data.mapper.Mapeadores
import cl.alervi.data.repository.PuntosRepository
import cl.alervi.domain.model.DetallePuntoCritico
import cl.alervi.domain.model.PuntoCritico
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Implementación remota (flavor `local`): consume la API según `openapi.yaml`
 * (`RNF-C-3`, `RD-05`) siguiendo un enfoque *Local-First*:
 *
 * - `obtenerPuntosLocales`: lectura instantánea de caché/semilla sin red.
 * - `GET /api/v1/publico/riesgo`: GeoJSON → dominio; alimenta la caché `R-8`.
 * - Detalle (*Cache-First*): resuelve en 0 ms desde la caché/catálogo local si el
 *   punto existe; solo consulta `api.detalle(idPunto)` si no figura en caché.
 */
@Singleton
class RemotePuntosRepository
    @Inject
    constructor(
        private val api: PublicoApi,
        private val cache: CachePuntosPublicos,
    ) : PuntosRepository {
        @Volatile
        override var operandoDesdeCacheLocal: Boolean = false
            private set

        override suspend fun obtenerPuntosLocales(comuna: String?): List<PuntoCritico> =
            withContext(Dispatchers.IO) {
                cache
                    .cargar()
                    .filter { comuna == null || it.comuna.equals(comuna, ignoreCase = true) }
            }

        override suspend fun obtenerPuntos(
            comuna: String?,
            bbox: String?,
        ): Result<List<PuntoCritico>> =
            withContext(Dispatchers.IO) {
                val remoto =
                    runCatching {
                        val fc = api.puntos(comuna, bbox)
                        cache.guardar(fc)
                        Mapeadores.aPuntos(fc)
                    }
                if (remoto.isSuccess) {
                    operandoDesdeCacheLocal = false
                    remoto
                } else {
                    val locales =
                        cache
                            .cargar()
                            .filter { comuna == null || it.comuna.equals(comuna, ignoreCase = true) }
                    if (locales.isNotEmpty()) {
                        operandoDesdeCacheLocal = true
                        Result.success(locales)
                    } else {
                        operandoDesdeCacheLocal = false
                        remoto
                    }
                }
            }

        override suspend fun obtenerDetalle(idPunto: Int): Result<DetallePuntoCritico> =
            withContext(Dispatchers.IO) {
                runCatching<DetallePuntoCritico> {
                    val puntoEnCache = cache.cargar().firstOrNull { it.idPunto == idPunto }
                    if (puntoEnCache != null) {
                        return@runCatching Mapeadores.aDetalleRespaldo(puntoEnCache)
                    }
                    Mapeadores.aDetalle(api.detalle(idPunto))
                        ?: error("Respuesta con nivel_riesgo inválido")
                }
            }
    }
