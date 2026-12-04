package cl.alervi.data.local

import android.content.Context
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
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
 * Preferencias locales pre-viaje para el filtrado de severidad de alertas
 * de proximidad (ADR-005, RD-04, RB-6).
 *
 * RNF-S-8: solo almacena la clave del enum [UmbralAlertaSeveridad];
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

    /** Actualiza el umbral de severidad pre-viaje. */
    suspend fun actualizarUmbral(umbral: UmbralAlertaSeveridad) {
        dataStore.edit { prefs ->
            prefs[CLAVE_UMBRAL_SEVERIDAD] = umbral.name
        }
    }

    /** Lectura puntual del umbral vigente. */
    suspend fun umbralActual(): UmbralAlertaSeveridad = flujoUmbral.first()

    companion object {
        val CLAVE_UMBRAL_SEVERIDAD = stringPreferencesKey("umbral_alerta_severidad")

        fun desdeContexto(context: Context): PreferenciasAlertas =
            PreferenciasAlertas(context.dataStorePreferenciasAlertas)
    }
}
