package cl.alervi.ui.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import cl.alervi.data.repository.PuntosRepository
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.domain.model.PuntoCritico
import cl.alervi.ui.estado.EstadoMapa
import dagger.hilt.android.lifecycle.HiltViewModel
import javax.inject.Inject
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

/**
 * ViewModel del mapa público de puntos críticos (RF-2).
 *
 * RB-1 (E1 §6): zona piloto = comuna de Concepción.
 *
 * Estrategia *Stale-While-Revalidate*:
 * - Si existe caché o semilla local, publica de inmediato [EstadoMapa.Listo]
 *   con `desdeCacheLocal = true` y sincroniza en paralelo con backoff suave.
 * - Si no hay caché previa, mantiene la distinción obligatoria `Cargando` →
 *   `SinPuntos` (TC-06) o `Error` (TC-07) sin interpretar fallas como ausencia
 *   de riesgo (RB-2).
 */
@HiltViewModel
class MapaViewModel
@Inject
constructor(
    private val puntosRepository: PuntosRepository,
) : ViewModel() {

    private val _estado = MutableStateFlow<EstadoMapa>(EstadoMapa.Cargando)

    /** Estado que consume la pantalla pura del mapa (pantalla 03). */
    val estado: StateFlow<EstadoMapa> = _estado.asStateFlow()

    private var cargaActiva: Job? = null
    private var peticionRemotaEnCurso: Boolean = false
    private var puntosCargados: List<PuntoCritico> = emptyList()
    private var filtrosActuales: Set<NivelRiesgo> = emptySet()
    private var desdeCacheLocal: Boolean = false

    init {
        cargar()
    }

    /** Recarga la capa pública (también usado por el botón «reintentar» de TC-07). */
    fun cargar() {
        cargaActiva?.cancel()
        peticionRemotaEnCurso = false
        cargaActiva =
            viewModelScope.launch {
                val locales = cargarLocalSiExiste()
                if (locales.isNotEmpty()) {
                    puntosCargados = locales
                    desdeCacheLocal = true
                    _estado.value = construirEstadoListo()
                    sincronizarCatalogoRemoto()
                } else {
                    _estado.value = EstadoMapa.Cargando
                    val resultado = consultarRemoto()
                    _estado.value =
                        when {
                            // TC-07: falla de consulta → error con reintento.
                            resultado.isFailure -> EstadoMapa.Error
                            // TC-06: consulta exitosa sin resultados → sin puntos disponibles.
                            resultado.getOrNull().isNullOrEmpty() -> EstadoMapa.SinPuntos
                            else -> {
                                puntosCargados = resultado.getOrThrow()
                                desdeCacheLocal = puntosRepository.operandoDesdeCacheLocal
                                construirEstadoListo()
                            }
                        }
                }
            }
    }

    /**
     * Reintenta sincronizar en segundo plano cuando el mapa opera desde caché
     * local (al volver a `ON_RESUME` o al pulsar el chip sin conexión).
     */
    fun resincronizarSiEsNecesario(forzar: Boolean = false) {
        val estadoActual = _estado.value as? EstadoMapa.Listo ?: return
        if (!estadoActual.desdeCacheLocal) return
        if (forzar) {
            if (peticionRemotaEnCurso) return
            cargaActiva?.cancel()
        } else if (cargaActiva?.isActive == true) {
            return
        }
        cargaActiva = viewModelScope.launch { sincronizarCatalogoRemoto() }
    }

    private suspend fun cargarLocalSiExiste(): List<PuntoCritico> =
        puntosRepository.obtenerPuntosLocales(comuna = COMUNA_PILOTO)

    private suspend fun sincronizarCatalogoRemoto() {
        val esperasMs = listOf(0L) + REINTENTOS_BACKOFF_MS
        for (esperaMs in esperasMs) {
            if (esperaMs > 0L) {
                delay(esperaMs)
            }
            val resultado = consultarRemoto()
            val exitoRemoto = resultado.isSuccess && !puntosRepository.operandoDesdeCacheLocal
            if (exitoRemoto) {
                val puntos = resultado.getOrThrow()
                if (puntos.isEmpty()) {
                    _estado.value = EstadoMapa.SinPuntos
                } else {
                    puntosCargados = puntos
                    desdeCacheLocal = false
                    _estado.value = construirEstadoListo()
                }
                return
            }
        }
    }

    private suspend fun consultarRemoto(): Result<List<PuntoCritico>> {
        peticionRemotaEnCurso = true
        return try {
            puntosRepository.obtenerPuntos(comuna = COMUNA_PILOTO)
        } finally {
            peticionRemotaEnCurso = false
        }
    }

    /**
     * Alterna la selección de un [NivelRiesgo] en el multifiltro del mapa (`null` = Todos).
     * Si al seleccionar quedan activos todos los niveles, normaliza a `Todos` (`emptySet()`).
     */
    fun seleccionarFiltroNivel(nivel: NivelRiesgo?) {
        if (_estado.value !is EstadoMapa.Listo) return
        filtrosActuales =
            if (nivel == null) {
                emptySet()
            } else {
                val actualizados =
                    if (nivel in filtrosActuales) {
                        filtrosActuales - nivel
                    } else {
                        filtrosActuales + nivel
                    }
                if (actualizados.size == NivelRiesgo.entries.size) emptySet() else actualizados
            }
        _estado.value = construirEstadoListo()
    }

    private fun construirEstadoListo(): EstadoMapa.Listo {
        val filtrados =
            if (filtrosActuales.isEmpty()) {
                puntosCargados
            } else {
                puntosCargados.filter { it.nivelRiesgo in filtrosActuales }
            }
        return EstadoMapa.Listo(
            puntos = filtrados,
            desdeCacheLocal = desdeCacheLocal,
            filtrosNivel = filtrosActuales,
            puntosTotales = puntosCargados,
        )
    }

    private companion object {
        /** RB-1: la capa pública se consulta para la zona piloto. */
        const val COMUNA_PILOTO = "Concepción"

        /** Backoff controlado para tolerar *cold start* en Render (máximo 3 intentos). */
        val REINTENTOS_BACKOFF_MS = listOf(4_000L, 10_000L)
    }
}
