#!/usr/bin/env bash
set -euo pipefail

# ==============================================================================
# ALERVI -- Respaldo y Simulacro de Recuperacion (OP-3, RNF-D-2, RNF-D-3)
# ==============================================================================
# Ejecuta respaldo completo de PostgreSQL/PostGIS (`pg_dump -Fc` preservando
# permisos ACL/GRANT + roles de cluster con `pg_dumpall --roles-only`) y del
# directorio/volumen de fotografias de fichas (`/var/lib/alervi/fichas`).
#
# En modo simulacro, restaura sobre una base temporal limpia con codificacion
# UTF-8, valida conteo exacto de las 10 tablas, verifica acceso efectivo del rol
# `alervi_app` bajo RLS, comprueba la integridad del archivo tar de fotos y
# mide el RTO total.
#
# Variables configurables (o mediante .env):
#   DB_CONTAINER       (defecto: alervi-db)
#   BACKEND_CONTAINER  (defecto: alervi-backend)
#   PHOTOS_VOLUME      (defecto: alervi_fotos)
#   POSTGRES_USER      (defecto: alervi_user)
#   POSTGRES_DB        (defecto: alervi_db)
#   BACKEND_PORT       (defecto: 8000)
#   PHOTO_DIR          (defecto: /var/lib/alervi/fichas)
#   HEALTH_URL         (defecto: http://localhost:${BACKEND_PORT}/health)
#   BACKUP_DIR         (defecto: ${HOME}/.local/share/alervi/backups)
#
# Modos de uso:
#   ./backup_restore.sh                      # Respaldo + simulacro completo
#   ./backup_restore.sh --backup             # Solo genera respaldo (BD + roles + fotos)
#   ./backup_restore.sh --simulacro          # Respaldo + simulacro completo
#   ./backup_restore.sh --restore <dir>      # Restaura un respaldo real sobre BD y fotos
# ==============================================================================

umask 077

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"

