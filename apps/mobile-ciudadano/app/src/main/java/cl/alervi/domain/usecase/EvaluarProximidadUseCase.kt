package cl.alervi.domain.usecase

import cl.alervi.domain.model.AlertCheckConstants
import cl.alervi.domain.model.AlertaProximidad
import cl.alervi.domain.model.EvaluacionAlerta
import cl.alervi.domain.model.MotivoSupresion
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.PatronSonoro
import cl.alervi.domain.model.PuntoCritico
import cl.alervi.domain.model.Telemetria
import cl.alervi.domain.model.UmbralAlertaSeveridad
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.min
import kotlin.math.sin
import kotlin.math.tan

/**
 * Caso de uso PURO de evaluación de alertas de proximidad (RF-8).
 *
 * Reglas aplicadas (E1 §6 y bitácora ADR):
 * - **RB-13 (activación)**: ubicación válida (antigüedad ≤ 5 s y precisión
 *   ≤ 30 m), velocidad instantánea ≥ 1,38 m/s (≈ 5 km/h), trayectoria en
 *   dirección de acercamiento dentro del corredor lateral y TTC ≤ 12 s.
 * - **ADR-006 (corredor lateral de trayectoria)**: descompone el desplazamiento
 *   relativo en avance longitudinal ($d_\parallel$) y desvío perpendicular
 *   ($d_\perp$), exigiendo $d_\parallel > \varepsilon$ y
 *   $d_\perp \le \min(W_{\max}, W_0 + d_\parallel \tan \alpha)$ para suprimir
 *   falsas alarmas en calles paralelas o bocacalles oblicuas.
 * - **RB-14 (repetición y concurrencia)**: máximo 1 aviso por punto por
 *   sesión; entre varios elegibles se selecciona el de menor TTC y, ante
 *   empate, el de menor id_punto.
 * - **ADR-005 (filtrado pre-viaje de severidad)**: permite filtrar los
 *   candidatos elegibles según [UmbralAlertaSeveridad] configurado antes del
 *   recorrido (`RD-04`).
 *
 * Magnitudes en UTM 18S (RD-06, RNF-C-4): nunca grados tratados como metros.
 */
