#!/usr/bin/env bash
set -euo pipefail

# Simula un vehiculo recorriendo una calzada real de Concepcion (Av. Los Carrera,
# rumbo ~65.1 deg ENE) mediante `adb emu geo fix` con velocidad convertida a
# nudos (1 m/s = 1.9438445 kt) para evaluar el corredor lateral ADR-006 y las
# reglas RB-13 / RB-14 durante la demo en vivo (OP-1, R5-C4).
#
# Modos de uso:
#   ./simular_ruta_concepcion.sh                  # Av. Los Carrera ENE (~54 km/h = 15 m/s -> 5 alertas en eje)
#   ./simular_ruta_concepcion.sh --congestion     # Vehiculo detenido/lento (0,5 m/s -> RB-13 suprime)
#   ./simular_ruta_concepcion.sh --alejamiento    # Alejamiento WSW desde #549 -> RB-13 suprime
#   ./simular_ruta_concepcion.sh --paralela       # Calle Maipu (~113 m al SE, paralelo a Los Carrera -> ADR-006 suprime)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
GPX_FILE="${SCRIPT_DIR}/ruta_demo_concepcion.gpx"

if ! command -v adb >/dev/null 2>&1; then
    export PATH="$PATH:${HOME}/Android/Sdk/platform-tools"
fi

if ! command -v adb >/dev/null 2>&1; then
    echo "Error: no se encontro 'adb' en PATH ni en \$HOME/Android/Sdk/platform-tools." >&2
    exit 1
fi

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: se requiere 'python3' para calcular las coordenadas y nudos." >&2
    exit 1
fi

EMULADOR_SERIAL="${ANDROID_SERIAL:-}"
if [[ -z "${EMULADOR_SERIAL}" ]]; then
    EMULADOR_SERIAL="$(adb devices | awk 'NR>1 && $1 ~ /^emulator-/ && $2 == "device" {print $1; exit}')"
fi

if [[ -z "${EMULADOR_SERIAL}" ]]; then
    echo "Error: no hay ningun emulador Android activo en 'adb devices'." >&2
    echo "Sugerencia: abre tu AVD o importa '${GPX_FILE}' en Extended Controls > Location." >&2
    exit 1
fi

enviar_geo_fix() {
    local lat="$1"
    local lon="$2"
    local vel_mps="$3"
    local nudos
    nudos="$(python3 - "${vel_mps}" <<'PY'
import sys
print(f"{float(sys.argv[1]) * 1.9438444924406:.2f}")
PY
)"
    adb -s "${EMULADOR_SERIAL}" emu geo fix "${lon}" "${lat}" 15 5 "${nudos}" >/dev/null
}

MODO="${1:-ruta}"

# Eje recto Av. Los Carrera ENE (rumbo ~65.1 deg):
# Cada paso de 15 m: dLat = +0.0000595, dLon = +0.0001512
LAT_INICIAL=-36.826429
LON_INICIAL=-73.059627
DLAT_15M=0.0000595
DLON_15M=0.0001512
RUMBO_ENE=65.1

# Desplazamiento perpendicular hacia Calle Maipu (~113 m al SE de Av. Los Carrera)
DLAT_PARALELA=-0.0009360
DLON_PARALELA=0.0005000

