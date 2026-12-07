package cl.alervi.data.repository.remote

import cl.alervi.data.api.AlertasApi
import cl.alervi.data.local.CachePuntosPublicos
import cl.alervi.data.local.PreferenciasAlertas
import cl.alervi.data.mapper.Mapeadores
import cl.alervi.data.repository.AlertasRepository
import cl.alervi.domain.model.AlertCheckConstants
import cl.alervi.domain.model.EvaluacionAlerta
import cl.alervi.domain.model.Telemetria
import cl.alervi.domain.model.UmbralAlertaSeveridad
import cl.alervi.domain.usecase.EvaluarProximidadUseCase
import javax.inject.Inject
import javax.inject.Singleton
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull

/**
 * Implementación *Local-First* (flavor `local`, ADR-004) de la evaluación de alertas (RF-8).
 *
 * - **Prioridad 1 (*Local-First*):** Si la caché local ([CachePuntosPublicos]) contiene el
 *   catálogo sincronizado o la semilla inicial, evalúa inmediatamente en memoria usando
 *   [EvaluarProximidadUseCase] sobre [ cl.alervi.domain.usecase.GrillaEspacialPuntos ]
 *   ($\mathcal{O}(k)$ en 9 celdas vecinas pre-proyectadas en UTM 18S, $< 1\text{ ms}$,
 *   0 bytes de red y 0 coordenadas GPS transmitidas por internet, fortaleciendo `RNF-S-8` y `R-8`).
 * - **Prioridad 2 (Respaldo remoto):** Solo si la caché local estuviese vacía, invoca
 *   `POST /api/v1/alerts` con timeout de 3 s (viajando las coordenadas exclusivamente en el body).
 */
@Singleton
class RemoteAlertasRepository
    @Inject
    constructor(
        private val api: AlertasApi,
        private val cache: CachePuntosPublicos,
        private val useCase: EvaluarProximidadUseCase,
        private val preferenciasAlertas: PreferenciasAlertas? = null,
    ) : AlertasRepository {
        override suspend fun evaluar(
            telemetria: Telemetria,
            puntosYaAdvertidos: Set<Int>,
            ahoraMs: Long,
        ): EvaluacionAlerta =
            withContext(Dispatchers.IO) {
                val umbral = preferenciasAlertas?.umbralActual() ?: UmbralAlertaSeveridad.CRITICO_Y_ALTO
                val grillaLocal = cache.cargarGrilla()
                if (grillaLocal != null) {
                    return@withContext useCase.evaluar(
                        telemetria = telemetria,
                        grilla = grillaLocal,
                        puntosYaAdvertidos = puntosYaAdvertidos,
                        ahoraMs = ahoraMs,
                        umbralSeveridad = umbral,
                    )
                }

                val remota =
                    withTimeoutOrNull(AlertCheckConstants.TIMEOUT_ALERTAS_MS) {
                        runCatching {
                            Mapeadores.aEvaluacion(
                                api.evaluar(Mapeadores.aAlertCheckRequest(telemetria, puntosYaAdvertidos)),
                            )
                        }
                    }
                when {
                    remota != null && remota.isSuccess -> remota.getOrThrow()
                    else ->
                        useCase.evaluar(
                            telemetria = telemetria,
                            puntos = emptyList(),
                            puntosYaAdvertidos = puntosYaAdvertidos,
                            ahoraMs = ahoraMs,
                            umbralSeveridad = umbral,
                        )
                }
            }
    }
