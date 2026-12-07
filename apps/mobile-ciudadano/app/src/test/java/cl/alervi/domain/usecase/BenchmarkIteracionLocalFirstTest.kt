package cl.alervi.domain.usecase

import cl.alervi.data.api.dto.GeoJsonFeatureCollectionDto
import cl.alervi.data.mapper.Mapeadores
import cl.alervi.domain.model.EvaluacionAlerta
import cl.alervi.domain.model.PuntoCritico
import cl.alervi.domain.model.Telemetria
import cl.alervi.domain.model.UmbralAlertaSeveridad
import java.io.File
import java.util.Locale
import kotlin.random.Random
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Suite de Benchmark Comparativo (`Test VS` y Prueba de Invarianza $\mathcal{O}(1)$
 * en función de $N$) para respaldar con evidencia cuantitativa reproducible las
 * Iteraciones de Diseño `ADR-004` y `ADR-005` en el Informe Final E4 y Defensa E5.
 *
 * - **Experimento 1 (`Test VS` sobre 1.000 muestras GPS en Concepción, $N = 2.671$):**
 *   Contrasta (A) Arquitectura Inicial *Network-in-the-Loop*, (B) Evaluación Local Lineal
 *   $\mathcal{O}(N)$ con reproyección Krüger en cada muestra, y (C) Evaluación *Local-First*
 *   con `GrillaEspacialPuntos` ($\mathcal{O}(k)$ en 9 celdas vecinas pre-proyectadas en UTM 18S)
 *   + Filtro de Severidad Pre-Viaje (`CRITICO_Y_ALTO`).
 * - **Experimento 2 (Invarianza $\mathcal{O}(1)$ respecto al crecimiento territorial $N$):**
 *   Escala el catálogo de $1\times$ ($2.671$ puntos) a $5\times$ ($13.355$), $10\times$ ($26.710$)
 *   y $20\times$ ($53.420$ puntos) en cuadrantes externos a Concepción, demostrando que
 *   en `GrillaEspacialPuntos` la cantidad de candidatos evaluados $k$ es exactamente
 *   idéntica ($k_{1\times} == k_{20\times}$) y la latencia $p95$ permanece invariante,
 *   mientras que en el barrido lineal $\mathcal{O}(N)$ las operaciones y el tiempo crecen ~20 veces.
 */
class BenchmarkIteracionLocalFirstTest {

    private val json = Json { ignoreUnknownKeys = true }
    private val useCase = EvaluarProximidadUseCase()
    private val ahoraMs = 1_772_000_000_000L

    private fun cargarCatalogoConcepcion(): List<PuntoCritico> {
        val candidatosRuta =
            listOf(
                File("src/main/assets/fixtures/puntos_criticos_publicos.json"),
                File("app/src/main/assets/fixtures/puntos_criticos_publicos.json"),
                File("apps/mobile-ciudadano/app/src/main/assets/fixtures/puntos_criticos_publicos.json"),
            )
        val archivo =
            candidatosRuta.firstOrNull { it.exists() }
                ?: error("No se encontro el catalogo semilla puntos_criticos_publicos.json")
        val fc = json.decodeFromString<GeoJsonFeatureCollectionDto>(archivo.readText())
        return Mapeadores.aPuntos(fc)
    }

    /**
     * Genera 1.000 muestras GPS deterministas recorriendo arterias urbanas de Concepción
     * entre 50 y 60 km/h ($13,89\text{–}16,67\text{ m/s}$).
     */
    private fun generarRutaConcepcion(
        puntos: List<PuntoCritico>,
        cantidadMuestras: Int = 1_000,
    ): List<Telemetria> {
        val rng = Random(202608101L)
        val mPorGradoLon = 89_080.0
        val mPorGradoLat = 111_320.0
        return List(cantidadMuestras) { idx ->
            val pRef = puntos[(idx * 7) % puntos.size]
            val rumboDeg = (idx * 37 % 360).toDouble()
            val rumboRad = Math.toRadians(rumboDeg)
            val distanciaAtrasM = 40.0 + rng.nextDouble() * 140.0 // 40..180 m antes del punto
            val desvioLateralM = (rng.nextDouble() - 0.5) * 16.0
            val dx = -distanciaAtrasM * kotlin.math.sin(rumboRad) + desvioLateralM * kotlin.math.cos(rumboRad)
            val dy = -distanciaAtrasM * kotlin.math.cos(rumboRad) - desvioLateralM * kotlin.math.sin(rumboRad)
            val velMps = 13.889 + (idx % 10) * 0.308 // 50..60 km/h
            Telemetria(
                idSesion = "benchmark-e4-sesion",
                latitud = pRef.latitud + dy / mPorGradoLat,
                longitud = pRef.longitud + dx / mPorGradoLon,
                velocidadMps = velMps,
                rumboGrados = rumboDeg,
                precisionM = 6.0,
                timestampMs = ahoraMs - 500L,
            )
        }
    }