# Parser seguro de .env: evita `source` directo ante CRLF o comentarios inline.
cargar_env_seguro() {
    local archivo_env="$1"
    [[ -f "${archivo_env}" ]] || return 0
    while IFS= read -r linea || [[ -n "${linea}" ]]; do
        linea="${linea%$'\r'}"
        [[ -z "${linea}" || "${linea}" =~ ^[[:space:]]*# ]] && continue
        if [[ "${linea}" =~ ^[[:space:]]*([A-Za-z_][A-Za-z0-9_]*)=(.*)$ ]]; then
            local clave="${BASH_REMATCH[1]}"
            local valor="${BASH_REMATCH[2]}"
            case "${clave}" in
                POSTGRES_USER|POSTGRES_DB|BACKEND_PORT|DB_CONTAINER|BACKEND_CONTAINER|PHOTOS_VOLUME|BACKUP_DIR|HEALTH_URL|PHOTO_DIR)
                    # Quita comillas exteriores simples/dobles o comentarios inline con espacio previo
                    valor="${valor%%[[:space:]]#*}"
                    valor="${valor#"${valor%%[![:space:]]*}"}"
                    valor="${valor%"${valor##*[![:space:]]}"}"
                    if [[ "${valor}" =~ ^\"(.*)\"$ || "${valor}" =~ ^\'(.*)\'$ ]]; then
                        valor="${BASH_REMATCH[1]}"
                    fi
                    if [[ -z "${!clave:-}" ]]; then
                        export "${clave}=${valor}"
                    fi
                    ;;
            esac
        fi
    done < "${archivo_env}"
}

cargar_env_seguro "${REPO_ROOT}/.env"

DB_CONTAINER="${DB_CONTAINER:-alervi-db}"
BACKEND_CONTAINER="${BACKEND_CONTAINER:-alervi-backend}"
PHOTOS_VOLUME="${PHOTOS_VOLUME:-alervi_fotos}"
PG_USER="${POSTGRES_USER:-alervi_user}"
PG_DB="${POSTGRES_DB:-alervi_db}"
BACKEND_PORT="${BACKEND_PORT:-8000}"
PHOTO_DIR="${PHOTO_DIR:-/var/lib/alervi/fichas}"
HEALTH_URL="${HEALTH_URL:-http://localhost:${BACKEND_PORT}/health}"
BACKUP_DIR="${BACKUP_DIR:-${HOME}/.local/share/alervi/backups}"

MODO="${1:---simulacro}"
RESTORE_SRC="${2:-}"

case "${MODO}" in
    --backup|--simulacro) ;;
    --restore)
        if [[ -z "${RESTORE_SRC}" || ! -d "${RESTORE_SRC}" ]]; then
            echo "Error: en modo --restore debes indicar un directorio de respaldo valido." >&2
            exit 2
        fi
        ;;
    *)
        echo "Uso: $0 [--backup | --simulacro | --restore <directorio_respaldo>]" >&2
        exit 2
        ;;
esac

if ! command -v docker >/dev/null 2>&1; then
    echo "Error: se requiere 'docker' instalado y en PATH." >&2
    exit 1
fi

if ! docker inspect -f '{{.State.Running}}' "${DB_CONTAINER}" 2>/dev/null | grep -qx "true"; then
    echo "Error: el contenedor de base de datos '${DB_CONTAINER}' no esta en ejecucion." >&2
    exit 1
fi

RESTORE_DB="${PG_DB}_restore_simulacro_$$"
DEST_DIR=""

limpiar_simulacro() {
    if [[ "${MODO}" == "--simulacro" ]]; then
        docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d postgres -v ON_ERROR_STOP=1 -c \
            "DROP DATABASE IF EXISTS \"${RESTORE_DB}\" WITH (FORCE);" >/dev/null 2>&1 || true
        if [[ -n "${DEST_DIR}" ]]; then
            rm -rf "${DEST_DIR}/restored_fichas"
        fi
    fi
}
trap limpiar_simulacro EXIT INT TERM

respaldar_fotos() {
    local destino_tar="$1"
    local photo_parent photo_base
    photo_parent="$(dirname "${PHOTO_DIR}")"
    photo_base="$(basename "${PHOTO_DIR}")"

    if docker inspect -f '{{.State.Running}}' "${BACKEND_CONTAINER}" 2>/dev/null | grep -qx "true"; then
        docker exec "${BACKEND_CONTAINER}" sh -c \
            "mkdir -p '${PHOTO_DIR}' && tar -C '${photo_parent}' -czf - '${photo_base}'" > "${destino_tar}"
        return 0
    fi

    if docker volume inspect "${PHOTOS_VOLUME}" >/dev/null 2>&1; then
        echo "      Aviso: '${BACKEND_CONTAINER}' detenido; respaldando directamente desde volumen '${PHOTOS_VOLUME}'."
        docker run --rm -v "${PHOTOS_VOLUME}:/data/fichas:ro" postgis/postgis:16-3.4 \
            tar -C /data -czf - fichas > "${destino_tar}"
        return 0
    fi

    echo "Error: ni '${BACKEND_CONTAINER}' esta activo ni existe el volumen '${PHOTOS_VOLUME}'." >&2
    return 1
}

verificar_health() {
    if command -v curl >/dev/null 2>&1; then
        curl -fsS "${HEALTH_URL}"
    elif command -v python3 >/dev/null 2>&1; then
        python3 -c "import urllib.request; print(urllib.request.urlopen('${HEALTH_URL}').read().decode())"
    else
        echo "Error: no se encontro 'curl' ni 'python3' para verificar ${HEALTH_URL}." >&2
        return 1
    fi
}

INICIO_EPOCH="$(date +%s)"

if [[ "${MODO}" == "--restore" ]]; then
    DUMP_FILE="$(find "${RESTORE_SRC}" -maxdepth 1 -name '*.dump' | head -n 1)"
    ROLES_FILE="$(find "${RESTORE_SRC}" -maxdepth 1 -name 'roles_*.sql' | head -n 1)"
    PHOTOS_ARCHIVE="$(find "${RESTORE_SRC}" -maxdepth 1 -name 'fichas_*.tar.gz' | head -n 1)"

    if [[ -z "${DUMP_FILE}" || -z "${PHOTOS_ARCHIVE}" ]]; then
        echo "Error: faltan archivos .dump o fichas_*.tar.gz en '${RESTORE_SRC}'." >&2
        exit 1
    fi

    echo "========================================================================"
    echo "ALERVI -- Restauracion Real de Base de Datos y Fotografias"
    echo "Origen: ${RESTORE_SRC}"
    echo "========================================================================"

    if [[ -n "${ROLES_FILE}" ]]; then
        echo "[1/4] Asegurando roles de cluster desde $(basename "${ROLES_FILE}")..."
        grep -E "^CREATE ROLE alervi_app" "${ROLES_FILE}" | \
            docker exec -i "${DB_CONTAINER}" psql -U "${PG_USER}" -d postgres >/dev/null 2>&1 || true
    fi

    echo "[2/4] Restaurando base de datos '${PG_DB}'..."
    docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d postgres -v ON_ERROR_STOP=1 -c \
        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${PG_DB}' AND pid <> pg_backend_pid();" >/dev/null
    docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d postgres -v ON_ERROR_STOP=1 -c \
        "DROP DATABASE IF EXISTS \"${PG_DB}\" WITH (FORCE);" >/dev/null
    docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d postgres -v ON_ERROR_STOP=1 -c \
        "CREATE DATABASE \"${PG_DB}\" TEMPLATE template0 ENCODING 'UTF8';" >/dev/null
    docker exec -i "${DB_CONTAINER}" pg_restore -U "${PG_USER}" -d "${PG_DB}" --exit-on-error < "${DUMP_FILE}"

    echo "[3/4] Restaurando fotografias en '${PHOTO_DIR}'..."
    if docker inspect -f '{{.State.Running}}' "${BACKEND_CONTAINER}" 2>/dev/null | grep -qx "true"; then
        docker exec -i "${BACKEND_CONTAINER}" tar -C "$(dirname "${PHOTO_DIR}")" -xzf - < "${PHOTOS_ARCHIVE}"
    elif docker volume inspect "${PHOTOS_VOLUME}" >/dev/null 2>&1; then
        docker run --rm -i -v "${PHOTOS_VOLUME}:/data/fichas" postgis/postgis:16-3.4 \
            tar -C /data -xzf - < "${PHOTOS_ARCHIVE}"
    else
        echo "Error: no se pudo acceder a '${BACKEND_CONTAINER}' ni al volumen '${PHOTOS_VOLUME}'." >&2
        exit 1
    fi

    echo "[4/4] Verificando /health (${HEALTH_URL})..."
    HEALTH_BODY="$(verificar_health)"
    echo "      OK: ${HEALTH_BODY}"
    FIN_EPOCH="$(date +%s)"
    echo "Restauracion completada en $((FIN_EPOCH - INICIO_EPOCH)) s."
    exit 0
fi

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DEST_DIR="${BACKUP_DIR}/${TIMESTAMP}"
mkdir -p "${DEST_DIR}"

DUMP_FILE="${DEST_DIR}/${PG_DB}_${TIMESTAMP}.dump"
ROLES_FILE="${DEST_DIR}/roles_${TIMESTAMP}.sql"
PHOTOS_ARCHIVE="${DEST_DIR}/fichas_${TIMESTAMP}.tar.gz"

echo "========================================================================"
echo "ALERVI -- Respaldo y Verificacion Operacional (RNF-D-2 / RNF-D-3)"
echo "Timestamp UTC : ${TIMESTAMP}"
echo "Destino       : ${DEST_DIR}"
echo "========================================================================"

echo "[1/5] Ejecutando pg_dump (custom, preservando ACL/GRANT) y roles..."
docker exec "${DB_CONTAINER}" pg_dump -U "${PG_USER}" -d "${PG_DB}" -Fc > "${DUMP_FILE}"
docker exec "${DB_CONTAINER}" pg_dumpall -U "${PG_USER}" --roles-only > "${ROLES_FILE}"
DUMP_BYTES="$(wc -c < "${DUMP_FILE}")"
if [[ "${DUMP_BYTES}" -le 0 ]]; then
    echo "Error: el archivo dump generado esta vacio." >&2
    exit 1
fi
echo "      OK: ${DUMP_FILE} (${DUMP_BYTES} bytes) + $(basename "${ROLES_FILE}")"

echo "[2/5] Respaldando directorio de fotografias (${PHOTO_DIR})..."
respaldar_fotos "${PHOTOS_ARCHIVE}"
PHOTOS_BYTES="$(wc -c < "${PHOTOS_ARCHIVE}")"
echo "      OK: ${PHOTOS_ARCHIVE} (${PHOTOS_BYTES} bytes)"

if [[ "${MODO}" == "--backup" ]]; then
    FIN_EPOCH="$(date +%s)"
    echo "Respaldo completado en $((FIN_EPOCH - INICIO_EPOCH)) s."
    exit 0
fi

echo "[3/5] Creando BD temporal limpia '${RESTORE_DB}' (UTF8) y restaurando..."
docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d postgres -v ON_ERROR_STOP=1 -c \
    "CREATE DATABASE \"${RESTORE_DB}\" TEMPLATE template0 ENCODING 'UTF8';" >/dev/null
docker exec -i "${DB_CONTAINER}" pg_restore -U "${PG_USER}" -d "${RESTORE_DB}" --exit-on-error < "${DUMP_FILE}"

echo "      Extrayendo y validando integridad del archivo tar de fotografias..."
mkdir -p "${DEST_DIR}/restored_fichas"
tar -xzf "${PHOTOS_ARCHIVE}" -C "${DEST_DIR}/restored_fichas"
CONTEO_FOTOS_TAR="$(tar -tzf "${PHOTOS_ARCHIVE}" | wc -l)"
CONTEO_FOTOS_EXTRAIDAS="$(find "${DEST_DIR}/restored_fichas" | wc -l)"
echo "      Entradas en tar: ${CONTEO_FOTOS_TAR} | Extraidas: ${CONTEO_FOTOS_EXTRAIDAS}"

echo "[4/5] Verificando conteo de registros y permisos de 'alervi_app' en '${RESTORE_DB}'..."
CONSULTA_CONTEOS="SELECT 'comuna', count(*) FROM comuna
UNION ALL SELECT 'usuario', count(*) FROM usuario
UNION ALL SELECT 'factor_riesgo', count(*) FROM factor_riesgo
UNION ALL SELECT 'punto_critico', count(*) FROM punto_critico
UNION ALL SELECT 'registro', count(*) FROM registro
UNION ALL SELECT 'elemento_urbano', count(*) FROM elemento_urbano
UNION ALL SELECT 'ficha_inspeccion', count(*) FROM ficha_inspeccion
UNION ALL SELECT 'registra', count(*) FROM registra
UNION ALL SELECT 'fotografia', count(*) FROM fotografia
UNION ALL SELECT 'evento_auditoria', count(*) FROM evento_auditoria
ORDER BY 1;"

CONTEO_ORIGEN="$(docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d "${PG_DB}" -Atc "${CONSULTA_CONTEOS}")"
CONTEO_RESTAURADO="$(docker exec "${DB_CONTAINER}" psql -U "${PG_USER}" -d "${RESTORE_DB}" -Atc "${CONSULTA_CONTEOS}")"

if [[ "${CONTEO_ORIGEN}" != "${CONTEO_RESTAURADO}" ]]; then
    echo "Error: discrepancia de conteos tras restauracion:" >&2
    diff -u <(printf '%s\n' "${CONTEO_ORIGEN}") <(printf '%s\n' "${CONTEO_RESTAURADO}") || true
    exit 1
fi
echo "      Conteos verificados (100% identicos):"
printf '%s\n' "${CONTEO_RESTAURADO}" | sed 's/^/        /'

# Verifica que los GRANT (003) y politicas RLS (004) para alervi_app sobrevivieron al pg_restore.
CONTEO_COMO_APP="$(docker exec "${DB_CONTAINER}" psql -U alervi_app -d "${RESTORE_DB}" -Atc \
    "SELECT (SELECT count(*) FROM punto_critico) || '|' || (SELECT count(*) FROM ficha_inspeccion);")"
echo "      Verificacion de rol minimo privilegio 'alervi_app' (RLS + ACL): ${CONTEO_COMO_APP}"

echo "[5/5] Verificando /health del backend (${HEALTH_URL})..."
HEALTH_BODY="$(verificar_health)"
echo "      OK: ${HEALTH_BODY}"

FIN_EPOCH="$(date +%s)"
DURACION_S=$((FIN_EPOCH - INICIO_EPOCH))
RTO_MAX_S=$((4 * 3600))

echo "========================================================================"
echo "SIMULACRO DE RECUPERACION EXITOSO"
echo "Tiempo total (RTO medido): ${DURACION_S} s (objetivo RNF-D-2 <= ${RTO_MAX_S} s / 4 h)"
echo "========================================================================"
