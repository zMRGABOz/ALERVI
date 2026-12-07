package cl.alervi.di

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotSame
import org.junit.Test

/**
 * Verificación de Fase 1: clientes HTTP separados en el flavor `local`
 * para no abortar la descarga del catálogo ni el *cold start* de Render,
 * manteniendo intacto el límite de 3 s para el fallback `AlertasApi` (`R-8`).
 */
class ModuloRedLocalTest {

    @Test
    fun `cliente de alertas mantiene timeout estricto de 3 s`() {
        val alertas = ModuloRedLocal.proveerOkHttpAlertas()

        assertEquals(3_000, alertas.connectTimeoutMillis)
        assertEquals(3_000, alertas.readTimeoutMillis)
        assertEquals(3_000, alertas.writeTimeoutMillis)
        assertEquals(3_000, alertas.callTimeoutMillis)
    }

    @Test
    fun `cliente de catalogo usa timeouts tolerantes a cold start y es distinto al de alertas`() {
        val alertas = ModuloRedLocal.proveerOkHttpAlertas()
        val catalogo = ModuloRedLocal.proveerOkHttpCatalogo()

        assertNotSame(alertas, catalogo)
        assertEquals(15_000, catalogo.connectTimeoutMillis)
        assertEquals(20_000, catalogo.readTimeoutMillis)
        assertEquals(15_000, catalogo.writeTimeoutMillis)
        assertEquals(25_000, catalogo.callTimeoutMillis)
    }
}
