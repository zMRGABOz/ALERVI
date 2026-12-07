package cl.alervi.domain.usecase

import cl.alervi.domain.model.PuntoCritico
import kotlin.math.floor

/**
 * Índice espacial en memoria basado en una grilla uniforme sobre coordenadas
 * métricas **UTM Huso 18S (EPSG:32718)** para poda geométrica de candidatos
 * en la evaluación *Local-First* de alertas de proximidad (ADR-004, RF-8, RD-06).
 *
 * ### Fundamentación matemática y complejidad:
 * - **Indexación inicial ($\mathcal{O}(N)$ una sola vez al cargar el catálogo):**
 *   Proyecta cada [PuntoCritico] de WGS 84 a UTM 18S con la serie de Krüger de
 *   6 términos ([ProyeccionUtm18S]) e inserta el punto pre-proyectado en su celda
 *   cuadrada de lado $L = 250\text{ m}$:
 *   $$\text{celda}(E, N) = \left(\left\lfloor \frac{E}{L} \right\rfloor, \; \left\lfloor \frac{N}{L} \right\rfloor\right)$$
 * - **Consulta en ruta ($\mathcal{O}(k)$ local, invariante $\mathcal{O}(1)$ respecto a $N$):**
 *   Dado el vehículo proyectado en $(E_u, N_u)$, inspecciona exactamente las
 *   **9 celdas vecinas** $(\Delta i \in \{-1, 0, 1\}, \Delta j \in \{-1, 0, 1\})$.
 *   Como el tamaño de celda es $L = 250\text{ m}$, la unión de las 9 celdas
 *   ($750\text{ m} \times 750\text{ m}$) cubre garantizadamente una distancia
 *   mínima de $250\text{ m}$ en cualquier dirección desde el vehículo, lo que
 *   contiene el horizonte cinemático máximo de `RB-13` ($\text{TTC} \le 12\text{ s}$)
 *   para velocidades urbanas y periurbanas de hasta $20,83\text{ m/s}$ ($75\text{ km/h}$).
 *   Además, devuelve las coordenadas UTM ya pre-calculadas, evitando ejecutar
 *   la serie de Krüger sobre los puntos estáticos en cada muestra GPS.
 */
class GrillaEspacialPuntos(
    puntos: List<PuntoCritico>,
    val tamanoCeldaM: Double = TAMANO_CELDA_POR_DEFECTO_M,
) {
    init {
        require(tamanoCeldaM > 0.0) { "El tamaño de celda debe ser positivo" }
    }

    /** Punto crítico con sus coordenadas métricas UTM 18S pre-calculadas. */
    data class PuntoProyectado(
        val punto: PuntoCritico,
        val este: Double,
        val norte: Double,
    )

    private data class ClaveCelda(
        val indiceEste: Int,
        val indiceNorte: Int,
    )

    private val celdas: Map<ClaveCelda, List<PuntoProyectado>>

    /** Cantidad total de puntos indexados ($N$). */
    val totalPuntos: Int = puntos.size

    /** Cantidad de celdas ocupadas en la tabla hash. */
    val totalCeldasOcupadas: Int

    init {
        val mapa = HashMap<ClaveCelda, MutableList<PuntoProyectado>>()
        for (p in puntos) {
            val utm = ProyeccionUtm18S.proyectar(p.longitud, p.latitud)
            val clave = claveDe(utm.este, utm.norte)
            mapa.getOrPut(clave) { ArrayList() }.add(
                PuntoProyectado(
                    punto = p,
                    este = utm.este,
                    norte = utm.norte,
                ),
            )
        }
        celdas = mapa
        totalCeldasOcupadas = mapa.size
    }

    /**
     * Recupera los puntos candidatos dentro de las 9 celdas adyacentes
     * a la posición UTM $(E_u, N_u)$ del conductor.
     */
    fun candidatosVecinos(
        esteUsuario: Double,
        norteUsuario: Double,
    ): List<PuntoProyectado> {
        if (celdas.isEmpty()) return emptyList()
        val centro = claveDe(esteUsuario, norteUsuario)
        val resultado = ArrayList<PuntoProyectado>(24)
        for (di in -1..1) {
            for (dj in -1..1) {
                val lista = celdas[ClaveCelda(centro.indiceEste + di, centro.indiceNorte + dj)]
                if (lista != null) {
                    resultado.addAll(lista)
                }
            }
        }
        return resultado
    }

    private fun claveDe(este: Double, norte: Double): ClaveCelda =
        ClaveCelda(
            indiceEste = floor(este / tamanoCeldaM).toInt(),
            indiceNorte = floor(norte / tamanoCeldaM).toInt(),
        )

    companion object {
        /** Lado de celda en metros ($250\text{ m} \ge 12\text{ s} \times 20,83\text{ m/s}$). */
        const val TAMANO_CELDA_POR_DEFECTO_M: Double = 250.0
    }
}
