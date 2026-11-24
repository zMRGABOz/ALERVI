package cl.alervi.domain.model

/**
 * Umbral de severidad para el filtrado pre-viaje de alertas de proximidad
 * durante la conducción (ADR-005, RD-04, RNF-U-4, RB-6).
 *
 * Permite mitigar la fatiga acústica en zonas con alta densidad de puntos
 * históricos (p. ej., 2.671 puntos en Concepción), manteniendo como valor
 * por defecto las intersecciones de prioridad alta y crítica.
 *
 * Por `RD-04`, este umbral se ajusta exclusivamente antes de iniciar el
 * recorrido en la pantalla de Configuración.
 */
enum class UmbralAlertaSeveridad {
    /** Emite avisos para puntos de riesgo CRITICO y ALTO (valor por defecto recomendado). */
    CRITICO_Y_ALTO,

    /** Emite avisos únicamente para puntos de riesgo CRITICO. */
    SOLO_CRITICO,

    /** Emite avisos para todos los niveles de riesgo (CRITICO, ALTO, MEDIO y BAJO). */
    TODOS,
    ;

    /** Determina si un punto con el [nivel] dado es elegible para emitir aviso sonoro/visual. */
    fun incluye(nivel: NivelRiesgo): Boolean =
        when (this) {
            CRITICO_Y_ALTO -> nivel == NivelRiesgo.CRITICO || nivel == NivelRiesgo.ALTO
            SOLO_CRITICO -> nivel == NivelRiesgo.CRITICO
            TODOS -> true
        }

    companion object {
        /** Convierte la clave persistida en DataStore al enum vigente (por defecto [CRITICO_Y_ALTO]). */
        fun desdeClave(clave: String?): UmbralAlertaSeveridad =
            entries.firstOrNull { it.name == clave } ?: CRITICO_Y_ALTO
    }
}
