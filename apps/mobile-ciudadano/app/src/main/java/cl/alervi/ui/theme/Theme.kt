package cl.alervi.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable

/**
 * Tema Material 3 de ALERVI (institucional claro).
 *
 * Se aplica SIEMPRE el esquema claro con la paleta oficial del Frontend Web
 * (`apps/web-municipal/src/app/globals.css`). El parametro [contenidoOscuro] se
 * conserva solo por compatibilidad de firma y ya no altera el resultado.
 *
 * La tipografía se define en `sp` y sin alturas fijas: el escalado de texto
 * del sistema se respeta (E1 §4.4, TalkBack y texto ampliado).
 */
private val EsquemaClaro =
    lightColorScheme(
        primary = PrimarioAlervi,
        onPrimary = SuperficieAlervi,
        primaryContainer = FondoSeleccionado,
        onPrimaryContainer = TituloAlervi,
        secondary = PrimarioHover,
        onSecondary = SuperficieAlervi,
        secondaryContainer = FondoSeleccionado,
        onSecondaryContainer = TituloAlervi,
        tertiary = InfoTexto,
        onTertiary = SuperficieAlervi,
        tertiaryContainer = InfoFondo,
        onTertiaryContainer = TituloAlervi,
        background = FondoAlervi,
        onBackground = TextoPrincipal,
        surface = SuperficieAlervi,
        onSurface = TextoPrincipal,
        surfaceVariant = SuperficieAtenuada,
        onSurfaceVariant = TextoSecundario,
        surfaceDim = SuperficieAtenuada,
        surfaceBright = SuperficieAlervi,
        surfaceContainerLowest = SuperficieAlervi,
        surfaceContainerLow = SuperficieAtenuada,
        surfaceContainer = SuperficieAtenuada,
        surfaceContainerHigh = SuperficieAtenuada,
        surfaceContainerHighest = SuperficieAtenuada,
        outline = BordeAlervi,
        outlineVariant = BordeControl,
        error = RiesgoCritico,
        onError = SuperficieAlervi,
        errorContainer = RiesgoCriticoFondo,
        onErrorContainer = RiesgoCritico,
    )

@Composable
fun AlerviTheme(
    contenidoOscuro: Boolean = false,
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = EsquemaClaro,
        typography = TipografiaAlervi,
        content = content,
    )
}
