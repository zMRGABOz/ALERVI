package cl.alervi.ui.pantallas

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Check
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import cl.alervi.R
import cl.alervi.data.local.RegistroConsentimiento
import cl.alervi.domain.model.UmbralAlertaSeveridad
import cl.alervi.ui.components.CabeceraPantalla
import cl.alervi.ui.components.PuntoEstado
import cl.alervi.ui.components.TarjetaAlervi
import cl.alervi.ui.components.TituloSeccion
import cl.alervi.ui.estado.EstadoConfiguracion
import cl.alervi.ui.estado.EstadoPermisoUbicacion
import cl.alervi.ui.theme.AlerviTheme
import cl.alervi.ui.theme.BordeAlervi
import cl.alervi.ui.theme.BordeControl
import cl.alervi.ui.theme.ExitoTexto
import cl.alervi.ui.theme.FondoAlervi
import cl.alervi.ui.theme.PrimarioAlervi
import cl.alervi.ui.theme.RiesgoCritico
import cl.alervi.ui.theme.SuperficieAlervi
import cl.alervi.ui.theme.TextoPrincipal
import cl.alervi.ui.theme.TextoSecundario
import cl.alervi.ui.util.Formato

/**
 * Pantalla 06 · Configuración (mock 06).
 *
 * Estado del sistema según el permiso de ubicación (TC-27: sin prometer
 * monitoreo cuando falta el permiso; RB-1 piloto Concepción; RB-14 sesión),
 * un ÚNICO switch maestro de alertas (sin switches
 * separados visual/sonoro), selector de umbral de severidad pre-viaje
 * (ADR-005, RD-04, RB-6), fecha del consentimiento registrado (§5.3),
 * acceso a la política de privacidad y «Sobre ALERVI» (RB-6).
 */
@Composable
fun ConfiguracionScreen(
    estado: EstadoConfiguracion,
    onAlternarAlertas: (Boolean) -> Unit,
    onAbrirPrivacidad: () -> Unit,
    onVolver: () -> Unit,
    modifier: Modifier = Modifier,
    onCambiarUmbralSeveridad: (UmbralAlertaSeveridad) -> Unit = {},
    onAlternarAtenuarAdvertidos: (Boolean) -> Unit = {},
    onReiniciarSesionAlertas: () -> Unit = {},
) {
    Column(
        modifier =
            modifier
                .fillMaxSize()
                .background(FondoAlervi)
                .statusBarsPadding()
                .verticalScroll(rememberScrollState()),
    ) {
        CabeceraPantalla(
            titulo = stringResource(R.string.configuracion_cabecera),
            onVolver = onVolver,
        )
        Column(modifier = Modifier.padding(20.dp)) {
            TituloSeccion(texto = stringResource(R.string.configuracion_seccion_estado))
            Spacer(Modifier.height(12.dp))
            TarjetaEstadoSistema(estado = estado)
            Spacer(Modifier.height(24.dp))
            TituloSeccion(texto = stringResource(R.string.configuracion_seccion_preferencias))
            Spacer(Modifier.height(12.dp))
            TarjetaPreferencias(
                estado = estado,
                onAlternarAlertas = onAlternarAlertas,
                onCambiarUmbralSeveridad = onCambiarUmbralSeveridad,
                onAlternarAtenuarAdvertidos = onAlternarAtenuarAdvertidos,
                onReiniciarSesionAlertas = onReiniciarSesionAlertas,
            )
            Spacer(Modifier.height(24.dp))
            FilaEnlacePrivacidad(onAbrirPrivacidad = onAbrirPrivacidad)
            Spacer(Modifier.height(24.dp))
            TituloSeccion(texto = stringResource(R.string.configuracion_seccion_sobre))
            Spacer(Modifier.height(12.dp))
            TarjetaSobreAlervi()
        }
    }
}

/**
 * Estado del sistema. Nunca se afirma monitoreo si el permiso falta (TC-27);
 * la sesión solo se declara activa cuando lo está (RB-14).
 */
