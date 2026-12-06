package cl.alervi.data.local

import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.UmbralAlertaSeveridad
import java.nio.file.Files
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.cancel
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Pruebas unitarias de las preferencias de umbral de severidad pre-viaje
 * (ADR-005, RD-04, RB-6).
 */
class PreferenciasAlertasTest {

    private fun crearPreferencias(dir: java.io.File, scope: CoroutineScope): PreferenciasAlertas {
        val archivo = java.io.File(dir, "preferencias_alertas.preferences_pb")
        return PreferenciasAlertas(
            PreferenceDataStoreFactory.create(scope = scope, produceFile = { archivo }),
        )
    }

    @Test
    fun `valor por defecto es CRITICO_Y_ALTO y persiste cambios de umbral y atenuacion`() = runTest {
        val dir = Files.createTempDirectory("prefs-alervi").toFile()
        val scope = CoroutineScope(StandardTestDispatcher(testScheduler) + Job())
        val prefs = crearPreferencias(dir, scope)

        assertEquals(UmbralAlertaSeveridad.CRITICO_Y_ALTO, prefs.umbralActual())
        assertFalse(prefs.atenuarAdvertidosActual())

        prefs.actualizarUmbral(UmbralAlertaSeveridad.SOLO_CRITICO)
        assertEquals(UmbralAlertaSeveridad.SOLO_CRITICO, prefs.umbralActual())

        prefs.actualizarUmbral(UmbralAlertaSeveridad.TODOS)
        assertEquals(UmbralAlertaSeveridad.TODOS, prefs.umbralActual())

        prefs.actualizarAtenuarAdvertidos(true)
        assertTrue(prefs.atenuarAdvertidosActual())
        prefs.actualizarAtenuarAdvertidos(false)
        assertFalse(prefs.atenuarAdvertidosActual())
        scope.cancel()
    }

    @Test
    fun `reglas de inclusion de UmbralAlertaSeveridad filtran segun el nivel de riesgo`() {
        assertTrue(UmbralAlertaSeveridad.CRITICO_Y_ALTO.incluye(NivelRiesgo.CRITICO))
        assertTrue(UmbralAlertaSeveridad.CRITICO_Y_ALTO.incluye(NivelRiesgo.ALTO))
        assertFalse(UmbralAlertaSeveridad.CRITICO_Y_ALTO.incluye(NivelRiesgo.MEDIO))
        assertFalse(UmbralAlertaSeveridad.CRITICO_Y_ALTO.incluye(NivelRiesgo.BAJO))

        assertTrue(UmbralAlertaSeveridad.SOLO_CRITICO.incluye(NivelRiesgo.CRITICO))
        assertFalse(UmbralAlertaSeveridad.SOLO_CRITICO.incluye(NivelRiesgo.ALTO))

        assertTrue(UmbralAlertaSeveridad.TODOS.incluye(NivelRiesgo.MEDIO))
        assertTrue(UmbralAlertaSeveridad.TODOS.incluye(NivelRiesgo.BAJO))

        assertEquals(UmbralAlertaSeveridad.CRITICO_Y_ALTO, UmbralAlertaSeveridad.desdeClave("DESCONOCIDO"))
        assertEquals(UmbralAlertaSeveridad.CRITICO_Y_ALTO, UmbralAlertaSeveridad.desdeClave(null))
        assertEquals(UmbralAlertaSeveridad.SOLO_CRITICO, UmbralAlertaSeveridad.desdeClave("SOLO_CRITICO"))
    }
}
