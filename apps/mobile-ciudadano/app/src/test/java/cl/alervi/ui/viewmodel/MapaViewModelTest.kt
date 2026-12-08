package cl.alervi.ui.viewmodel

import cl.alervi.MainDispatcherRule
import cl.alervi.data.repository.PuntosRepository
import cl.alervi.domain.model.DetallePuntoCritico
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.PuntoCritico
import cl.alervi.ui.estado.EstadoMapa
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

/**
 * Pruebas JVM de los estados del mapa (RF-2; TC-06/TC-07) y sincronización
 * *Stale-While-Revalidate* con backoff ante *cold start*.
 *
 * La distinción «sin resultados» vs «falla» es obligatoria: la UI nunca debe
 * presentar una falla como ausencia de puntos ni una lista vacía como ausencia
 * de riesgo (RB-2).
 */
@OptIn(ExperimentalCoroutinesApi::class)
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
    fun `muestra cache inmediatamente y luego reemplaza con datos remotos preservando filtros`() =
        runTest {
            Dispatchers.setMain(StandardTestDispatcher(testScheduler))
            val localCritico = punto(101).copy(nivelRiesgo = NivelRiesgo.CRITICO)
            val remotoCritico = punto(201).copy(nivelRiesgo = NivelRiesgo.CRITICO)
            val remotoAlto = punto(202).copy(nivelRiesgo = NivelRiesgo.ALTO)
            val puertaRemota = CompletableDeferred<Unit>()
            val repo =
                FakePuntosRepository(
                    locales = listOf(localCritico),
                    resultado = Result.success(listOf(remotoCritico, remotoAlto)),
                    alConsultarRemoto = {
                        puertaRemota.await()
                        null
                    },
                )

            val vm = MapaViewModel(repo)
            runCurrent()

            val inicial = vm.estado.value as EstadoMapa.Listo
            assertTrue(inicial.desdeCacheLocal)
            assertEquals(listOf(101), inicial.puntos.map { it.idPunto })

            // El usuario filtra por CRITICO mientras sincroniza en segundo plano.
            vm.seleccionarFiltroNivel(NivelRiesgo.CRITICO)
            assertEquals(setOf(NivelRiesgo.CRITICO), (vm.estado.value as EstadoMapa.Listo).filtrosNivel)

            puertaRemota.complete(Unit)
            advanceUntilIdle()

            val actualizado = vm.estado.value as EstadoMapa.Listo
            assertFalse(actualizado.desdeCacheLocal)
            assertEquals(setOf(NivelRiesgo.CRITICO), actualizado.filtrosNivel)
            assertEquals(listOf(201), actualizado.puntos.map { it.idPunto })
            assertEquals(listOf(201, 202), actualizado.puntosTotales.map { it.idPunto })
        }

    @Test
    fun `reintenta tras fallo transitorio por cold start y se recupera en el segundo intento`() =
        runTest {
            Dispatchers.setMain(StandardTestDispatcher(testScheduler))
            val local = punto(101)
            val remoto = punto(201)
            var intentos = 0
            val repo =
                FakePuntosRepository(
                    locales = listOf(local),
                    resultado = Result.success(listOf(remoto)),
                    alConsultarRemoto = {
                        intentos++
                        if (intentos == 1) {
                            it.operandoDesdeCacheLocal = true
                            Result.success(listOf(local))
                        } else {
                            it.operandoDesdeCacheLocal = false
                            Result.success(listOf(remoto))
                        }
                    },
                )

            val vm = MapaViewModel(repo)
            runCurrent()

            // Intento 1 falló (cayó a caché local): conserva vista local mientras espera backoff.
            assertEquals(1, intentos)
            val trasPrimerFallo = vm.estado.value as EstadoMapa.Listo
            assertTrue(trasPrimerFallo.desdeCacheLocal)
            assertEquals(listOf(101), trasPrimerFallo.puntos.map { it.idPunto })

            // Backoff de 4 s -> segundo intento exitoso.
            advanceTimeBy(4_000L)
            runCurrent()

            assertEquals(2, intentos)
            val trasRecuperacion = vm.estado.value as EstadoMapa.Listo
            assertFalse(trasRecuperacion.desdeCacheLocal)
            assertEquals(listOf(201), trasRecuperacion.puntos.map { it.idPunto })
        }

    @Test
    fun `resincronizarSiEsNecesario permite reintentar tras agotar backoff y deduplica llamadas`() =
        runTest {
            Dispatchers.setMain(StandardTestDispatcher(testScheduler))
            val local = punto(101)
            val remoto = punto(201)
            var intentos = 0
            var responderExito = false
            val puertaEnVuelo = CompletableDeferred<Unit>()
            val repo =
                FakePuntosRepository(
                    locales = listOf(local),
                    resultado = Result.failure(IllegalStateException("offline")),
                    alConsultarRemoto = {
                        intentos++
                        if (!responderExito) {
                            Result.failure(IllegalStateException("sin red"))
                        } else {
                            if (intentos == 4) puertaEnVuelo.await()
                            it.operandoDesdeCacheLocal = false
                            Result.success(listOf(remoto))
                        }
                    },
                )

            val vm = MapaViewModel(repo)
            advanceUntilIdle()
            // Agotó 3 intentos (0 s, +4 s, +10 s) y mantiene la caché local.
            assertEquals(3, intentos)
            assertTrue((vm.estado.value as EstadoMapa.Listo).desdeCacheLocal)

            // Al recuperar red y reanudar (ON_RESUME), dispara un nuevo ciclo;
            // llamadas repetidas mientras hay una petición en vuelo se deduplican.
            responderExito = true
            vm.resincronizarSiEsNecesario(forzar = false)
            runCurrent()
            vm.resincronizarSiEsNecesario(forzar = false)
            vm.resincronizarSiEsNecesario(forzar = true)
            assertEquals(4, intentos)

            puertaEnVuelo.complete(Unit)
            advanceUntilIdle()

            val sincronizado = vm.estado.value as EstadoMapa.Listo
            assertFalse(sincronizado.desdeCacheLocal)
            assertEquals(listOf(201), sincronizado.puntos.map { it.idPunto })

            // Ya sincronizado, resincronizar no emite nuevas peticiones.
            vm.resincronizarSiEsNecesario(forzar = true)
            advanceUntilIdle()
            assertEquals(4, intentos)
        }

    @Test
    fun `toque forzado en chip cancela espera de backoff y sincroniza de inmediato`() =
        runTest {
            Dispatchers.setMain(StandardTestDispatcher(testScheduler))
            val local = punto(101)
            val remoto = punto(201)
            var intentos = 0
            val repo =
                FakePuntosRepository(
                    locales = listOf(local),
                    resultado = Result.failure(IllegalStateException("sin red")),
                    alConsultarRemoto = {
                        intentos++
                        if (intentos == 1) {
                            Result.failure(IllegalStateException("cold start"))
                        } else {
                            it.operandoDesdeCacheLocal = false
                            Result.success(listOf(remoto))
                        }
                    },
                )

            val vm = MapaViewModel(repo)
            runCurrent()
            assertEquals(1, intentos)

            // Durante la espera de 4 s, el usuario pulsa el chip sin esperar el backoff.
            vm.resincronizarSiEsNecesario(forzar = true)
            runCurrent()

            assertEquals(2, intentos)
            val sincronizado = vm.estado.value as EstadoMapa.Listo
            assertFalse(sincronizado.desdeCacheLocal)
            assertEquals(listOf(201), sincronizado.puntos.map { it.idPunto })
        }

    @Test
    fun `respuesta remota vacia tras cache previa transiciona a SinPuntos (TC-06)`() =
        runTest {
            Dispatchers.setMain(StandardTestDispatcher(testScheduler))
            val repo =
                FakePuntosRepository(
                    locales = listOf(punto(101)),
                    resultado = Result.success(emptyList()),
                )

            val vm = MapaViewModel(repo)
            advanceUntilIdle()

            assertEquals(EstadoMapa.SinPuntos, vm.estado.value)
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
        private val locales: List<PuntoCritico> = emptyList(),
        private val alConsultarRemoto: (suspend (FakePuntosRepository) -> Result<List<PuntoCritico>>?)? = null,
    ) : PuntosRepository {
        override suspend fun obtenerPuntosLocales(comuna: String?): List<PuntoCritico> = locales

        override suspend fun obtenerPuntos(
            comuna: String?,
            bbox: String?,
        ): Result<List<PuntoCritico>> = alConsultarRemoto?.invoke(this) ?: resultado

        override suspend fun obtenerDetalle(idPunto: Int): Result<DetallePuntoCritico> =
            Result.failure(UnsupportedOperationException())
    }
}
