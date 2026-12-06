#!/usr/bin/env bash
set -euo pipefail

# Simula un vehiculo recorriendo una calzada real de Concepcion (Calle Lincoyan,
# rumbo ~333.9 deg NNO) mediante `adb emu geo fix` con velocidad convertida a
# nudos (1 m/s = 1.9438445 kt) para que `FusedLocationProviderClient` reciba
# velocidad y calcule el rumbo real del desplazamiento (OP-1, R5-C4).
#
# Nota tecnica: `adb emu geo nmea` es aceptado con OK por el socket de QEMU,
# pero en imagenes Android API 34+ el HAL GNSS puede descartar paquetes NMEA
# sinteticos sin mover el proveedor GPS/Fused; `geo fix` si actualiza ambos.
#
# Modos de uso:
#   ./simular_ruta_concepcion.sh                  # Recorrido por calzada real (~54 km/h = 15 m/s)
#   ./simular_ruta_concepcion.sh --congestion     # Vehiculo detenido/lento (0,5 m/s -> RB-13 suprime)
#   ./simular_ruta_concepcion.sh --alejamiento    # Trayectoria divergente al norte de #616 -> RB-13 suprime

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

# Vector unitario de la calzada real en Concepcion (rumbo ~333.9 deg NNO):
# Por cada paso de 15 m: dLat = +0.0001200, dLon = -0.0000765
LAT_INICIAL=-36.829478
LON_INICIAL=-73.052640
DLAT_15M=0.0001200
DLON_15M=-0.0000765
RUMBO_NNO=333.9

case "${MODO}" in
    ruta|--ruta)
        echo "================================================================="
        echo "ALERVI Demo GPS (OP-1) - Emulador ${EMULADOR_SERIAL}"
        echo "Calzada real Concepcion (Lincoyan NNO, ~54 km/h, rumbo ${RUMBO_NNO} deg)"
        echo "Objetivo 1: Punto #524 (ALTO, sector Lincoyan / Barros Arana)"
        echo "Objetivo 2: Punto #457 (CRITICO, sector Lincoyan Norte)"
        echo "Archivo GPX equivalente: ${GPX_FILE}"
        echo "================================================================="
        # Ancla inicial a baja velocidad (< 1.38 m/s) para alinear el filtro
        # de rumbo del FusedLocationProviderClient tras saltos previos.
        for j in 2 1; do
            LAT_PRE=$(python3 -c "print(f'{${LAT_INICIAL} - ${j} * ${DLAT_15M}:.6f}')")
            LON_PRE=$(python3 -c "print(f'{${LON_INICIAL} - ${j} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT_PRE}" "${LON_PRE}" "0.5"
            sleep 0.5
        done

        PASOS=34
        for ((i=0; i<PASOS; i++)); do
            LAT=$(python3 -c "print(f'{${LAT_INICIAL} + ${i} * ${DLAT_15M}:.6f}')")
            LON=$(python3 -c "print(f'{${LON_INICIAL} + ${i} * ${DLON_15M}:.6f}')")
            enviar_geo_fix "${LAT}" "${LON}" "15.0"
            printf "  [%02d/%02d] lon=%s lat=%s vel=15.0 m/s rumbo~%s deg\n" "$((i + 1))" "${PASOS}" "${LON}" "${LAT}" "${RUMBO_NNO}"
            sleep 1
        done
        # Detencion final: QEMU memoriza la ultima velocidad de `geo fix`; dejarla
        # en 0.0 m/s evita falsas alertas al reabrir la app estando detenido.
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        echo "Recorrido demo finalizado (vehiculo detenido en 0.0 m/s)."
        ;;
    --congestion)
        echo "Simulando congestion vehicular sobre la calzada Lincoyan (0.5 m/s)..."
        for ((i=0; i<8; i++)); do
            LAT=$(python3 -c "print(f'{-36.828500 + ${i} * 0.0000040:.6f}')")
            LON=$(python3 -c "print(f'{-73.053260 - ${i} * 0.0000025:.6f}')")
            enviar_geo_fix "${LAT}" "${LON}" "0.5"
            printf "  [%02d/08] lon=%s lat=%s vel=0.5 m/s (RB-13 debe suprimir)\n" "$((i + 1))" "${LON}" "${LAT}"
            sleep 1
        done
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        ;;
    --alejamiento)
        echo "Simulando trayectoria divergente alejandose hacia el norte de #616 (sector Lincoyan Sur)..."
        # Precalentamiento a 0.5 m/s (< 1.38 m/s) para alinear vector hacia el norte (0 deg)
        # saliendo desde 20 m al norte de #616 (ALTO, lat=-36.829908, lon=-73.052356).
        for j in 2 1; do
            LAT_PRE=$(python3 -c "print(f'{-36.829728 - ${j} * 0.0000400:.6f}')")
            enviar_geo_fix "${LAT_PRE}" "-73.052356" "0.5"
            sleep 0.5
        done

        for ((i=0; i<9; i++)); do
            LAT=$(python3 -c "print(f'{-36.829728 + ${i} * ${DLAT_15M}:.6f}')")
            LON="-73.052356"
            enviar_geo_fix "${LAT}" "${LON}" "15.0"
            printf "  [%02d/09] lon=%s lat=%s vel=15.0 m/s rumbo~0.0 deg (#616 queda atras, RB-13 debe suprimir)\n" "$((i + 1))" "${LON}" "${LAT}"
            sleep 1
        done
        enviar_geo_fix "${LAT}" "${LON}" "0.0"
        ;;
    *)
        echo "Uso: $0 [ruta | --congestion | --alejamiento]" >&2
        exit 2
        ;;
esac