    private fun percentilUs(tiemposNs: LongArray, p: Double): Double {
        val ordenados = tiemposNs.sortedArray()
        val idx = ((ordenados.size - 1) * p).toInt().coerceIn(0, ordenados.size - 1)
        return ordenados[idx] / 1_000.0
    }

    @Test
    fun `Experimento 1 (Test VS) y Experimento 2 (Invarianza O(1) de 1x a 20x)`() {
        val puntosConcepcion = cargarCatalogoConcepcion()
        assertEquals("El catalogo real de Concepcion debe tener 2.671 puntos", 2_671, puntosConcepcion.size)

        val muestras = generarRutaConcepcion(puntosConcepcion, cantidadMuestras = 1_000)
        val grilla1x = GrillaEspacialPuntos(puntosConcepcion)

        // Calentamiento JIT (warm-up) para estabilizar mediciones en HotSpot JVM
        repeat(2) {
            for (i in 0 until 200) {
                useCase.evaluar(muestras[i], puntosConcepcion, emptySet(), ahoraMs, UmbralAlertaSeveridad.TODOS)
                useCase.evaluar(muestras[i], grilla1x, emptySet(), ahoraMs, UmbralAlertaSeveridad.TODOS)
            }
        }

        // =========================================================================
        // EXPERIMENTO 1: Comparativa de Arquitecturas + Equivalencia Matemática
        // =========================================================================
        val tiemposLinealNs = LongArray(muestras.size)
        val tiemposGrillaTodosNs = LongArray(muestras.size)
        val tiemposGrillaCriticoAltoNs = LongArray(muestras.size)

        var alertasLinealTodos = 0
        var alertasGrillaTodos = 0
        var alertasGrillaCriticoAlto = 0
        var alertasGrillaSoloCritico = 0
        var sumaCandidatosVecindad1x = 0L

        for (i in muestras.indices) {
            val t = muestras[i]
            val utmU = ProyeccionUtm18S.proyectar(t.longitud, t.latitud)
            sumaCandidatosVecindad1x += grilla1x.candidatosVecinos(utmU.este, utmU.norte).size

            val t0L = System.nanoTime()
            val rLineal = useCase.evaluar(t, puntosConcepcion, emptySet(), ahoraMs, UmbralAlertaSeveridad.TODOS)
            tiemposLinealNs[i] = System.nanoTime() - t0L

            val t0G = System.nanoTime()
            val rGrilla = useCase.evaluar(t, grilla1x, emptySet(), ahoraMs, UmbralAlertaSeveridad.TODOS)
            tiemposGrillaTodosNs[i] = System.nanoTime() - t0G

            val t0CA = System.nanoTime()
            val rCriticoAlto = useCase.evaluar(t, grilla1x, emptySet(), ahoraMs, UmbralAlertaSeveridad.CRITICO_Y_ALTO)
            tiemposGrillaCriticoAltoNs[i] = System.nanoTime() - t0CA

            val rSoloCritico = useCase.evaluar(t, grilla1x, emptySet(), ahoraMs, UmbralAlertaSeveridad.SOLO_CRITICO)

            if (rLineal is EvaluacionAlerta.ConAlerta) alertasLinealTodos++
            if (rGrilla is EvaluacionAlerta.ConAlerta) alertasGrillaTodos++
            if (rCriticoAlto is EvaluacionAlerta.ConAlerta) alertasGrillaCriticoAlto++
            if (rSoloCritico is EvaluacionAlerta.ConAlerta) alertasGrillaSoloCritico++

            // Aserción 1: Equivalencia matemática exacta del 100 % entre Lineal O(N) y Grilla O(k)
            assertEquals("Muestra $i debe coincidir tipo de evaluacion", rLineal::class, rGrilla::class)
            if (rLineal is EvaluacionAlerta.ConAlerta && rGrilla is EvaluacionAlerta.ConAlerta) {
                assertEquals("Muestra $i id_punto identico", rLineal.alerta.idPunto, rGrilla.alerta.idPunto)
                assertEquals("Muestra $i distancia_m identica", rLineal.alerta.distanciaM, rGrilla.alerta.distanciaM, 1e-9)
                assertEquals("Muestra $i ttc_segundos identico", rLineal.alerta.ttcSegundos, rGrilla.alerta.ttcSegundos, 1e-9)
            } else if (rLineal is EvaluacionAlerta.Suprimida && rGrilla is EvaluacionAlerta.Suprimida) {
                assertEquals("Muestra $i motivo supresion identico", rLineal.motivo, rGrilla.motivo)
            }
        }

        val promedioK1x = sumaCandidatosVecindad1x.toDouble() / muestras.size
        val linealP50Us = percentilUs(tiemposLinealNs, 0.50)
        val linealP95Us = percentilUs(tiemposLinealNs, 0.95)
        val linealP99Us = percentilUs(tiemposLinealNs, 0.99)

        val grillaP50Us = percentilUs(tiemposGrillaTodosNs, 0.50)
        val grillaP95Us = percentilUs(tiemposGrillaTodosNs, 0.95)
        val grillaP99Us = percentilUs(tiemposGrillaTodosNs, 0.99)

        val grillaCaP50Us = percentilUs(tiemposGrillaCriticoAltoNs, 0.50)
        val grillaCaP95Us = percentilUs(tiemposGrillaCriticoAltoNs, 0.95)
        val grillaCaP99Us = percentilUs(tiemposGrillaCriticoAltoNs, 0.99)

        assertTrue("El barrido con grilla debe ser mas rapido que el barrido lineal", grillaP95Us < linealP95Us)
        assertTrue("El filtro CRITICO_Y_ALTO debe reducir la fatiga de alertas", alertasGrillaCriticoAlto < alertasGrillaTodos)

        // =========================================================================
        // EXPERIMENTO 2: Prueba Empírica de Invarianza O(1) en función de N (1x..20x)
        // =========================================================================
        val escalas = listOf(1, 5, 10, 20)
        data class ResultadoEscala(
            val factor: Int,
            val totalN: Int,
            val candidatosPromedioGrilla: Double,
            val sumaCandidatosGrilla: Long,
            val grillaP50Us: Double,
            val grillaP95Us: Double,
            val linealP50Us: Double,
            val linealP95Us: Double,
        )

        val resultadosEscala = mutableListOf<ResultadoEscala>()
        for (factor in escalas) {
            val catalogoEscalado = escalarCatalogoTerritorial(puntosConcepcion, factor)
            val grillaEscalada = GrillaEspacialPuntos(catalogoEscalado)

            val tGrilla = LongArray(muestras.size)
            val tLineal = LongArray(muestras.size)
            var sumaK = 0L

            for (i in muestras.indices) {
                val m = muestras[i]
                val utmU = ProyeccionUtm18S.proyectar(m.longitud, m.latitud)
                sumaK += grillaEscalada.candidatosVecinos(utmU.este, utmU.norte).size

                val t0G = System.nanoTime()
                useCase.evaluar(m, grillaEscalada, emptySet(), ahoraMs, UmbralAlertaSeveridad.CRITICO_Y_ALTO)
                tGrilla[i] = System.nanoTime() - t0G

                val t0L = System.nanoTime()
                useCase.evaluar(m, catalogoEscalado, emptySet(), ahoraMs, UmbralAlertaSeveridad.CRITICO_Y_ALTO)
                tLineal[i] = System.nanoTime() - t0L
            }

            resultadosEscala +=
                ResultadoEscala(
                    factor = factor,
                    totalN = catalogoEscalado.size,
                    candidatosPromedioGrilla = sumaK.toDouble() / muestras.size,
                    sumaCandidatosGrilla = sumaK,
                    grillaP50Us = percentilUs(tGrilla, 0.50),
                    grillaP95Us = percentilUs(tGrilla, 0.95),
                    linealP50Us = percentilUs(tLineal, 0.50),
                    linealP95Us = percentilUs(tLineal, 0.95),
                )
        }

        val r1x = resultadosEscala.first { it.factor == 1 }
        val r20x = resultadosEscala.first { it.factor == 20 }

        // Aserción 2: Invarianza exacta de candidatos k (k_1x == k_20x) al escalar N de 2.671 a 53.420
        assertEquals(
            "O(1) respecto a N: el numero de candidatos k en la vecindad local debe ser exactamente igual en 1x y 20x",
            r1x.sumaCandidatosGrilla,
            r20x.sumaCandidatosGrilla,
        )
        assertTrue(
            "En el barrido lineal O(N) el tiempo p50 debe crecer drasticamente en 20x",
            r20x.linealP50Us > r1x.linealP50Us * 8.0,
        )

        val reporte =
            buildString {
                appendLine("================================================================================")
                appendLine("BENCHMARK E4/E5 - ITERACIONES ADR-004 (LOCAL-FIRST + GRILLA UTM) Y ADR-005")
                appendLine("================================================================================")
                appendLine(
                    String.format(
                        Locale.US,
                        "Catalogo Concepcion: N = %d puntos | Celdas UTM (250m) ocupadas: %d | Muestras: %d",
                        puntosConcepcion.size,
                        grilla1x.totalCeldasOcupadas,
                        muestras.size,
                    ),
                )
                appendLine("--------------------------------------------------------------------------------")
                appendLine("EXPERIMENTO 1: COMPARATIVA DE ARQUITECTURAS (N = 2.671, 1.000 muestras GPS)")
                appendLine(
                    String.format(
                        Locale.US,
                        "  A) Network-in-the-Loop (Locust E3): p50=310000.0 us (310 ms) | p95=410000.0 us (410 ms) | p99=790000.0 us (790 ms) | Avance ciego timeout 3s @60km/h = 50.0 m | 3600 req/h",
                    ),
                )
                appendLine(
                    String.format(
                        Locale.US,
                        "  B) Local Lineal O(N) (2.671 proyecciones Kruger/muestra): p50=%.2f us | p95=%.2f us | p99=%.2f us | Candidatos/muestra=2671.0 | Alertas TODOS=%d",
                        linealP50Us,
                        linealP95Us,
                        linealP99Us,
                        alertasLinealTodos,
                    ),
                )
                appendLine(
                    String.format(
                        Locale.US,
                        "  C1) Local-First + Grilla UTM O(k) [TODOS]: p50=%.2f us | p95=%.2f us | p99=%.2f us | Candidatos k promedio=%.2f | Alertas=%d | Equivalencia=100%%",
                        grillaP50Us,
                        grillaP95Us,
                        grillaP99Us,
                        promedioK1x,
                        alertasGrillaTodos,
                    ),
                )
                appendLine(
                    String.format(
                        Locale.US,
                        "  C2) Local-First + Grilla UTM O(k) [CRITICO_Y_ALTO]: p50=%.2f us | p95=%.2f us | p99=%.2f us | Alertas=%d (SOLO_CRITICO=%d) | Reduccion fatiga=%.1f%%",
                        grillaCaP50Us,
                        grillaCaP95Us,
                        grillaCaP99Us,
                        alertasGrillaCriticoAlto,
                        alertasGrillaSoloCritico,
                        100.0 * (1.0 - alertasGrillaCriticoAlto.toDouble() / alertasGrillaTodos.coerceAtLeast(1)),
                    ),
                )
                appendLine("--------------------------------------------------------------------------------")
                appendLine("EXPERIMENTO 2: PRUEBA DE INVARIANZA O(1) RESPECTO AL TAMANO DEL CATALOGO N")
                for (r in resultadosEscala) {
                    appendLine(
                        String.format(
                            Locale.US,
                            "  Escala %2dx (N = %5d) -> Grilla O(k): k_prom=%.2f | p50=%.2f us | p95=%.2f us || Lineal O(N): p50=%.2f us | p95=%.2f us | Speedup p50=%.1fx",
                            r.factor,
                            r.totalN,
                            r.candidatosPromedioGrilla,
                            r.grillaP50Us,
                            r.grillaP95Us,
                            r.linealP50Us,
                            r.linealP95Us,
                            r.linealP50Us / r.grillaP50Us.coerceAtLeast(0.01),
                        ),
                    )
                }
                appendLine("================================================================================")
            }
        println(reporte)
        File(System.getProperty("java.io.tmpdir"), "alervi_benchmark_e4.txt").writeText(reporte)
    }

    /**
     * Replica el catálogo de Concepción en comunas/cuadrantes externos (desplazados
     * $\ge 15\text{ km}$ de la ruta urbana de Concepción) hasta alcanzar el factor
     * de escala deseado ($1\times, 5\times, 10\times, 20\times$).
     */
    private fun escalarCatalogoTerritorial(
        base: List<PuntoCritico>,
        factor: Int,
    ): List<PuntoCritico> {
        if (factor <= 1) return base
        val resultado = ArrayList<PuntoCritico>(base.size * factor)
        resultado.addAll(base)
        for (bloque in 1 until factor) {
            val offsetLat = 0.15 * ((bloque % 5) + 1) * if (bloque % 2 == 0) 1 else -1
            val offsetLon = 0.15 * ((bloque / 5) + 1)
            for (p in base) {
                resultado.add(
                    p.copy(
                        idPunto = bloque * 10_000 + p.idPunto,
                        latitud = (p.latitud + offsetLat).coerceIn(-55.0, -18.0),
                        longitud = (p.longitud + offsetLon).coerceIn(-75.0, -68.0),
                        comuna = "ComunaExterna$bloque",
                    ),
                )
            }
        }
        return resultado
    }
}