@Composable
private fun TarjetaEstadoSistema(estado: EstadoConfiguracion) {
    val (colorPunto, titulo, lineas) =
        when (estado.permiso) {
            EstadoPermisoUbicacion.CONCEDIDO ->
                Triple(
                    ExitoTexto,
                    stringResource(R.string.configuracion_ubicacion_concedida),
                    listOf(
                        stringResource(R.string.configuracion_piloto),
                        stringResource(
                            if (estado.alertasActivas) {
                                R.string.configuracion_sesion_activa
                            } else {
                                R.string.configuracion_sesion_inactiva
                            },
                        ),
                    ),
                )

            EstadoPermisoUbicacion.NO_SOLICITADO ->
                Triple(
                    TextoSecundario,
                    stringResource(R.string.configuracion_ubicacion_no_solicitada),
                    listOf(
                        stringResource(R.string.configuracion_ubicacion_no_solicitada_detalle),
                    ),
                )

            EstadoPermisoUbicacion.DENEGADO ->
                Triple(
                    RiesgoCritico,
                    stringResource(R.string.configuracion_ubicacion_denegada),
                    listOf(
                        stringResource(R.string.configuracion_ubicacion_denegada_detalle),
                        stringResource(R.string.configuracion_piloto),
                    ),
                )
        }
    TarjetaAlervi(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                PuntoEstado(color = colorPunto, tamano = 12.dp)
                Spacer(Modifier.width(10.dp))
                Text(
                    text = titulo,
                    style = MaterialTheme.typography.titleMedium,
                    color = TextoPrincipal,
                )
            }
            lineas.forEach { linea ->
                Text(
                    text = linea,
                    style = MaterialTheme.typography.bodySmall,
                    color = TextoSecundario,
                    modifier = Modifier.padding(start = 22.dp),
                )
            }
        }
    }
}

/**
 * Preferencias de monitoreo (RB-14), umbral pre-viaje (ADR-005, RD-04),
 * atenuación visual de puntos ya advertidos y reinicio de sesión en RAM.
 */
