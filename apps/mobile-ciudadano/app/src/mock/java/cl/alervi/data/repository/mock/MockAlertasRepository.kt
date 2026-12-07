package cl.alervi.data.repository.mock

import cl.alervi.data.local.PreferenciasAlertas
import cl.alervi.data.repository.AlertasRepository
import cl.alervi.domain.model.EvaluacionAlerta
import cl.alervi.domain.model.Telemetria
import cl.alervi.domain.model.UmbralAlertaSeveridad
import cl.alervi.domain.usecase.EvaluarProximidadUseCase
import cl.alervi.domain.usecase.GrillaEspacialPuntos
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Repositorio de alertas del flavor `mock` (RD-01: sin red).
 *
 * Evalúa la telemetría con el MISMO caso de uso puro RB-13/RB-14 y
 * [GrillaEspacialPuntos] que usa la arquitectura *Local-First* del flavor `local`.
 */
@Singleton
class MockAlertasRepository
    @Inject
    constructor(
        private val puntos: MockPuntosRepository,
        private val useCase: EvaluarProximidadUseCase,
        private val preferenciasAlertas: PreferenciasAlertas? = null,
    ) : AlertasRepository {
        @Volatile
        private var grillaCache: GrillaEspacialPuntos? = null

        override suspend fun evaluar(
            telemetria: Telemetria,
            puntosYaAdvertidos: Set<Int>,
            ahoraMs: Long,
        ): EvaluacionAlerta {
            val umbral = preferenciasAlertas?.umbralActual() ?: UmbralAlertaSeveridad.CRITICO_Y_ALTO
            val grilla =
                grillaCache ?: run {
                    val candidatos = puntos.obtenerPuntos().getOrDefault(emptyList())
                    if (candidatos.isNotEmpty()) {
                        GrillaEspacialPuntos(candidatos).also { grillaCache = it }
                    } else {
                        null
                    }
                }
            return if (grilla != null) {
                useCase.evaluar(telemetria, grilla, puntosYaAdvertidos, ahoraMs, umbral)
            } else {
                useCase.evaluar(telemetria, emptyList(), puntosYaAdvertidos, ahoraMs, umbral)
            }
        }
    }
