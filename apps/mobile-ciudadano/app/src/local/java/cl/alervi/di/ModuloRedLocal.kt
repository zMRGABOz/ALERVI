package cl.alervi.di

import cl.alervi.BuildConfig
import cl.alervi.data.api.AlertasApi
import cl.alervi.data.api.HealthApi
import cl.alervi.data.api.PublicoApi
import cl.alervi.data.repository.AlertasRepository
import cl.alervi.data.repository.PuntosRepository
import cl.alervi.data.repository.remote.RemoteAlertasRepository
import cl.alervi.data.repository.remote.RemotePuntosRepository
import cl.alervi.domain.model.AlertCheckConstants
import dagger.Binds
import dagger.Module
import dagger.Provides
import dagger.hilt.InstallIn
import dagger.hilt.components.SingletonComponent
import java.util.concurrent.TimeUnit
import javax.inject.Qualifier
import javax.inject.Singleton
import kotlinx.serialization.json.Json
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import retrofit2.Retrofit
import retrofit2.converter.kotlinx.serialization.asConverterFactory

@Qualifier
@Retention(AnnotationRetention.BINARY)
annotation class ClienteAlertas

@Qualifier
@Retention(AnnotationRetention.BINARY)
annotation class ClienteCatalogo

/**
 * Flavor `local`: red contra `BuildConfig.BASE_URL` (por defecto `http://10.0.2.2:8000/`
 * en Docker local o Render en compilaciones con `local.properties`).
 *
 * Clientes separados por responsabilidad:
 * - `@ClienteAlertas` (`AlertasApi`): timeout estricto de 3 s (`R-8` para `POST /api/v1/alerts`).
 * - `@ClienteCatalogo` (`PublicoApi`, `HealthApi`): timeouts tolerantes a *cold start*
 *   y descarga del catálogo público (~1,1 MB GeoJSON).
 *
 * SIN interceptor de logging: `RNF-S-8` prohíbe coordenadas en Logcat.
 */
@Module
@InstallIn(SingletonComponent::class)
object ModuloRedLocal {

    @Provides
    @Singleton
    @ClienteAlertas
    fun proveerOkHttpAlertas(): OkHttpClient =
        OkHttpClient
            .Builder()
            .connectTimeout(AlertCheckConstants.TIMEOUT_ALERTAS_MS, TimeUnit.MILLISECONDS)
            .readTimeout(AlertCheckConstants.TIMEOUT_ALERTAS_MS, TimeUnit.MILLISECONDS)
            .writeTimeout(AlertCheckConstants.TIMEOUT_ALERTAS_MS, TimeUnit.MILLISECONDS)
            .callTimeout(AlertCheckConstants.TIMEOUT_ALERTAS_MS, TimeUnit.MILLISECONDS) // R-8: fallback local a los 3 s
            .build()

    @Provides
    @Singleton
    @ClienteCatalogo
    fun proveerOkHttpCatalogo(): OkHttpClient =
        OkHttpClient
            .Builder()
            .connectTimeout(TIMEOUT_CATALOGO_CONEXION_S, TimeUnit.SECONDS)
            .readTimeout(TIMEOUT_CATALOGO_LECTURA_S, TimeUnit.SECONDS)
            .writeTimeout(TIMEOUT_CATALOGO_ESCRITURA_S, TimeUnit.SECONDS)
            .callTimeout(TIMEOUT_CATALOGO_LLAMADA_S, TimeUnit.SECONDS)
            .build()

    @Provides
    @Singleton
    @ClienteAlertas
    fun proveerRetrofitAlertas(
        @ClienteAlertas client: OkHttpClient,
        json: Json,
    ): Retrofit = construirRetrofit(client, json)

    @Provides
    @Singleton
    @ClienteCatalogo
    fun proveerRetrofitCatalogo(
        @ClienteCatalogo client: OkHttpClient,
        json: Json,
    ): Retrofit = construirRetrofit(client, json)

    @Provides
    @Singleton
    fun proveerPublicoApi(
        @ClienteCatalogo retrofit: Retrofit,
    ): PublicoApi = retrofit.create(PublicoApi::class.java)

    @Provides
    @Singleton
    fun proveerAlertasApi(
        @ClienteAlertas retrofit: Retrofit,
    ): AlertasApi = retrofit.create(AlertasApi::class.java)

    @Provides
    @Singleton
    fun proveerHealthApi(
        @ClienteCatalogo retrofit: Retrofit,
    ): HealthApi = retrofit.create(HealthApi::class.java)

    private fun construirRetrofit(
        client: OkHttpClient,
        json: Json,
    ): Retrofit =
        Retrofit
            .Builder()
            .baseUrl(BuildConfig.BASE_URL)
            .client(client)
            .addConverterFactory(json.asConverterFactory("application/json".toMediaType()))
            .build()

    private const val TIMEOUT_CATALOGO_CONEXION_S = 15L
    private const val TIMEOUT_CATALOGO_LECTURA_S = 20L
    private const val TIMEOUT_CATALOGO_ESCRITURA_S = 15L
    private const val TIMEOUT_CATALOGO_LLAMADA_S = 25L
}

@Module
@InstallIn(SingletonComponent::class)
abstract class ModuloRepositoriosLocal {
    @Binds
    @Singleton
    abstract fun puntosRepository(impl: RemotePuntosRepository): PuntosRepository

    @Binds
    @Singleton
    abstract fun alertasRepository(impl: RemoteAlertasRepository): AlertasRepository
}
