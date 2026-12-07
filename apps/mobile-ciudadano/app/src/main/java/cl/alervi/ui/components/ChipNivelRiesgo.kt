package cl.alervi.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import cl.alervi.R
import cl.alervi.domain.model.NivelRiesgo
import cl.alervi.ui.theme.colorDeNivel
import cl.alervi.ui.theme.fondoDeNivel

/**
 * Chip de nivel de riesgo (pantalla 04) idéntico a `RiskBadge.tsx` del web:
 * pastilla con fondo pastel y texto de alto contraste del mismo tono semántico
 * (`CRITICO` #8B1E3F, `ALTO` #B93815, `MEDIO` #765A00, `BAJO` #0369A1) más la
 * etiqueta textual «Riesgo {nivel}».
 *
 * E1 §4.4: el nivel NUNCA se comunica solo por color; el texto sobre el fondo
 * pastel mantiene un contraste holgado en los cuatro niveles.
 */
@Composable
fun ChipNivelRiesgo(
    nivel: NivelRiesgo,
    modifier: Modifier = Modifier,
) {
    val colorNivel = colorDeNivel(nivel)
    Surface(
        modifier = modifier,
        shape = RoundedCornerShape(percent = 50),
        color = fondoDeNivel(nivel),
        border = BorderStroke(1.dp, colorNivel.copy(alpha = 0.35f)),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 12.dp, vertical = 5.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier =
                    Modifier
                        .size(7.dp)
                        .background(color = colorNivel, shape = CircleShape),
            )
            Spacer(Modifier.width(6.dp))
            Text(
                text = stringResource(R.string.chip_riesgo_formato, nivel.etiqueta),
                style = MaterialTheme.typography.labelMedium,
                fontWeight = FontWeight.SemiBold,
                color = colorNivel,
            )
        }
    }
}
