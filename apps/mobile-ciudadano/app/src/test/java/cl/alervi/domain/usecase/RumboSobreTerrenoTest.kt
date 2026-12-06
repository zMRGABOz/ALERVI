package cl.alervi.domain.usecase

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class RumboSobreTerrenoTest {

    private val t0 = 1_772_000_000_000L

    @Test
    fun `calcula azimut cardinal y diagonal desde muestras UTM consecutivas`() {
        val base = MuestraPosicionUtm(673_000.0, 5_923_000.0, t0)

        assertEquals(0.0, RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_015.0, t0 + 1_000))!!, 1e-6)
        assertEquals(90.0, RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_015.0, 5_923_000.0, t0 + 1_000))!!, 1e-6)
        assertEquals(180.0, RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_922_985.0, t0 + 1_000))!!, 1e-6)
        assertEquals(270.0, RumboSobreTerreno.calcular(base, MuestraPosicionUtm(672_985.0, 5_923_000.0, t0 + 1_000))!!, 1e-6)

        val nno = RumboSobreTerreno.calcular(base, MuestraPosicionUtm(672_993.4, 5_923_013.5, t0 + 1_000))!!
        assertTrue("rumbo NNO esperado ~334 deg, fue $nno", nno in 333.0..335.0)
    }

    @Test
    fun `descarta desplazamiento menor a 5 m o antiguedad fuera de rango`() {
        val base = MuestraPosicionUtm(673_000.0, 5_923_000.0, t0)

        // Desplazamiento insuficiente (4.9 m) vs límite inclusive (5.0 m)
        assertNull(RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_004.9, t0 + 1_000)))
        assertNotNull(RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_005.0, t0 + 1_000)))

        // Antigüedad inválida (<= 0 ms o > 5000 ms) vs límite inclusive (5000 ms)
        assertNull(RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_015.0, t0)))
        assertNull(RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_015.0, t0 - 100)))
        assertNull(RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_015.0, t0 + 5_001)))
        assertNotNull(RumboSobreTerreno.calcular(base, MuestraPosicionUtm(673_000.0, 5_923_015.0, t0 + 5_000)))
    }

    @Test
    fun `rastreador confia en bearing con error menor o igual a 15 grados o sin precision declarada`() {
        val rastreador = RastreadorRumboTerreno()

        val confiable =
            rastreador.resolverRumbo(
                longitud = -73.05,
                latitud = -36.83,
                timestampMs = t0,
                tieneRumbo = true,
                rumboGrados = 120.0,
                tienePrecisionRumbo = true,
                precisionRumboGrados = 15.0f,
            )
        assertEquals(120.0, confiable!!, 1e-6)

        val sinteticoSinAccuracy =
            rastreador.resolverRumbo(
                longitud = -73.05,
                latitud = -36.83,
                timestampMs = t0 + 1_000,
                tieneRumbo = true,
                rumboGrados = 90.0,
                tienePrecisionRumbo = false,
                precisionRumboGrados = 0.0f,
            )
        assertEquals(90.0, sinteticoSinAccuracy!!, 1e-6)
    }

    @Test
    fun `rastreador ignora bearing impreciso mayor a 15 grados y usa desplazamiento acumulado en RAM`() {
        val rastreador = RastreadorRumboTerreno()
        val lonBase = -73.05
        val latBase = -36.83
        val lonPorMetro = 1.0 / 89_080.0

        // Muestra 1: bearing sesgado (354 deg, bAcc=30 deg > 15) sin historial -> null
        val r1 =
            rastreador.resolverRumbo(
                longitud = lonBase,
                latitud = latBase,
                timestampMs = t0,
                tieneRumbo = true,
                rumboGrados = 354.0,
                tienePrecisionRumbo = true,
                precisionRumboGrados = 30.0f,
            )
        assertNull(r1)

        // Muestra 2 (+3 m al Este, 1 s después): aún < 5 m -> null
        val r2 =
            rastreador.resolverRumbo(
                longitud = lonBase + 3.0 * lonPorMetro,
                latitud = latBase,
                timestampMs = t0 + 1_000,
                tieneRumbo = false,
                rumboGrados = 0.0,
                tienePrecisionRumbo = false,
                precisionRumboGrados = 0.0f,
            )
        assertNull(r2)

        // Muestra 3 (+6 m totales al Este, 2 s después): ahora supera 5 m respecto a muestra 1 -> ~90 deg
        val r3 =
            rastreador.resolverRumbo(
                longitud = lonBase + 6.0 * lonPorMetro,
                latitud = latBase,
                timestampMs = t0 + 2_000,
                tieneRumbo = true,
                rumboGrados = 354.0,
                tienePrecisionRumbo = true,
                precisionRumboGrados = 30.0f,
            )
        assertNotNull(r3)
        assertTrue("rumbo sobre el terreno hacia el Este (~90 deg), fue $r3", r3!! in 87.0..93.0)

        // Retroceso de reloj o limpiar() reinicia la ventana en RAM
        val rRetroceso =
            rastreador.resolverRumbo(
                longitud = lonBase + 20.0 * lonPorMetro,
                latitud = latBase,
                timestampMs = t0 + 500,
                tieneRumbo = false,
                rumboGrados = 0.0,
                tienePrecisionRumbo = false,
                precisionRumboGrados = 0.0f,
            )
        assertNull(rRetroceso)

        rastreador.limpiar()
        val rTrasLimpiar =
            rastreador.resolverRumbo(
                longitud = lonBase + 40.0 * lonPorMetro,
                latitud = latBase,
                timestampMs = t0 + 1_500,
                tieneRumbo = false,
                rumboGrados = 0.0,
                tienePrecisionRumbo = false,
                precisionRumboGrados = 0.0f,
            )
        assertNull(rTrasLimpiar)
    }
}
