package cl.alervi.ui.theme

import androidx.compose.ui.graphics.Color

/**
 * Paleta normativa de ALERVI (tema institucional claro).
 *
 * Fuente de verdad: `apps/web-municipal/src/app/globals.css` y
 * `apps/web-municipal/src/config/risk-levels.ts`. La app movil reutiliza la
 * misma estetica clara, sobria y de alto contraste que el Frontend Web; no se
 * inventan tonos fuera de estos tokens.
 *
 * Se conservan los nombres historicos de las constantes (FondoAlervi,
 * TextoPrincipalSuave, Teal*, ...) para no romper las pantallas que aun no se
 * refactorizan; solo cambian sus valores a los del sistema web.
 */

// Fondo y superficies.
val FondoAlervi = Color(0xFFF4F6F8)
val SuperficieAlervi = Color(0xFFFFFFFF)
val SuperficieAtenuada = Color(0xFFF8FAFC)
val BordeAlervi = Color(0xFFD6DEE8)
val BordeControl = Color(0xFF7B8794)

// Titulos y acentos institucionales.
val TituloAlervi = Color(0xFF17324D)
val PrimarioAlervi = Color(0xFF245A81)
val PrimarioHover = Color(0xFF1B4564)
val FondoSeleccionado = Color(0xFFE8EFF7)

// Acento heredado: se mantienen los nombres y apuntan al primario institucional
// para no romper los usos existentes en las pantallas pendientes de refactoring.
val TealAcento = PrimarioAlervi
val TealClaro = PrimarioAlervi
val TealActivo = PrimarioAlervi

// Texto.
val TextoPrincipal = Color(0xFF1F2937)
val TextoPrincipalSuave = Color(0xFF526173)
val TextoSecundario = Color(0xFF526173)

// Estados.
val ExitoTexto = Color(0xFF206044)
val ExitoFondo = Color(0xFFEDF7F0)
val InfoTexto = Color(0xFF245A81)
val InfoFondo = Color(0xFFEAF2F8)

// Niveles de riesgo (enum `nivel_riesgo` de openapi.yaml).
// Texto/badge: color de alto contraste que se dibuja sobre el fondo pastel.
val RiesgoCritico = Color(0xFF8B1E3F)
val RiesgoAlto = Color(0xFFB93815)
val RiesgoMedio = Color(0xFF765A00)
val RiesgoBajo = Color(0xFF0369A1)

// Fondos pastel de las pastillas de riesgo (identicas a `RiskBadge.tsx`).
val RiesgoCriticoFondo = Color(0xFFFFF1F2)
val RiesgoAltoFondo = Color(0xFFFFF4ED)
val RiesgoMedioFondo = Color(0xFFFFFBE6)
val RiesgoBajoFondo = Color(0xFFF0F9FF)

// Colores de marcador para el mapa (Fase 2 los consume en MapLibre).
val RiesgoCriticoMarcador = Color(0xFF8B1E3F)
val RiesgoAltoMarcador = Color(0xFFD9481B)
val RiesgoMedioMarcador = Color(0xFFDDAA11)
val RiesgoBajoMarcador = Color(0xFF0369A1)
val RiesgoAdvertidoMarcador = Color(0xFF6B7280)
