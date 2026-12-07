-- ============================================================
-- ALERVI -- Migracion 005: gestion de inspectores
-- ============================================================
-- Agrega el estado de primer acceso y la version de sesion a usuario.
-- Amplia las acciones permitidas en la bitacora de auditoria.
-- No crea tablas nuevas.

BEGIN;

-- Estado de credencial y version de sesion.
-- Los usuarios existentes conservan su acceso: false / 0.
ALTER TABLE usuario
    ADD COLUMN IF NOT EXISTS requiere_cambio_clave boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS version_sesion integer NOT NULL DEFAULT 0;

-- Consulta de fichas por autor para el panel de inspectores.
CREATE INDEX IF NOT EXISTS idx_ficha_inspeccion_id_usuario
    ON ficha_inspeccion (id_usuario);

-- Acciones nuevas: cambio de clave en primer acceso y baja logica.
-- Se mantienen todas las acciones definidas en la migracion 002.
ALTER TABLE evento_auditoria
    DROP CONSTRAINT IF EXISTS evento_auditoria_accion_check;

ALTER TABLE evento_auditoria
    ADD CONSTRAINT evento_auditoria_accion_check
    CHECK (accion IN (
        'login_ok',
        'login_fallido',
        'ficha_crear',
        'ficha_editar',
        'ficha_eliminar',
        'foto_subir',
        'foto_eliminar',
        'usuario_crear',
        'usuario_editar',
        'factor_crear',
        'factor_editar',
        'ingesta_conaset',
        'ponderaciones_calibrar',
        'usuario_cambiar_clave',
        'usuario_desactivar'
    ));

COMMIT;