@Composable
private fun TarjetaPreferencias(
    estado: EstadoConfiguracion,
    onAlternarAlertas: (Boolean) -> Unit,
    onCambiarUmbralSeveridad: (UmbralAlertaSeveridad) -> Unit,
    onAlternarAtenuarAdvertidos: (Boolean) -> Unit,
    onReiniciarSesionAlertas: () -> Unit,
) {
    TarjetaAlervi(modifier = Modifier.fillMaxWidth()) {
        Column {
            FilaSwitchPreferencia(
                titulo = stringResource(R.string.configuracion_alertas_titulo),
                detalle = stringResource(R.string.configuracion_alertas_detalle),
                activado = estado.alertasActivas,
                onAlternar = onAlternarAlertas,
            )
            HorizontalDivider(
                color = BordeAlervi,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            Column(modifier = Modifier.padding(16.dp)) {
                Text(
                    text = stringResource(R.string.configuracion_umbral_titulo),
                    style = MaterialTheme.typography.titleSmall,
                    color = TextoPrincipal,
                )
                Spacer(Modifier.height(8.dp))
                OpcionUmbralSeveridad(
                    titulo = stringResource(R.string.configuracion_umbral_critico_alto),
                    detalle = stringResource(R.string.configuracion_umbral_critico_alto_detalle),
                    seleccionado = estado.umbralSeveridad == UmbralAlertaSeveridad.CRITICO_Y_ALTO,
                    onClick = { onCambiarUmbralSeveridad(UmbralAlertaSeveridad.CRITICO_Y_ALTO) },
                )
                OpcionUmbralSeveridad(
                    titulo = stringResource(R.string.configuracion_umbral_solo_critico),
                    detalle = stringResource(R.string.configuracion_umbral_solo_critico_detalle),
                    seleccionado = estado.umbralSeveridad == UmbralAlertaSeveridad.SOLO_CRITICO,
                    onClick = { onCambiarUmbralSeveridad(UmbralAlertaSeveridad.SOLO_CRITICO) },
                )
                OpcionUmbralSeveridad(
                    titulo = stringResource(R.string.configuracion_umbral_todos),
                    detalle = stringResource(R.string.configuracion_umbral_todos_detalle),
                    seleccionado = estado.umbralSeveridad == UmbralAlertaSeveridad.TODOS,
                    onClick = { onCambiarUmbralSeveridad(UmbralAlertaSeveridad.TODOS) },
                )
                Spacer(Modifier.height(8.dp))
                Text(
                    text = stringResource(R.string.configuracion_umbral_nota_rb6),
                    style = MaterialTheme.typography.bodySmall,
                    color = TextoSecundario,
                )
            }
            HorizontalDivider(
                color = BordeAlervi,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            FilaSwitchPreferencia(
                titulo = stringResource(R.string.configuracion_atenuar_advertidos_titulo),
                detalle = stringResource(R.string.configuracion_atenuar_advertidos_detalle),
                activado = estado.atenuarPuntosAdvertidos,
                onAlternar = onAlternarAtenuarAdvertidos,
            )
            HorizontalDivider(
                color = BordeAlervi,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            BloqueReinicioSesion(
                alertasActivas = estado.alertasActivas,
                cantidadAdvertidos = estado.cantidadPuntosAdvertidos,
                onReiniciarSesionAlertas = onReiniciarSesionAlertas,
            )
            estado.consentimiento?.let { consentimiento ->
                HorizontalDivider(
                    color = BordeAlervi,
                    modifier = Modifier.padding(horizontal = 16.dp),
                )
                Row(
                    modifier = Modifier.padding(16.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.Filled.Check,
                        contentDescription = null,
                        tint = ExitoTexto,
                    )
                    Spacer(Modifier.width(10.dp))
                    Text(
                        text =
                            stringResource(
                                R.string.configuracion_consentimiento_formato,
                                Formato.fechaHora(consentimiento.fechaMs),
                            ),
                        style = MaterialTheme.typography.bodySmall,
                        color = TextoSecundario,
                    )
                }
            }
        }
    }
}

@Composable
private fun FilaSwitchPreferencia(
    titulo: String,
    detalle: String,
    activado: Boolean,
    onAlternar: (Boolean) -> Unit,
) {
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .toggleable(
                    value = activado,
                    role = Role.Switch,
                    onValueChange = onAlternar,
                )
                .heightIn(min = 56.dp)
                .padding(16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = titulo,
                style = MaterialTheme.typography.titleMedium,
                color = TextoPrincipal,
            )
            Text(
                text = detalle,
                style = MaterialTheme.typography.bodySmall,
                color = TextoSecundario,
            )
        }
        Spacer(Modifier.width(16.dp))
        Switch(
            checked = activado,
            onCheckedChange = null,
            colors =
                SwitchDefaults.colors(
                    checkedThumbColor = SuperficieAlervi,
                    checkedTrackColor = PrimarioAlervi,
                    checkedBorderColor = PrimarioAlervi,
                    uncheckedThumbColor = BordeControl,
                    uncheckedTrackColor = SuperficieAlervi,
                    uncheckedBorderColor = BordeControl,
                ),
        )
    }
}

@Composable
private fun BloqueReinicioSesion(
    alertasActivas: Boolean,
    cantidadAdvertidos: Int,
    onReiniciarSesionAlertas: () -> Unit,
) {
    val textoConteo =
        if (cantidadAdvertidos == 0) {
            stringResource(R.string.configuracion_sesion_advertidos_ninguno)
        } else {
            pluralStringResource(
                R.plurals.configuracion_sesion_advertidos_conteo,
                cantidadAdvertidos,
                cantidadAdvertidos,
            )
        }
    val habilitado = alertasActivas && cantidadAdvertidos > 0
    Column(
        modifier = Modifier.padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(
            text = textoConteo,
            style = MaterialTheme.typography.bodyMedium,
            color = TextoPrincipal,
        )
        OutlinedButton(
            onClick = onReiniciarSesionAlertas,
            enabled = habilitado,
            modifier =
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 48.dp),
            shape = RoundedCornerShape(12.dp),
            colors =
                ButtonDefaults.outlinedButtonColors(
                    containerColor = SuperficieAlervi,
                    contentColor = PrimarioAlervi,
                ),
            border = BorderStroke(1.dp, if (habilitado) PrimarioAlervi else BordeAlervi),
        ) {
            Text(
                text = stringResource(R.string.configuracion_reiniciar_sesion_boton),
                style = MaterialTheme.typography.labelLarge,
            )
        }
        Text(
            text = stringResource(R.string.configuracion_reiniciar_sesion_detalle),
            style = MaterialTheme.typography.bodySmall,
            color = TextoSecundario,
        )
    }
}