case "${MODO}" in
    ruta|--ruta)
        echo "================================================================="
        echo "ALERVI Demo GPS (OP-1 / ADR-006) - Emulador ${EMULADOR_SERIAL}"
        echo "Calzada real Concepcion (Av. Los Carrera ENE, ~54 km/h, rumbo ${RUMBO_ENE} deg)"
        echo "Objetivos alineados en eje (d_perp <= 5.5 m):"
        echo "  #1031 (ALTO) -> #493 (CRITICO) -> #477 (ALTO) -> #457 (CRITICO) -> #442 (CRITICO)"
        echo "Archivo GPX equivalente: ${GPX_FILE}"
        echo "================================================================="
        # Ancla inicial a baja velocidad (< 1.38 m/s) para que RumboSobreTerreno
        # disponga de rumbo exacto desde el primer paso a 15 m/s.
        for j in 2 1; do
            LAT_PRE=$(python3 -c "print(f'{${LAT_INICIAL} - ${j} * ${DLAT_15M}:.6f}')")
            LON_PRE=$(python3 -c "print(f'{${LON_INICIAL} - ${j} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT_PRE}" "${LON_PRE}" "0.5"
            sleep 0.5
        done

        PASOS=38
        for ((i=0; i<PASOS; i++)); do
            LAT=$(python3 -c "print(f'{${LAT_INICIAL} + ${i} * ${DLAT_15M}:.6f}')")
            LON=$(python3 -c "print(f'{${LON_INICIAL} + ${i} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT}" "${LON}" "15.0"
            printf "  [%02d/%02d] lon=%s lat=%s vel=15.0 m/s rumbo~%s deg\n" "$((i + 1))" "${PASOS}" "${LON}" "${LAT}" "${RUMBO_ENE}"
            sleep 1
        done
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        echo "Recorrido demo finalizado (vehiculo detenido en 0.0 m/s)."
        ;;
    --paralela)
        echo "================================================================="
        echo "ALERVI Demo Negativa ADR-006 (Calle Paralela) - Emulador ${EMULADOR_SERIAL}"
        echo "Calle Maipu (~113 m al SE de Av. Los Carrera, rumbo ${RUMBO_ENE} deg, 15 m/s)"
        echo "Esperado: 0 alertas (todos los puntos de Los Carrera quedan fuera de w_max=45 m)"
        echo "================================================================="
        for j in 2 1; do
            LAT_PRE=$(python3 -c "print(f'{${LAT_INICIAL} + ${DLAT_PARALELA} - ${j} * ${DLAT_15M}:.6f}')")
            LON_PRE=$(python3 -c "print(f'{${LON_INICIAL} + ${DLON_PARALELA} - ${j} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT_PRE}" "${LON_PRE}" "0.5"
            sleep 0.5
        done

        PASOS=38
        for ((i=0; i<PASOS; i++)); do
            LAT=$(python3 -c "print(f'{${LAT_INICIAL} + ${DLAT_PARALELA} + ${i} * ${DLAT_15M}:.6f}')")
            LON=$(python3 -c "print(f'{${LON_INICIAL} + ${DLON_PARALELA} + ${i} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT}" "${LON}" "15.0"
            printf "  [%02d/%02d] lon=%s lat=%s vel=15.0 m/s rumbo~%s deg (ADR-006 debe suprimir)\n" "$((i + 1))" "${PASOS}" "${LON}" "${LAT}" "${RUMBO_ENE}"
            sleep 1
        done
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        echo "Recorrido por calle paralela finalizado."
        ;;
    --congestion)
        echo "Simulando congestion vehicular sobre Av. Los Carrera (0.5 m/s)..."
        for ((i=0; i<8; i++)); do
            LAT=$(python3 -c "print(f'{-36.825600 + ${i} * 0.0000020:.6f}')")
            LON=$(python3 -c "print(f'{-73.057500 + ${i} * 0.0000050:.6f}')")
            enviar_geo_fix "${LAT}" "${LON}" "0.5"
            printf "  [%02d/08] lon=%s lat=%s vel=0.5 m/s (RB-13 debe suprimir)\n" "$((i + 1))" "${LON}" "${LAT}"
            sleep 1
        done
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        ;;
    --alejamiento)
        echo "Simulando trayectoria divergente alejandose hacia el OSO desde #549..."
        for j in 2 1; do
            LAT_PRE=$(python3 -c "print(f'{-36.827024 + ${j} * 0.0000200:.6f}')")
            LON_PRE=$(python3 -c "print(f'{-73.060978 + ${j} * 0.0000500:.6f}')")
            enviar_geo_fix "${LAT_PRE}" "${LON_PRE}" "0.5"
            sleep 0.5
        done

        for ((i=0; i<9; i++)); do
            LAT=$(python3 -c "print(f'{-36.827024 - ${i} * ${DLAT_15M}:.6f}')")
            LON=$(python3 -c "print(f'{-73.060978 - ${i} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT}" "${LON}" "15.0"
            printf "  [%02d/09] lon=%s lat=%s vel=15.0 m/s rumbo~245.1 deg (#549 queda atras, RB-13 debe suprimir)\n" "$((i + 1))" "${LON}" "${LAT}"
            sleep 1
        done
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        ;;
    *)
        echo "Uso: $0 [ruta | --paralela | --congestion | --alejamiento]" >&2
        exit 2
        ;;
esac
