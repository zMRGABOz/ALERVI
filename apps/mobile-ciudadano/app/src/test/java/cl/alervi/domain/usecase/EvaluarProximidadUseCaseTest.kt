package cl.alervi.domain.usecase

import cl.alervi.domain.model.EvaluacionAlerta
import cl.alervi.domain.model.MotivoSupresion
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.PatronSonoro
import cl.alervi.domain.model.Telemetria
import cl.alervi.domain.usecase.ProyeccionUtm18STest.Companion.punto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pruebas del caso de uso puro de alertas (RF-8; RB-13 y RB-14, E1 §6;
 * TC-22, TC-23 y TC-29 del catálogo E1 §11.2).
 *
 * Geometría de referencia: usuario en (-73.05, -36.83), rumbo ESTE (90°).
 * 1° de longitud ≈ 89.080 m en esa latitud; 1° de latitud ≈ 111.320 m.
 */
class EvaluarProximidadUseCaseTest {

    private val useCase = EvaluarProximidadUseCase()
    private val ahora = 1_772_000_000_000L

    private val lonBase = -73.05
    private val latBase = -36.83
    private val mPorGradoLon = 89_080.0
    private val mPorGradoLat = 111_320.0

    private fun lonEsteDe(metros: Double) = lonBase + metros / mPorGradoLon

    private fun latNorteDe(metros: Double) = latBase + metros / mPorGradoLat

    private fun telemetria(
        vel: Double = 13.889, // 50 km/h
        rumbo: Double? = 90.0, // Este
        precision: Double? = 8.5,
        antiguedadMs: Long = 1_000,
    ) = Telemetria(
        idSesion = "sesion-test",
        latitud = latBase,
        longitud = lonBase,
        velocidadMps = vel,
        rumboGrados = rumbo,
        precisionM = precision,
        timestampMs = ahora - antiguedadMs,
    )

    // ------------------------- RB-13: validez ---------------------------------