@Composable
private fun OpcionUmbralSeveridad(
    titulo: String,
    detalle: String,
    seleccionado: Boolean,
    onClick: () -> Unit,
) {
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .selectable(
                    selected = seleccionado,
                    role = Role.RadioButton,
                    onClick = onClick,
                )
                .padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        RadioButton(
            selected = seleccionado,
            onClick = null,
            colors =
                RadioButtonDefaults.colors(
                    selectedColor = PrimarioAlervi,
                    unselectedColor = TextoSecundario,
                ),
        )
        Spacer(Modifier.width(10.dp))
        Column {
            Text(
                text = titulo,
                style = MaterialTheme.typography.bodyMedium,
                color = TextoPrincipal,
            )
            Text(
                text = detalle,
                style = MaterialTheme.typography.bodySmall,
                color = TextoSecundario,
            )
        }
    }
}

@Composable
private fun FilaEnlacePrivacidad(onAbrirPrivacidad: () -> Unit) {
    TarjetaAlervi(modifier = Modifier.fillMaxWidth()) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .heightIn(min = 56.dp)
                    .clickable(role = Role.Button, onClick = onAbrirPrivacidad)
                    .padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = stringResource(R.string.configuracion_privacidad),
                style = MaterialTheme.typography.titleMedium,
                color = TextoPrincipal,
                modifier = Modifier.weight(1f),
            )
            Icon(
                imageVector = Icons.AutoMirrored.Filled.KeyboardArrowRight,
                contentDescription = null,
                tint = TextoSecundario,
            )
        }
    }
}

/** «Sobre ALERVI»: carácter relativo del índice (RB-6) y aviso de ausencia. */
@Composable
private fun TarjetaSobreAlervi() {
    TarjetaAlervi(modifier = Modifier.fillMaxWidth()) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(
                text = stringResource(R.string.aviso_rb6),
                style = MaterialTheme.typography.bodySmall,
                color = TextoSecundario,
            )
            HorizontalDivider(color = BordeAlervi)
            Text(
                text = stringResource(R.string.aviso_ausencia_alerta),
                style = MaterialTheme.typography.bodySmall,
                color = TextoSecundario,
            )
        }
    }
}

@Preview(showBackground = true, backgroundColor = 0xFFF4F6F8)
@Composable
private fun ConfiguracionScreenPreview() {
    AlerviTheme {
        ConfiguracionScreen(
            estado =
                EstadoConfiguracion(
                    permiso = EstadoPermisoUbicacion.CONCEDIDO,
                    alertasActivas = true,
                    consentimiento =
                        RegistroConsentimiento.Consentimiento(
                            versionTexto = RegistroConsentimiento.VERSION_TEXTO_ACTUAL,
                            fechaMs = 1_762_300_000_000L,
                        ),
                ),
            onAlternarAlertas = {},
            onAbrirPrivacidad = {},
            onVolver = {},
        )
    }
}
