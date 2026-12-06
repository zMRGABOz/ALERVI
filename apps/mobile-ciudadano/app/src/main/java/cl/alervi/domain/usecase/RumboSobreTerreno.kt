package cl.alervi.domain.usecase

import cl.alervi.domain.model.AlertCheckConstants
import kotlin.math.atan2
import kotlin.math.hypot

/**
 * Muestra posicional proyectada en UTM 18S mantenida exclusivamente en RAM
 * para calcular el rumbo sobre el terreno (ADR-006, RNF-S-8).
 */
data class MuestraPosicionUtm(
    val esteM: Double,
    val norteM: Double,
    val timestampMs: Long,
)

/**
 * Cálculo puro de rumbo sobre el terreno (course-over-ground) a partir de dos
 * posiciones consecutivas en UTM Huso 18S (0 = Norte, 90 = Este).
 */
object RumboSobreTerreno {
    /**
     * Retorna el azimut en grados `[0, 360)` desde [anterior] hacia [actual],
     * o `null` si el desplazamiento es menor a [AlertCheckConstants.MIN_DESPLAZAMIENTO_RUMBO_M]
     * o la antigüedad excede [AlertCheckConstants.MAX_ANTIGUEDAD_MS].
     */
    fun calcular(
        anterior: MuestraPosicionUtm,
        actual: MuestraPosicionUtm,
    ): Double? {
        val dtMs = actual.timestampMs - anterior.timestampMs
        if (dtMs <= 0L || dtMs > AlertCheckConstants.MAX_ANTIGUEDAD_MS) {
            return null
        }
        val deltaEste = actual.esteM - anterior.esteM
        val deltaNorte = actual.norteM - anterior.norteM
        if (hypot(deltaEste, deltaNorte) < AlertCheckConstants.MIN_DESPLAZAMIENTO_RUMBO_M) {
            return null
        }
        val grados = Math.toDegrees(atan2(deltaEste, deltaNorte))
        val normalizado = ((grados % 360.0) + 360.0) % 360.0
        return if (normalizado >= 360.0) 0.0 else normalizado
    }
}

/**
 * Selector de fuente de rumbo en RAM (sin persistencia ni logs, RNF-S-8).
 *
 * Mantiene una ventana acotada de muestras recientes (<= 5 s) únicamente en
 * memoria para poder derivar el rumbo sobre el terreno incluso a velocidades
 * urbanas moderadas (`1,38..4,9 m/s`) cuando el proveedor GNSS reporta baja
 * precisión angular (`bearingAccuracyDegrees > 15°`) o carece de bearing.
 */
class RastreadorRumboTerreno {
    private val historial = ArrayDeque<MuestraPosicionUtm>()

    fun resolverRumbo(
        longitud: Double,
        latitud: Double,
        timestampMs: Long,
        tieneRumbo: Boolean,
        rumboGrados: Double,
        tienePrecisionRumbo: Boolean,
        precisionRumboGrados: Float,
    ): Double? {
        val utm = ProyeccionUtm18S.proyectar(longitud, latitud)
        val actual = MuestraPosicionUtm(utm.este, utm.norte, timestampMs)

        // Si el reloj retrocedió respecto a la última muestra, reiniciar ventana en RAM.
        val ultima = historial.lastOrNull()
        if (ultima != null && timestampMs <= ultima.timestampMs) {
            historial.clear()
        }
        while (historial.isNotEmpty() &&
            timestampMs - historial.first().timestampMs > AlertCheckConstants.MAX_ANTIGUEDAD_MS
        ) {
            historial.removeFirst()
        }

        var rumboTerreno: Double? = null
        for (i in historial.indices.reversed()) {
            val candidato = RumboSobreTerreno.calcular(historial[i], actual)
            if (candidato != null) {
                rumboTerreno = candidato
                break
            }
        }

        historial.addLast(actual)
        while (historial.size > MAX_MUESTRAS_RAM) {
            historial.removeFirst()
        }

        val bearingConfiable =
            tieneRumbo &&
                (
                    !tienePrecisionRumbo ||
                        precisionRumboGrados <= AlertCheckConstants.MAX_ERROR_RUMBO_GRADOS
                )
        return if (bearingConfiable) rumboGrados else rumboTerreno
    }

    fun limpiar() {
        historial.clear()
    }

    private companion object {
        const val MAX_MUESTRAS_RAM = 10
    }
}