    @Test
    fun `TC-23 telemetria con antiguedad mayor a 5 s se suprime como obsoleta`() {
        val r = useCase.evaluar(telemetria(antiguedadMs = 5_001), listOf(punto(1, lonEsteDe(100.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.TELEMETRIA_OBSOLETA, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-23 precision mayor a 30 m se suprime`() {
        val r = useCase.evaluar(telemetria(precision = 30.5), listOf(punto(1, lonEsteDe(100.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.BAJA_PRECISION_GPS, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-23 precision ausente se suprime por falta de evidencia de validez`() {
        val r = useCase.evaluar(telemetria(precision = null), listOf(punto(1, lonEsteDe(100.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.BAJA_PRECISION_GPS, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `antiguedad y precision exactamente en el limite son validas`() {
        val r = useCase.evaluar(telemetria(antiguedadMs = 5_000, precision = 30.0), listOf(punto(1, lonEsteDe(100.0), latBase)), emptySet(), ahora)
        assertTrue(r is EvaluacionAlerta.ConAlerta)
    }

    @Test
    fun `TC-23 velocidad bajo 1,38 m por s (detencion o congestion) se suprime`() {
        val r = useCase.evaluar(telemetria(vel = 1.0), listOf(punto(1, lonEsteDe(100.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_VELOCIDAD_BAJA, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `velocidad exactamente 1,38 m por s con punto cercano si alerta`() {
        val r = useCase.evaluar(telemetria(vel = 1.38), listOf(punto(1, lonEsteDe(15.0), latBase)), emptySet(), ahora)
        assertTrue(r is EvaluacionAlerta.ConAlerta)
    }

    @Test
    fun `rumbo ausente impide verificar convergencia y se suprime`() {
        val r = useCase.evaluar(telemetria(rumbo = null), listOf(punto(1, lonEsteDe(100.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    // ------------------- RB-13: cinemática UTM 18S ----------------------------

    @Test
    fun `TC-22 aproximacion convergente con TTC menor o igual a 12 s emite alerta`() {
        // Punto a 100 m al este, 50 km/h → TTC ≈ 7,2 s.
        val r =
            useCase.evaluar(
                telemetria(),
                listOf(punto(101, lonEsteDe(100.0), latBase)),
                emptySet(),
                ahora,
            ) as EvaluacionAlerta.ConAlerta
        assertEquals(101, r.alerta.idPunto)
        assertTrue("distancia ≈ 100 m, fue ${r.alerta.distanciaM}", r.alerta.distanciaM in 99.0..101.0)
        assertTrue("TTC ≈ 7,2 s, fue ${r.alerta.ttcSegundos}", r.alerta.ttcSegundos in 7.0..7.4)
        assertTrue(r.alerta.mensajeVisual.contains("Zona de riesgo"))
        assertTrue(r.calculadaEnCliente)
    }

    @Test
    fun `TC-23 trayectoria en alejamiento (producto escalar negativo) no alerta`() {
        // Punto a 100 m al OESTE: el usuario se aleja rumbo Este.
        val r = useCase.evaluar(telemetria(), listOf(punto(1, lonEsteDe(-100.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-23 producto escalar nulo (punto perpendicular) no divide ni alerta`() {
        // Punto a 100 m al norte de la CUADRÍCULA UTM 18S del usuario (relX ≈ 0):
        // con rumbo Este, el producto escalar es nulo. Nota: un punto "al norte
        // en lat/lon" NO es perpendicular en UTM por la convergencia de
        // meridianos (relX ≈ +2 m), lo que confirma RD-06 (cálculo en métrico).
        // Coordenadas obtenidas por inversa EPSG:32718 → WGS 84.
        val r = useCase.evaluar(telemetria(), listOf(punto(1, -73.050022873, -36.829099055)), emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-23 TTC mayor a 12 s no activa la advertencia todavia`() {
        // 300 m / 13,889 m/s ≈ 21,6 s > 12 s.
        val r = useCase.evaluar(telemetria(), listOf(punto(1, lonEsteDe(300.0), latBase)), emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_TTC_MAYOR_12S, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-23 punto en calle lateral lejana (400 m norte) se suprime por corredor lateral`() {
        // Punto a 100 m al este y 400 m al norte, rumbo ESTE: fuera del corredor
        // lateral (w_max = 45 m), por lo que se suprime como trayectoria divergente.
        val r =
            useCase.evaluar(
                telemetria(),
                listOf(punto(1, lonEsteDe(100.0), latNorteDe(400.0))),
                emptySet(),
                ahora,
            )
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-23 dentro del corredor con avance corto pero distancia euclidiana mayor a 12 s se suprime por TTC`() {
        // 166 m al este y 20 m al norte (dentro del corredor w=45 m): el avance longitudinal
        // d_par/v = 11,95 s <= 12 s, pero la distancia euclidiana real ~167,2 m da TTC > 12 s.
        val r =
            useCase.evaluar(
                telemetria(),
                listOf(punto(1, lonEsteDe(166.0), latNorteDe(20.0))),
                emptySet(),
                ahora,
            )
        assertEquals(MotivoSupresion.SUPRIMIDO_TTC_MAYOR_12S, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TTC exactamente 12 s si alerta (limite inclusive)`() {
        // 12 s × 13,889 m/s ≈ 166,7 m al este.
        val r = useCase.evaluar(telemetria(), listOf(punto(1, lonEsteDe(166.0), latBase)), emptySet(), ahora)
        assertTrue(r is EvaluacionAlerta.ConAlerta)
    }

    @Test
    fun `sin puntos conocidos se informa SIN_PUNTOS_EN_RANGO`() {
        val r = useCase.evaluar(telemetria(), emptyList(), emptySet(), ahora)
        assertEquals(MotivoSupresion.SIN_PUNTOS_EN_RANGO, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    // ------------------- RB-14: sesión y concurrencia --------------------------

    @Test
    fun `TC-29 punto ya advertido en la sesion no repite aviso`() {
        val r = useCase.evaluar(telemetria(), listOf(punto(101, lonEsteDe(100.0), latBase)), setOf(101), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_PUNTO_YA_ADVERTIDO, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `TC-29 entre varios elegibles gana el de menor TTC`() {
        val puntos =
            listOf(
                punto(201, lonEsteDe(100.0), latBase), // TTC ≈ 7,2 s
                punto(202, lonEsteDe(60.0), latBase), // TTC ≈ 4,3 s
            )
        val r = useCase.evaluar(telemetria(), puntos, emptySet(), ahora) as EvaluacionAlerta.ConAlerta
        assertEquals(202, r.alerta.idPunto)
    }

    @Test
    fun `TC-29 empate de TTC se resuelve por menor id_punto`() {
        // Dos puntos a 100 m al este con desvío norte/sur de 5 m: mismo TTC.
        val puntos =
            listOf(
                punto(301, lonEsteDe(100.0), latNorteDe(5.0)),
                punto(205, lonEsteDe(100.0), latNorteDe(-5.0)),
            )
        val r = useCase.evaluar(telemetria(), puntos, emptySet(), ahora) as EvaluacionAlerta.ConAlerta
        assertEquals(205, r.alerta.idPunto)
    }

    @Test
    fun `RB-13 y RB-14 combinados - punto advertido y otro elegible distinto si alerta`() {
        val puntos =
            listOf(
                punto(201, lonEsteDe(100.0), latBase),
                punto(202, lonEsteDe(60.0), latBase),
            )
        val r = useCase.evaluar(telemetria(), puntos, setOf(202), ahora) as EvaluacionAlerta.ConAlerta
        assertEquals(201, r.alerta.idPunto)
    }

    @Test
    fun `patron sonoro segun nivel de riesgo del punto`() {
        val critico = useCase.evaluar(telemetria(), listOf(punto(1, lonEsteDe(100.0), latBase, NivelRiesgo.CRITICO)), emptySet(), ahora)
        assertEquals(PatronSonoro.BEEP_URGENTE, (critico as EvaluacionAlerta.ConAlerta).alerta.patronSonoro)

        val medio = useCase.evaluar(telemetria(), listOf(punto(1, lonEsteDe(100.0), latBase, NivelRiesgo.MEDIO)), emptySet(), ahora)
        assertEquals(PatronSonoro.TONO_CORTO, (medio as EvaluacionAlerta.ConAlerta).alerta.patronSonoro)
    }

    @Test
    fun `mezcla de divergente y TTC largo sin elegibles informa TTC mayor 12 s`() {
        val puntos =
            listOf(
                punto(1, lonEsteDe(-100.0), latBase), // divergente
                punto(2, lonEsteDe(300.0), latBase), // TTC ≈ 21,6 s
            )
        val r = useCase.evaluar(telemetria(), puntos, emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_TTC_MAYOR_12S, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `la telemetria nunca expone coordenadas en su representacion (RNF-S-8)`() {
        val t = telemetria()
        val texto = t.toString()
        assertFalse("el toString no debe exponer la longitud", texto.contains("-73"))
        assertFalse("el toString no debe exponer la latitud", texto.contains("-36"))
    }

    @Test
    fun `evaluar con GrillaEspacialPuntos produce resultado identico al barrido lineal`() {
        val puntos =
            listOf(
                punto(201, lonEsteDe(100.0), latBase),
                punto(202, lonEsteDe(60.0), latBase),
                punto(999, lonEsteDe(2_500.0), latNorteDe(2_500.0)), // celda lejana
            )
        val grilla = GrillaEspacialPuntos(puntos)

        val rGrilla = useCase.evaluar(telemetria(), grilla, emptySet(), ahora) as EvaluacionAlerta.ConAlerta
        val rLineal = useCase.evaluar(telemetria(), puntos, emptySet(), ahora) as EvaluacionAlerta.ConAlerta

        assertEquals(rLineal.alerta.idPunto, rGrilla.alerta.idPunto)
        assertEquals(rLineal.alerta.distanciaM, rGrilla.alerta.distanciaM, 1e-6)
        assertEquals(rLineal.alerta.ttcSegundos, rGrilla.alerta.ttcSegundos, 1e-6)

        // Grilla vacía o celdas vecinas sin puntos
        val rVacia = useCase.evaluar(telemetria(), GrillaEspacialPuntos(emptyList()), emptySet(), ahora)
        assertEquals(MotivoSupresion.SIN_PUNTOS_EN_RANGO, (rVacia as EvaluacionAlerta.Suprimida).motivo)

        val soloLejano = GrillaEspacialPuntos(listOf(punto(999, lonEsteDe(2_500.0), latNorteDe(2_500.0))))
        val rLejano = useCase.evaluar(telemetria(), soloLejano, emptySet(), ahora)
        assertEquals(MotivoSupresion.SUPRIMIDO_TTC_MAYOR_12S, (rLejano as EvaluacionAlerta.Suprimida).motivo)
    }

    // ------------------- ADR-006: corredor lateral de trayectoria -------------

    @Test
    fun `ADR-006 calle paralela adelante (120 m este, 110 m norte) se suprime`() {
        val r =
            useCase.evaluar(
                telemetria(),
                listOf(punto(524, lonEsteDe(120.0), latNorteDe(110.0))),
                emptySet(),
                ahora,
            )
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `ADR-006 punto sobre el eje con error GPS lateral (15 m) si alerta`() {
        val r =
            useCase.evaluar(
                telemetria(),
                listOf(punto(477, lonEsteDe(100.0), latNorteDe(15.0))),
                emptySet(),
                ahora,
            )
        assertTrue(r is EvaluacionAlerta.ConAlerta)
        assertEquals(477, (r as EvaluacionAlerta.ConAlerta).alerta.idPunto)
    }

    @Test
    fun `ADR-006 limite del corredor lejano (45 m inclusive alerta y 46 m fuera suprime)`() {
        // Coordenadas obtenidas por inversa EPSG:32718 -> WGS 84 para evitar sesgo
        // de convergencia de meridianos (~3 m a 150 m E en Concepcion):
        // exactamente (150.0 m E, 44.999 m N) y (150.0 m E, 46.0 m N) en UTM 18S.
        val enLimite =
            useCase.evaluar(
                telemetria(),
                listOf(punto(1, -73.048327288, -36.829566960)),
                emptySet(),
                ahora,
            )
        assertTrue("45 m debe ser inclusive dentro del corredor", enLimite is EvaluacionAlerta.ConAlerta)

        val fueraLimite =
            useCase.evaluar(
                telemetria(),
                listOf(punto(2, -73.048327517, -36.829557941)),
                emptySet(),
                ahora,
            )
        assertEquals(
            MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE,
            (fueraLimite as EvaluacionAlerta.Suprimida).motivo,
        )
    }

    @Test
    fun `ADR-006 bocacalle cercana oblicua (10 m este, 25 m norte) se suprime`() {
        // w(10 m) = 20 + 10 * tan(10 deg) ≈ 21,76 m < 25 m
        val r =
            useCase.evaluar(
                telemetria(),
                listOf(punto(1, lonEsteDe(10.0), latNorteDe(25.0))),
                emptySet(),
                ahora,
            )
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, (r as EvaluacionAlerta.Suprimida).motivo)
    }

    @Test
    fun `ADR-006 paralela cercana (60 m) se ignora y alerta el punto lejano del eje (120 m)`() {
        val puntos =
            listOf(
                punto(101, lonEsteDe(60.0), latNorteDe(100.0)), // paralela cercana: fuera del corredor
                punto(102, lonEsteDe(120.0), latBase), // sobre el eje de avance
            )
        val r = useCase.evaluar(telemetria(), puntos, emptySet(), ahora) as EvaluacionAlerta.ConAlerta
        assertEquals(102, r.alerta.idPunto)
    }

    @Test
    fun `ADR-006 identidad exacta entre barrido lineal y GrillaEspacialPuntos con paralelas`() {
        val puntos =
            listOf(
                punto(101, lonEsteDe(60.0), latNorteDe(100.0)), // paralela cercana
                punto(102, lonEsteDe(120.0), latNorteDe(110.0)), // paralela media
                punto(103, lonEsteDe(10.0), latNorteDe(25.0)), // bocacalle oblicua
                punto(104, lonEsteDe(140.0), latNorteDe(10.0)), // en el eje
                punto(105, lonEsteDe(150.0), latNorteDe(-120.0)), // paralela sur
            )
        val grilla = GrillaEspacialPuntos(puntos)

        val rLineal = useCase.evaluar(telemetria(), puntos, emptySet(), ahora) as EvaluacionAlerta.ConAlerta
        val rGrilla = useCase.evaluar(telemetria(), grilla, emptySet(), ahora) as EvaluacionAlerta.ConAlerta

        assertEquals(104, rLineal.alerta.idPunto)
        assertEquals(rLineal.alerta.idPunto, rGrilla.alerta.idPunto)
        assertEquals(rLineal.alerta.distanciaM, rGrilla.alerta.distanciaM, 1e-9)
        assertEquals(rLineal.alerta.ttcSegundos, rGrilla.alerta.ttcSegundos, 1e-9)

        // Sin el punto del eje, ambos deben suprimir como trayectoria divergente
        val soloParalelas = puntos.filter { it.idPunto != 104 }
        val sLineal = useCase.evaluar(telemetria(), soloParalelas, emptySet(), ahora) as EvaluacionAlerta.Suprimida
        val sGrilla =
            useCase.evaluar(
                telemetria(),
                GrillaEspacialPuntos(soloParalelas),
                emptySet(),
                ahora,
            ) as EvaluacionAlerta.Suprimida
        assertEquals(MotivoSupresion.SUPRIMIDO_TRAYECTORIA_DIVERGENTE, sLineal.motivo)
        assertEquals(sLineal.motivo, sGrilla.motivo)
    }
}
