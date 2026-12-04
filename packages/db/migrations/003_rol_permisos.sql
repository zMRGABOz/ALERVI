-- ==========================================
-- ALERVI -- Migracion 003: Roles y permisos
-- ==========================================

-- Crea un rol con menos permisos, la API se conecta a la BD con este rol

BEGIN;

-- Creacion del rol si no existe
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'alervi_app') THEN
        CREATE ROLE alervi_app LOGIN;
    END IF;
END
$$;

-- Permisos de solo lectura
-- Comuna y elemento urbano se cargan con el proceso de ingesta inicial.
GRANT SELECT ON comuna, elemento_urbano TO alervi_app;

-- Ingesta: la API crea puntos y registros anuales.
-- Sin DELETE pues los antecedentes históricos no se eliminan desde la API.
GRANT SELECT, INSERT, UPDATE ON punto_critico, registro TO alervi_app;

-- Permisos de lectura y escritura
-- Debido a que estas tablas corresponden a los resultados dados por los inspectores
GRANT SELECT, INSERT, UPDATE, DELETE ON ficha_inspeccion, registra, fotografia TO alervi_app;

-- Permisos sin DELETE
-- La cuentas y los factores no se eliminan, se desactivan
GRANT SELECT, INSERT, UPDATE ON usuario, factor_riesgo TO alervi_app;

-- Permisos de solo lectura en insercion
-- Los eventos de auditorias no se eliminan solo se insertan
GRANT SELECT, INSERT ON evento_auditoria TO alervi_app;

-- Secuencias IDENTITY utilizadas por los INSERT de la API.
-- elemento_urbano es solo lectura para la API; su secuencia no se usa.
GRANT USAGE ON SEQUENCE
    punto_critico_id_punto_seq,
    usuario_id_usuario_seq,
    factor_riesgo_id_factor_seq,
    ficha_inspeccion_id_ficha_seq,
    fotografia_id_foto_seq,
    evento_auditoria_id_evento_seq
TO alervi_app;

COMMIT;