@Singleton
class EvaluarProximidadUseCase
    @Inject
    constructor() {

        private data class CandidatoProyectado(
            val punto: PuntoCritico,
            val este: Double,
            val norte: Double,
        )

        private data class Elegible(
            val punto: PuntoCritico,
            val distanciaM: Double,
            val ttcS: Double,
        )

        private companion object {
            /**
             * Avance mínimo (en metros) sobre la trayectoria para considerar que hay
             * acercamiento: por debajo de 1 mm se trata como avance nulo.
             */
            const val EPSILON_AVANCE_M: Double = 1e-3

            val TAN_ENSANCHE: Double = tan(Math.toRadians(AlertCheckConstants.CORREDOR_ENSANCHE_GRADOS))
        }

        /**
         * Evalúa la telemetría vigente contra la lista completa de puntos.
         */
        fun evaluar(
            telemetria: Telemetria,
            puntos: List<PuntoCritico>,
            puntosYaAdvertidos: Set<Int>,
            ahoraMs: Long,
            umbralSeveridad: UmbralAlertaSeveridad = UmbralAlertaSeveridad.TODOS,
        ): EvaluacionAlerta {
            validarTelemetria(telemetria, ahoraMs)?.let { return EvaluacionAlerta.Suprimida(it) }

            val puntosSeveridad = puntos.filter { umbralSeveridad.incluye(it.nivelRiesgo) }
            if (puntosSeveridad.isEmpty()) {
                return EvaluacionAlerta.Suprimida(MotivoSupresion.SIN_PUNTOS_EN_RANGO)
            }
            val noAdvertidos = puntosSeveridad.filter { it.idPunto !in puntosYaAdvertidos }
            if (noAdvertidos.isEmpty()) {
                return EvaluacionAlerta.Suprimida(MotivoSupresion.SUPRIMIDO_PUNTO_YA_ADVERTIDO)
            }

            val usuario = ProyeccionUtm18S.proyectar(telemetria.longitud, telemetria.latitud)
            val candidatos =
                noAdvertidos.asSequence().map { punto ->
                    val utm = ProyeccionUtm18S.proyectar(punto.longitud, punto.latitud)
                    CandidatoProyectado(punto, utm.este, utm.norte)
                }
            return evaluarSobreCandidatos(
                usuarioEste = usuario.este,
                usuarioNorte = usuario.norte,
                velocidadMps = telemetria.velocidadMps,
                rumboGrados = telemetria.rumboGrados!!,
                candidatos = candidatos,
            )
        }

        /**
         * Evalúa la telemetría vigente utilizando la poda geométrica de
         * [GrillaEspacialPuntos] ($\mathcal{O}(k)$ local en 9 celdas vecinas
         * pre-proyectadas en UTM 18S, invariante $\mathcal{O}(1)$ respecto al
         * tamaño del catálogo $N$, ADR-004).
         */
        fun evaluar(
            telemetria: Telemetria,
            grilla: GrillaEspacialPuntos,
            puntosYaAdvertidos: Set<Int>,
            ahoraMs: Long,
            umbralSeveridad: UmbralAlertaSeveridad = UmbralAlertaSeveridad.TODOS,
        ): EvaluacionAlerta {
            validarTelemetria(telemetria, ahoraMs)?.let { return EvaluacionAlerta.Suprimida(it) }

            if (grilla.totalPuntos == 0) {
                return EvaluacionAlerta.Suprimida(MotivoSupresion.SIN_PUNTOS_EN_RANGO)
            }

            val usuario = ProyeccionUtm18S.proyectar(telemetria.longitud, telemetria.latitud)
            val candidatosCelda =
                grilla
                    .candidatosVecinos(usuario.este, usuario.norte)
                    .filter { umbralSeveridad.incluye(it.punto.nivelRiesgo) }
            if (candidatosCelda.isEmpty()) {
                return EvaluacionAlerta.Suprimida(MotivoSupresion.SUPRIMIDO_TTC_MAYOR_12S)
            }

            val noAdvertidos = candidatosCelda.filter { it.punto.idPunto !in puntosYaAdvertidos }
            if (noAdvertidos.isEmpty()) {
                return EvaluacionAlerta.Suprimida(MotivoSupresion.SUPRIMIDO_PUNTO_YA_ADVERTIDO)
            }

            val candidatos =
                noAdvertidos.asSequence().map { punto ->
                    CandidatoProyectado(punto.punto, punto.este, punto.norte)
                }
            return evaluarSobreCandidatos(
                usuarioEste = usuario.este,
                usuarioNorte = usuario.norte,
                velocidadMps = telemetria.velocidadMps,
                rumboGrados = telemetria.rumboGrados!!,
                candidatos = candidatos,
            )
        }

        private fun validarTelemetria(
            telemetria: Telemetria,
            ahoraMs: Long,
        ): MotivoSupresion? {
            val antiguedadMs = ahoraMs - telemetria.timestampMs
            if (antiguedadMs > AlertCheckConstants.MAX_ANTIGUEDAD_MS) {
                return MotivoSupresion.TELEMETRIA_OBSOLETA
            }
            val precision = telemetria.precisionM
            if (precision == null || precision > AlertCheckConstants.MAX_PRECISION_M) {
                return MotivoSupresion.BAJA_PRECISION_GPS
            }
            if (telemetria.velocidadMps < AlertCheckConstants.MIN_VELOCIDAD_MPS) {
                return MotivoSupresion.SUPRIMIDO_VELOCIDAD_BAJA
            }
            if (telemetria.rumboGrados == null) {
                return MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE
            }
            return null
        }

        private fun evaluarSobreCandidatos(
            usuarioEste: Double,
            usuarioNorte: Double,
            velocidadMps: Double,
            rumboGrados: Double,
            candidatos: Sequence<CandidatoProyectado>,
        ): EvaluacionAlerta {
            val rumboRad = Math.toRadians(rumboGrados)
            // Vector unitario de movimiento: x = Este, y = Norte (0 = Norte, 90 = Este).
            val ux = sin(rumboRad)
            val uy = cos(rumboRad)

            var enCorredorDeAcercamiento = 0
            val convergentes = mutableListOf<Elegible>()
            for (candidato in candidatos) {
                val relX = candidato.este - usuarioEste
                val relY = candidato.norte - usuarioNorte

                // Descomposición ortogonal respecto al rumbo (ADR-006 / SAE J2945/1):
                // avance longitudinal (along-track) y desvío lateral (cross-track).
                val avanceLongitudinalM = ux * relX + uy * relY
                if (avanceLongitudinalM <= EPSILON_AVANCE_M) continue

                val desvioLateralM = abs(ux * relY - uy * relX)
                val semianchoCorredorM =
                    min(
                        AlertCheckConstants.CORREDOR_SEMIANCHO_MAX_M,
                        AlertCheckConstants.CORREDOR_SEMIANCHO_BASE_M +
                            avanceLongitudinalM * TAN_ENSANCHE,
                    )
                if (desvioLateralM > semianchoCorredorM) continue

                enCorredorDeAcercamiento++
                // TTC con distancia euclidiana completa (no solo proyección longitudinal).
                val distancia = hypot(relX, relY)
                val ttc = distancia / velocidadMps
                if (ttc > AlertCheckConstants.MAX_TTC_S) continue
                convergentes += Elegible(candidato.punto, distancia, ttc)
            }

            if (convergentes.isEmpty()) {
                val motivo =
                    if (enCorredorDeAcercamiento > 0) {
                        MotivoSupresion.SUPRIMIDO_TTC_MAYOR_12S
                    } else {
                        MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE
                    }
                return EvaluacionAlerta.Suprimida(motivo)
            }

            // --- RB-14: menor TTC; empate -> menor id_punto --------------------
            val elegido =
                convergentes
                    .sortedWith(
                        compareBy<Elegible> { it.ttcS }.thenBy { it.punto.idPunto },
                    ).first()

            return EvaluacionAlerta.ConAlerta(
                alerta = elegido.punto.comoAlerta(elegido.distanciaM, elegido.ttcS),
                calculadaEnCliente = true,
            )
        }

        private fun PuntoCritico.comoAlerta(
            distanciaM: Double,
            ttcS: Double,
        ): AlertaProximidad {
            val distanciaRedondeada = (distanciaM / 10.0).toInt() * 10
            val patron =
                when (nivelRiesgo) {
                    NivelRiesgo.CRITICO -> PatronSonoro.BEEP_URGENTE
                    NivelRiesgo.ALTO -> PatronSonoro.BEEP_PRECAUCION
                    else -> PatronSonoro.TONO_CORTO
                }
            return AlertaProximidad(
                idPunto = idPunto,
                nombreInterseccion = nombreInterseccion,
                nivelRiesgo = nivelRiesgo,
                distanciaM = distanciaM,
                ttcSegundos = ttcS,
                mensajeVisual = "⚠️ Zona de riesgo a $distanciaRedondeada m: $nombreInterseccion",
                patronSonoro = patron,
                instruccionSeguridad = "Reduzca la velocidad y preste atención al cruce",
            )
        }
    }
