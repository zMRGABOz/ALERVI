package cl.alervi.data.local

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.stringPreferencesKey
import androidx.datastore.preferences.preferencesDataStore
import cl.alervi.domain.model.UmbralAlertaSeveridad
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

private val Context.dataStorePreferenciasAlertas: DataStore<Preferences> by preferencesDataStore(
    name = "preferencias_alertas_alervi",
)

/**
 * Preferencias locales pre-viaje para el filtrado de severidad y visualización
 * de puntos ya advertidos (ADR-005, RD-04, RB-6).
 *
 * RNF-S-8: solo almacena claves enum/booleanas;
 * jamás persiste coordenadas ni identificadores personales.
 */
class PreferenciasAlertas(
    private val dataStore: DataStore<Preferences>,
) {
    /** Flujo reactivo del umbral de severidad configurado (por defecto [UmbralAlertaSeveridad.CRITICO_Y_ALTO]). */
    val flujoUmbral: Flow<UmbralAlertaSeveridad> =
        dataStore.data.map { prefs ->
            UmbralAlertaSeveridad.desdeClave(prefs[CLAVE_UMBRAL_SEVERIDAD])
        }

    /** Flujo reactivo que indica si los puntos ya advertidos en la sesión se atenúan en el mapa. */
    val flujoAtenuarAdvertidos: Flow<Boolean> =
        dataStore.data.map { prefs ->
            prefs[CLAVE_ATENUAR_ADVERTIDOS] ?: false
        }

    /** Actualiza el umbral de severidad pre-viaje. */
    suspend fun actualizarUmbral(umbral: UmbralAlertaSeveridad) {
        dataStore.edit { prefs ->
            prefs[CLAVE_UMBRAL_SEVERIDAD] = umbral.name
        }
    }

    /** Activa o desactiva la atenuación visual de puntos ya advertidos en el mapa. */
    suspend fun actualizarAtenuarAdvertidos(atenuar: Boolean) {
        dataStore.edit { prefs ->
            prefs[CLAVE_ATENUAR_ADVERTIDOS] = atenuar
        }
    }

    /** Lectura puntual del umbral vigente. */
    suspend fun umbralActual(): UmbralAlertaSeveridad = flujoUmbral.first()

    /** Lectura puntual de si se atenúan en el mapa los puntos ya advertidos. */
    suspend fun atenuarAdvertidosActual(): Boolean = flujoAtenuarAdvertidos.first()

    companion object {
        val CLAVE_UMBRAL_SEVERIDAD = stringPreferencesKey("umbral_alerta_severidad")
        val CLAVE_ATENUAR_ADVERTIDOS = booleanPreferencesKey("atenuar_puntos_advertidos")

        fun desdeContexto(context: Context): PreferenciasAlertas =
            PreferenciasAlertas(context.dataStorePreferenciasAlertas)
    }
}
