package cl.alervi.data.repository.remote

import cl.alervi.data.api.PublicoApi
import cl.alervi.data.local.CachePuntosPublicos
import cl.alervi.data.mapper.Mapeadores
import cl.alervi.data.repository.PuntosRepository
import cl.alervi.domain.model.DetallePuntoCritico
import cl.alervi.domain.model.PuntoCritico
import javax.inject.Inject
import javax.inject.Singleton
import retrofit2.HttpException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * Implementación remota (flavor `local`): consume la API en
 * http://10.0.2.2:8000 según openapi.yaml (RNF-C-3, RD-05).
 *
 * - `GET /api/v1/publico/riesgo`: GeoJSON → dominio; alimenta la caché R-8.
 * - Detalle: si el endpoint responde 404 (stub ausente en `develop`),
 *   respaldo temporal con las `properties` de la lista (informado).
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
                    try {
                        Mapeadores.aDetalle(api.detalle(idPunto))
                            ?: error("Respuesta con nivel_riesgo inválido")
                    } catch (e: Exception) {
                        if (e is HttpException && e.code() != 404 && e.code() < 500) {
                            throw e
                        }
                        // Respaldo con properties de la caché local ante 404 o caída de red.
                        val punto =
                            cache.cargar().firstOrNull { it.idPunto == idPunto }
                                ?: throw e
                        Mapeadores.aDetalleRespaldo(punto)
                    }
                }
            }
    }
