package cl.alervi.ui.viewmodel

import cl.alervi.MainDispatcherRule
import cl.alervi.data.repository.PuntosRepository
import cl.alervi.domain.model.DetallePuntoCritico
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.PuntoCritico
import cl.alervi.ui.estado.EstadoMapa
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/**
 * Pruebas JVM de los estados del mapa (RF-2; TC-06/TC-07).
 *
 * La distinción «sin resultados» vs «falla» es obligatoria: la UI nunca debe
 * presentar una falla como ausencia de puntos ni una lista vacía como ausencia
 * de riesgo (RB-2).
 */
class MapaViewModelTest {

    @get:Rule
    val mainDispatcherRule = MainDispatcherRule()

    @Test
    fun `consulta exitosa con puntos publica Listo`() {
        val punto = punto(101)
        val vm = MapaViewModel(FakePuntosRepository(resultado = Result.success(listOf(punto))))

        assertEquals(EstadoMapa.Listo(listOf(punto)), vm.estado.value)
    }

    @Test
    fun `consulta exitosa vacia publica SinPuntos y no Error`() {
        val vm = MapaViewModel(FakePuntosRepository(resultado = Result.success(emptyList())))

        assertEquals(EstadoMapa.SinPuntos, vm.estado.value)
    }

    @Test
    fun `falla de consulta publica Error`() {
        val vm = MapaViewModel(FakePuntosRepository(resultado = Result.failure(IllegalStateException("sin red"))))

        assertEquals(EstadoMapa.Error, vm.estado.value)
    }

    @Test
    fun `reintentar tras falla recarga y publica Listo`() {
        val repo = FakePuntosRepository(resultado = Result.failure(IllegalStateException("sin red")))
        val vm = MapaViewModel(repo)
        assertEquals(EstadoMapa.Error, vm.estado.value)

        repo.resultado = Result.success(listOf(punto(102)))
        vm.cargar()

        assertTrue(vm.estado.value is EstadoMapa.Listo)
        assertEquals(102, (vm.estado.value as EstadoMapa.Listo).puntos.single().idPunto)
    }

    @Test
    fun `consulta servida desde cache local expone desdeCacheLocal verdadero`() {
        val punto = punto(101)
        val vm =
            MapaViewModel(
                FakePuntosRepository(
                    resultado = Result.success(listOf(punto)),
                    operandoDesdeCacheLocal = true,
                ),
            )

        val estado = vm.estado.value as EstadoMapa.Listo
        assertTrue(estado.desdeCacheLocal)
        assertEquals(101, estado.puntos.single().idPunto)
    }

    @Test
    fun `seleccionarFiltroNivel permite multifiltro acumulativo y restablece a Todos`() {
        val pCritico = punto(101).copy(nivelRiesgo = NivelRiesgo.CRITICO)
        val pAlto = punto(102).copy(nivelRiesgo = NivelRiesgo.ALTO)
        val pMedio = punto(103).copy(nivelRiesgo = NivelRiesgo.MEDIO)
        val pBajo = punto(104).copy(nivelRiesgo = NivelRiesgo.BAJO)
        val vm =
            MapaViewModel(
                FakePuntosRepository(Result.success(listOf(pCritico, pAlto, pMedio, pBajo))),
            )

        vm.seleccionarFiltroNivel(NivelRiesgo.CRITICO)
        val soloCritico = vm.estado.value as EstadoMapa.Listo
        assertEquals(setOf(NivelRiesgo.CRITICO), soloCritico.filtrosNivel)
        assertEquals(listOf(101), soloCritico.puntos.map { it.idPunto })
        assertEquals(4, soloCritico.puntosTotales.size)

        // Agregar ALTO mantiene CRITICO + ALTO activos en conjunto
        vm.seleccionarFiltroNivel(NivelRiesgo.ALTO)
        val criticoYAlto = vm.estado.value as EstadoMapa.Listo
        assertEquals(setOf(NivelRiesgo.CRITICO, NivelRiesgo.ALTO), criticoYAlto.filtrosNivel)
        assertEquals(listOf(101, 102), criticoYAlto.puntos.map { it.idPunto })

        // Quitar CRITICO deja solo ALTO
        vm.seleccionarFiltroNivel(NivelRiesgo.CRITICO)
        val soloAlto = vm.estado.value as EstadoMapa.Listo
        assertEquals(setOf(NivelRiesgo.ALTO), soloAlto.filtrosNivel)
        assertEquals(listOf(102), soloAlto.puntos.map { it.idPunto })

        // Seleccionar todos los niveles normaliza a Todos (emptySet)
        vm.seleccionarFiltroNivel(NivelRiesgo.CRITICO)
        vm.seleccionarFiltroNivel(NivelRiesgo.MEDIO)
        vm.seleccionarFiltroNivel(NivelRiesgo.BAJO)
        val todosPorCompletitud = vm.estado.value as EstadoMapa.Listo
        assertEquals(emptySet<NivelRiesgo>(), todosPorCompletitud.filtrosNivel)
        assertEquals(4, todosPorCompletitud.puntos.size)

        // Pulsar Todos (null) limpia cualquier filtro activo
        vm.seleccionarFiltroNivel(NivelRiesgo.MEDIO)
        vm.seleccionarFiltroNivel(null)
        val restablecido = vm.estado.value as EstadoMapa.Listo
        assertEquals(emptySet<NivelRiesgo>(), restablecido.filtrosNivel)
        assertEquals(4, restablecido.puntos.size)
    }

    private fun punto(id: Int) =
        PuntoCritico(
            idPunto = id,
            longitud = -73.05,
            latitud = -36.83,
            nombreInterseccion = "Punto $id",
            comuna = "Concepción",
            nivelRiesgo = NivelRiesgo.ALTO,
            indicePrioridad = 70.0,
            totalSiniestros = 10,
        )

    private class FakePuntosRepository(
        var resultado: Result<List<PuntoCritico>>,
        override var operandoDesdeCacheLocal: Boolean = false,
    ) : PuntosRepository {
        override suspend fun obtenerPuntos(
            comuna: String?,
            bbox: String?,
        ): Result<List<PuntoCritico>> = resultado

        override suspend fun obtenerDetalle(idPunto: Int): Result<DetallePuntoCritico> =
            Result.failure(UnsupportedOperationException())
    }
}
