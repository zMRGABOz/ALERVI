package cl.alervi.domain.model

/**
 * Constantes cinemáticas de RB-13 (E1 §6), del corredor lateral (ADR-006)
 * y del fallback local R-8 (E1 §12).
 */
object AlertCheckConstants {
    /** RB-13: antigüedad máxima de la ubicación (5 s). */
    const val MAX_ANTIGUEDAD_MS: Long = 5_000L

    /** RB-13: precisión horizontal máxima (30 m). */
    const val MAX_PRECISION_M: Double = 30.0

    /** RB-13: velocidad instantánea mínima (1,38 m/s ≈ 5 km/h). */
    const val MIN_VELOCIDAD_MPS: Double = 1.38

    /** RB-13: tiempo estimado de arribo máximo (12 s). */
    const val MAX_TTC_S: Double = 12.0

    /** R-8: timeout del cliente para `POST /api/v1/alerts` (3 s) antes del cálculo local. */
    const val TIMEOUT_ALERTAS_MS: Long = 3_000L

    /** ADR-006: semiancho base del corredor lateral en metros (calzada + error GNSS urbano). */
    const val CORREDOR_SEMIANCHO_BASE_M: Double = 20.0

    /** ADR-006: ángulo de ensanche progresivo del corredor en grados. */
    const val CORREDOR_ENSANCHE_GRADOS: Double = 10.0

    /** ADR-006: semiancho máximo acotado del corredor en metros (< mitad de separación entre paralelas). */
    const val CORREDOR_SEMIANCHO_MAX_M: Double = 45.0

    /** ADR-006: desplazamiento mínimo en metros para estimar rumbo sobre el terreno. */
    const val MIN_DESPLAZAMIENTO_RUMBO_M: Double = 5.0

    /** ADR-006: incertidumbre angular máxima aceptada del bearing del dispositivo (grados). */
    const val MAX_ERROR_RUMBO_GRADOS: Float = 15.0f
}
