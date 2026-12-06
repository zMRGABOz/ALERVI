"""
Pruebas de servicios para spatial_service y crud_service.
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Verifica scoring, consultas PostGIS, CRUD y errores de persistencia.
"""

import uuid
from datetime import date, datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import OperationalError

from app.models.db_models import FichaInspeccion, Fotografia
from app.schemas.api_models import (
    AlertCheckRequest,
    CargaDatosBatchRequest,
    FactorRiesgoCreateRequest,
    FactorRiesgoUpdateRequest,
    FichaInspeccionCreateRequest,
    FichaInspeccionUpdateRequest,
    LoginRequest,
    PonderacionesUpdateRequest,
    RegistroSiniestroIngesta,
    UsuarioCreateRequest,
    UsuarioUpdateRequest,
)
from app.services import crud_service, spatial_service

# ==============================================================================
# Pruebas de spatial_service: scoring y utilidades
# ==============================================================================


def test_calcular_scoring_niveles():
    """Verifica que el calculo de scoring cubre todos los umbrales de severidad, tendencia real e IP."""
    # Nivel CRITICO (IP >= 70) con serie interanual en alza 2020-2025
    ip, nivel, s, f, t, c = spatial_service._calcular_scoring(
        total_siniestros=60,
        fallecidos=3,
        graves=10,
        menos_graves=5,
        leves=10,
        colegios_count=3,
        paraderos_count=5,
        serie_anual={2020: 5, 2021: 7, 2022: 9, 2023: 11, 2024: 13, 2025: 15},
    )
    assert nivel == "CRITICO"
    assert ip >= 70.0
    assert s == 100.0
    assert f == 90.0
    assert t == 75.0
    assert c == 100.0

    # Nivel ALTO (45 <= IP < 70) con serie constante (T = 50.0)
    ip, nivel, s, f, t, c = spatial_service._calcular_scoring(
        total_siniestros=25,
        fallecidos=1,
        graves=2,
        menos_graves=0,
        leves=0,
        colegios_count=1,
        paraderos_count=1,
        serie_anual={2021: 5, 2022: 5, 2023: 5, 2024: 5, 2025: 5},
    )
    assert nivel == "ALTO"
    assert 45.0 <= ip < 70.0
    assert t == 50.0

    # Nivel MEDIO (20 <= IP < 45) con un solo año registrado (RB-2 -> T neutro = 50.0)
    ip, nivel, s, f, t, c = spatial_service._calcular_scoring(
        total_siniestros=8,
        fallecidos=0,
        graves=1,
        menos_graves=0,
        leves=2,
        serie_anual={2024: 8},
    )
    assert nivel == "MEDIO"
    assert t == 50.0

    # Nivel BAJO (IP < 20) sin siniestros registrados (T = 0.0)
    ip, nivel, s, f, t, c = spatial_service._calcular_scoring(
        total_siniestros=0,
        fallecidos=0,
        graves=0,
        menos_graves=0,
        leves=0,
        colegios_count=0,
        paraderos_count=0,
    )
    assert nivel == "BAJO"
    assert t == 0.0
    assert ip == 6.0


def test_calcular_scoring_usa_ponderaciones_vigentes():
    """Verifica que _calcular_scoring consuma dinámicamente crud_service.obtener_ponderaciones()."""
    # S=10.0, F=30.0, T=50.0 (sin desglose interanual, siniestros > 0), C=100.0
    # Pesos iniciales (0.35, 0.25, 0.20, 0.20) -> IP = 3.5 + 7.5 + 10.0 + 20.0 = 41.0 (MEDIO)
    ip_base, nivel_base, s, f, t, c = spatial_service._calcular_scoring(
        total_siniestros=20,
        fallecidos=0,
        graves=1,
        menos_graves=0,
        leves=2,
        colegios_count=3,
        paraderos_count=1,
    )
    assert (s, f, t, c) == (10.0, 30.0, 50.0, 100.0)
    assert ip_base == 41.0
    assert nivel_base == "MEDIO"

    crud_service.calibrar_ponderaciones(
        PonderacionesUpdateRequest(
            w_severidad=0.10,
            w_frecuencia=0.10,
            w_tendencia=0.10,
            w_contexto=0.70,
            descripcion_cambio="Mayor peso a contexto escolar",
        )
    )

    # Nuevos pesos (0.10, 0.10, 0.10, 0.70) -> IP = 1.0 + 3.0 + 5.0 + 70.0 = 79.0 (CRITICO)
    ip_nuevo, nivel_nuevo, _, _, _, _ = spatial_service._calcular_scoring(
        total_siniestros=20,
        fallecidos=0,
        graves=1,
        menos_graves=0,
        leves=2,
        colegios_count=3,
        paraderos_count=1,
    )
    assert ip_nuevo == 79.0
    assert nivel_nuevo == "CRITICO"


def test_capa_publica_y_ranking_usan_ponderaciones_y_version_vigentes():
    """Verifica que mapa público y ranking reflejen pesos y versión calibrados."""
    # Punto 301: alta severidad y alza interanual (S=100, F=6, T=75, C=30) -> IP inicial 57.5 (ALTO)
    p_sev = MagicMock()
    p_sev.id_punto = 301
    p_sev.lon = -73.051
    p_sev.lat = -36.821
    p_sev.comuna_nombre = "Concepción"
    p_sev.total_siniestros = 4
    p_sev.total_fallecidos = 4
    p_sev.total_graves = 0
    p_sev.total_menos_graves = 0
    p_sev.total_leves = 0
    p_sev.sin_2024 = 1
    p_sev.sin_2025 = 3

    # Punto 302: alta frecuencia/contexto y baja interanual (S=10, F=60, T=37.5, C=100) -> IP inicial 46.0 (ALTO)
    p_ctx = MagicMock()
    p_ctx.id_punto = 302
    p_ctx.lon = -73.052
    p_ctx.lat = -36.822
    p_ctx.comuna_nombre = "Concepción"
    p_ctx.total_siniestros = 40
    p_ctx.total_fallecidos = 0
    p_ctx.total_graves = 0
    p_ctx.total_menos_graves = 0
    p_ctx.total_leves = 10
    p_ctx.sin_2024 = 25
    p_ctx.sin_2025 = 15

    mock_db = MagicMock()
    mock_query = MagicMock()
    mock_db.query.return_value = mock_query
    mock_query.join.return_value = mock_query
    mock_query.outerjoin.return_value = mock_query
    mock_query.filter.return_value = mock_query
    mock_query.group_by.return_value = mock_query
    mock_query.order_by.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.all.return_value = [p_sev, p_ctx]

    with patch.object(
        spatial_service, "_conteos_entorno", return_value={301: (0, 0), 302: (3, 1)}
    ):
        rank_ini = spatial_service.obtener_ranking(mock_db, comuna="Concepción")
        assert rank_ini.configuracion_version == "v1.0-oficial-2026"
        assert [p.id_punto for p in rank_ini.puntos] == [301, 302]
        assert [p.indice_prioridad for p in rank_ini.puntos] == [57.5, 46.0]

        capa_ini = spatial_service.obtener_capa_riesgo_publico(
            mock_db, comuna="Concepción"
        )
        props_ini = {f.id: f.properties for f in capa_ini.features}
        assert props_ini[301].indice_prioridad == 57.5
        assert props_ini[301].tendencia == "ALZA"
        assert props_ini[302].indice_prioridad == 46.0
        assert props_ini[302].tendencia == "BAJA"

        # Calibrar priorizando frecuencia y contexto
        crud_service.calibrar_ponderaciones(
            PonderacionesUpdateRequest(
                w_severidad=0.05,
                w_frecuencia=0.45,
                w_tendencia=0.10,
                w_contexto=0.40,
                descripcion_cambio="Priorizar frecuencia y contexto urbano",
            )
        )

        # Con nuevos pesos: Punto 302 -> 71.2 (CRITICO) supera a Punto 301 -> 27.2 (MEDIO)
        rank_cal = spatial_service.obtener_ranking(mock_db, comuna="Concepción")
        assert rank_cal.configuracion_version == "v1.1-calibrada-2026"
        assert [p.id_punto for p in rank_cal.puntos] == [302, 301]
        assert [p.indice_prioridad for p in rank_cal.puntos] == [71.2, 27.2]
        assert [p.nivel_riesgo for p in rank_cal.puntos] == ["CRITICO", "MEDIO"]

        capa_cal = spatial_service.obtener_capa_riesgo_publico(
            mock_db, comuna="Concepción"
        )
        props_cal = {f.id: f.properties for f in capa_cal.features}
        assert props_cal[302].indice_prioridad == 71.2
        assert props_cal[302].nivel_riesgo == "CRITICO"
        assert props_cal[301].indice_prioridad == 27.2
        assert props_cal[301].nivel_riesgo == "MEDIO"

        # Respuesta vacía de ranking también informa la versión vigente calibrada
        mock_query.all.return_value = []
        rank_vacio = spatial_service.obtener_ranking(mock_db, comuna="SinDatos")
        assert rank_vacio.total_puntos == 0
        assert rank_vacio.configuracion_version == "v1.1-calibrada-2026"


def test_normalizar_comuna_filtro():
    """Verifica la normalizacion y remocion de acentos para filtrado."""
    assert spatial_service._normalizar_comuna_filtro(None) == "Concepc"
    assert spatial_service._normalizar_comuna_filtro("") == "Concepc"
    assert spatial_service._normalizar_comuna_filtro("Concepción") == "Concepc"
    assert spatial_service._normalizar_comuna_filtro("CONCEPCION") == "Concepc"
    assert spatial_service._normalizar_comuna_filtro("San Pedro") == "San Pedro"


# ==============================================================================
# Pruebas de spatial_service: consultas, datos ausentes y errores de persistencia
# ==============================================================================


def test_obtener_capa_riesgo_publico_mock():
    """Verifica la generacion de la capa publica GeoJSON con mock de base de datos."""
    mock_db = MagicMock()
    mock_row = MagicMock()
    mock_row.id_punto = 200
    mock_row.lon = -73.05
    mock_row.lat = -36.82
    mock_row.comuna_nombre = "Concepción"
    mock_row.total_siniestros = 15
    mock_row.total_fallecidos = 1
    mock_row.total_graves = 3
    mock_row.total_menos_graves = 2
    mock_row.total_leves = 5

    mock_query = MagicMock()
    mock_db.query.return_value = mock_query
    mock_query.join.return_value = mock_query
    mock_query.outerjoin.return_value = mock_query
    mock_query.filter.return_value = mock_query
    mock_query.group_by.return_value = mock_query
    mock_query.order_by.return_value = mock_query
    mock_query.limit.return_value = mock_query
    mock_query.all.return_value = [mock_row]

    # Sin bbox
    res = spatial_service.obtener_capa_riesgo_publico(mock_db, comuna="Concepción")
    assert res.type == "FeatureCollection"
    assert len(res.features) == 1
    feat = res.features[0]
    assert feat.id == 200
    assert feat.geometry.coordinates == [-73.05, -36.82]
    assert feat.properties.total_siniestros == 15

    # Un bbox válido filtra la consulta; un bbox inválido se rechaza.
    res_bbox = spatial_service.obtener_capa_riesgo_publico(
        mock_db, comuna="Concepción", bbox="-73.1,-36.9,-73.0,-36.8"
    )
    assert len(res_bbox.features) == 1
    with pytest.raises(HTTPException) as error:
        spatial_service.obtener_capa_riesgo_publico(mock_db, bbox="invalido")
    assert error.value.status_code == 400

    with pytest.raises(HTTPException) as error:
        spatial_service.obtener_capa_riesgo_publico(None)
    assert error.value.status_code == 503

    mock_db_err = MagicMock()
    mock_db_err.query.side_effect = OperationalError(
        "SELECT", {}, RuntimeError("Conexion rechazada")
    )
    with pytest.raises(HTTPException) as error:
        spatial_service.obtener_capa_riesgo_publico(mock_db_err)
    assert error.value.status_code == 503
    mock_db_err.rollback.assert_called_once()


def test_obtener_ranking_mock():
    """Verifica el ranking jerarquizado con mock de DB."""
    mock_db = MagicMock()
    mock_row = MagicMock()
    mock_row.id_punto = 101
    mock_row.lon = -73.0543
    mock_row.lat = -36.8271
    mock_row.comuna_nombre = "Concepción"
    mock_row.total_siniestros = 40
    mock_row.total_fallecidos = 2
    mock_row.total_graves = 8
    mock_row.total_menos_graves = 4
    mock_row.total_leves = 10

    mock_db.query.return_value.join.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.all.return_value = [
        mock_row
    ]

    res = spatial_service.obtener_ranking(
        mock_db, comuna="Concepción", periodo_inicio=2021, periodo_fin=2025
    )
    assert res.total_puntos == 1
    assert len(res.puntos) == 1
    assert res.puntos[0].id_punto == 101
    assert res.puntos[0].posicion_ranking == 1
    assert res.puntos[0].estado_indice == "CALCULADO"

    with pytest.raises(HTTPException) as error:
        spatial_service.obtener_ranking(None)
    assert error.value.status_code == 503

    mock_db_err = MagicMock()
    mock_db_err.query.side_effect = OperationalError(
        "SELECT", {}, RuntimeError("Error en ranking")
    )
    with pytest.raises(HTTPException) as error:
        spatial_service.obtener_ranking(mock_db_err)
    assert error.value.status_code == 503
    mock_db_err.rollback.assert_called_once()


def test_ranking_f01_filtro_anio_individual():
    """F-01: Verifica que anio individual establezca el rango y periodo exacto."""
    mock_db = MagicMock()
    mock_row = MagicMock()
    mock_row.id_punto = 201
    mock_row.lon = -73.05
    mock_row.lat = -36.82
    mock_row.comuna_nombre = "Concepción"
    mock_row.total_siniestros = 15
    mock_row.total_fallecidos = 1
    mock_row.total_graves = 3
    mock_row.total_menos_graves = 2
    mock_row.total_leves = 9

    mock_db.query.return_value.join.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.all.return_value = [
        mock_row
    ]

    res = spatial_service.obtener_ranking(mock_db, comuna="Concepción", anio=2024)
    assert res.periodo == "2024"
    assert res.total_puntos == 1
    assert res.puntos[0].id_punto == 201


def test_ranking_f02_orden_por_ip_y_desempates_rb7():
    """F-02: Verifica que el orden se rija por IP y desempates RB-7, no por total de siniestros."""
    mock_db = MagicMock()

    # Punto A: 20 siniestros, 0 fallecidos, 0 graves, 20 leves -> IP menor (29.5)
    punto_a = MagicMock()
    punto_a.id_punto = 1
    punto_a.lon = -73.051
    punto_a.lat = -36.821
    punto_a.comuna_nombre = "Concepción"
    punto_a.total_siniestros = 20
    punto_a.total_fallecidos = 0
    punto_a.total_graves = 0
    punto_a.total_menos_graves = 0
    punto_a.total_leves = 20

    # Punto B: 5 siniestros, 3 fallecidos, 2 graves -> IP mayor (52.7)
    punto_b = MagicMock()
    punto_b.id_punto = 2
    punto_b.lon = -73.052
    punto_b.lat = -36.822
    punto_b.comuna_nombre = "Concepción"
    punto_b.total_siniestros = 5
    punto_b.total_fallecidos = 3
    punto_b.total_graves = 2
    punto_b.total_menos_graves = 0
    punto_b.total_leves = 0

    # Punto C: empatado en IP con B (3 fall, 2 grav, 5 sin), pero con id_punto mayor (3)
    punto_c = MagicMock()
    punto_c.id_punto = 3
    punto_c.lon = -73.053
    punto_c.lat = -36.823
    punto_c.comuna_nombre = "Concepción"
    punto_c.total_siniestros = 5
    punto_c.total_fallecidos = 3
    punto_c.total_graves = 2
    punto_c.total_menos_graves = 0
    punto_c.total_leves = 0

    # Retornamos en orden A, B, C a la salida de BD
    mock_db.query.return_value.join.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.all.return_value = [
        punto_a,
        punto_b,
        punto_c,
    ]

    res = spatial_service.obtener_ranking(mock_db, limit=10, offset=0)
    assert res.total_puntos == 3

    # El punto B debe ser 1ro por mayor IP (52.7 > 29.5)
    assert res.puntos[0].id_punto == 2
    assert res.puntos[0].posicion_ranking == 1
    assert res.puntos[0].indice_prioridad > res.puntos[2].indice_prioridad

    # El punto C debe ser 2do (empata en IP con B, desempata por id_punto ascendente 2 < 3)
    assert res.puntos[1].id_punto == 3
    assert res.puntos[1].posicion_ranking == 2

    # El punto A debe ser 3ro pese a tener 20 siniestros
    assert res.puntos[2].id_punto == 1
    assert res.puntos[2].posicion_ranking == 3


def test_ranking_f03_respuesta_vacia_legitima():
    """F-03: Verifica que una consulta sin registros devuelva lista vacía y no el fallback prefijado."""
    mock_db = MagicMock()
    mock_db.query.return_value.join.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.all.return_value = []

    res = spatial_service.obtener_ranking(mock_db, comuna="ComunaSinPuntos")
    assert res.total_puntos == 0
    assert res.puntos == []
    # No debe tener el id_punto 101 del fallback fijo
    assert all(p.id_punto != 101 for p in res.puntos)


def test_obtener_detalle_punto_persistido(db_session):
    """Contrasta historia y distancias del detalle con PostGIS real."""
    detalle = spatial_service.obtener_detalle_punto(db_session, 101)
    assert detalle is not None
    assert detalle.id_punto == 101
    assert [row.anio for row in detalle.historico_anual] == [2025, 2024]
    assert detalle.entorno_urbano.total_colegios_buffer == 1
    assert detalle.entorno_urbano.total_paraderos_buffer == 1
    assert 40 <= detalle.entorno_urbano.colegio_mas_cercano.distancia_m <= 70
    assert 10 <= detalle.entorno_urbano.paradero_mas_cercano.distancia_m <= 30
    assert detalle.total_fichas_inspeccion == 1

    assert spatial_service.obtener_detalle_punto(db_session, 9999) is None

    with pytest.raises(HTTPException) as error:
        spatial_service.obtener_detalle_punto(None, 101)
    assert error.value.status_code == 503


def test_conteos_entorno_cache_en_memoria_evita_reconsulta_espacial(db_session):
    """Verifica que obtener_ranking calcule contexto real (150m) y reutilice caché en memoria."""
    from sqlalchemy import event

    spatial_service.limpiar_cache_entorno()
    queries_elemento_urbano = []

    def _capture_sql(conn, cursor, statement, parameters, context, executemany):
        if "elemento_urbano" in statement:
            queries_elemento_urbano.append(statement)

    conn = db_session.connection()
    event.listen(conn, "before_cursor_execute", _capture_sql)
    try:
        # 1ra llamada: carga el caché con el contexto real (1 colegio + 1 paradero -> C = 60.0)
        res1 = spatial_service.obtener_ranking(db_session, comuna="Concepción")
        punto_101_1 = next(p for p in res1.puntos if p.id_punto == 101)
        assert punto_101_1.contexto_c == 60.0
        assert len(queries_elemento_urbano) == 1

        # 2da llamada (y capa pública): reutiliza caché en memoria (0 nuevas queries a elemento_urbano)
        res2 = spatial_service.obtener_ranking(db_session, comuna="Concepción")
        punto_101_2 = next(p for p in res2.puntos if p.id_punto == 101)
        assert punto_101_2.contexto_c == 60.0
        capa = spatial_service.obtener_capa_riesgo_publico(
            db_session, comuna="Concepción"
        )
        feat_101 = next(f for f in capa.features if f.id == 101)
        assert feat_101.properties.indice_prioridad == punto_101_2.indice_prioridad
        assert len(queries_elemento_urbano) == 1

        # Al limpiar el caché, vuelve a consultar exactamente una vez
        spatial_service.limpiar_cache_entorno()
        spatial_service.obtener_ranking(db_session, comuna="Concepción")
        assert len(queries_elemento_urbano) == 2
    finally:
        event.remove(conn, "before_cursor_execute", _capture_sql)


def test_evaluar_alerta_proximidad_cache_en_memoria(db_session):
    """Verifica que /alerts evalúe proximidad usando caché en memoria sin reconsultar BD."""
    from sqlalchemy import event

    spatial_service.limpiar_cache_entorno()
    queries_punto = []

    def _capture_sql(conn, cursor, statement, parameters, context, executemany):
        if "punto_critico" in statement:
            queries_punto.append(statement)

    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    req = AlertCheckRequest(
        session_id="test-cache-alerts",
        latitude=-36.8281,
        longitude=-73.0543,
        speed_mps=13.88,
        heading_degrees=0.0,
        timestamp=now_iso,
    )

    conn = db_session.connection()
    event.listen(conn, "before_cursor_execute", _capture_sql)
    try:
        res1 = spatial_service.evaluar_alerta_proximidad(db_session, req)
        assert res1.alerta_activa is True
        assert res1.alerta.id_punto == 101
        assert len(queries_punto) == 1

        res2 = spatial_service.evaluar_alerta_proximidad(db_session, req)
        assert res2.alerta_activa is True
        assert res2.alerta.id_punto == 101
        assert len(queries_punto) == 1
    finally:
        event.remove(conn, "before_cursor_execute", _capture_sql)


def test_evaluar_alerta_proximidad_cinematica():
    """Verifica evaluacion cinematica con rumbo, velocidad y TTC."""
    mock_db = MagicMock()
    now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    # 1. Velocidad suprimida (< 1.38 m/s)
    req_lenta = AlertCheckRequest(
        session_id="test-session-1",
        latitude=-36.8271,
        longitude=-73.0543,
        speed_mps=1.0,
        heading_degrees=90.0,
        timestamp=now_iso,
    )
    res_lenta = spatial_service.evaluar_alerta_proximidad(mock_db, req_lenta)
    assert res_lenta.alerta_activa is False
    assert res_lenta.telemetria_status == "SUPRIMIDO_VELOCIDAD_BAJA"

    # 2. Mock de punto cercano dentro de 200m
    mock_row = MagicMock()
    mock_row.id_punto = 101
    mock_row.lat = -36.8200
    mock_row.lon = -73.0543
    mock_row.distancia_m = 120.0
    mock_row.fallecidos = 2
    mock_row.total_siniestros = 30

    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = [
        mock_row
    ]
    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.first.return_value = mock_row

    req_alerta = AlertCheckRequest(
        session_id="test-session-2",
        latitude=-36.8210,
        longitude=-73.0543,
        speed_mps=13.88,
        heading_degrees=0.0,
        timestamp=now_iso,
    )
    res_activa = spatial_service.evaluar_alerta_proximidad(mock_db, req_alerta)
    assert res_activa.alerta_activa is True
    assert res_activa.alerta.id_punto == 101
    assert res_activa.alerta.nivel_riesgo == "CRITICO"
    assert res_activa.alerta.patron_sonoro == "BEEP_URGENTE"

    # 3. Punto lejano (no encontrado en 200m)
    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = []
    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.first.return_value = None
    res_lejos = spatial_service.evaluar_alerta_proximidad(mock_db, req_alerta)
    assert res_lejos.alerta_activa is False
    assert res_lejos.telemetria_status == "SIN_PUNTOS_EN_RANGO"

    # 4. Trayectoria divergente (rumbo 180° alejandose del punto hacia el sur)
    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = [
        mock_row
    ]
    req_div = AlertCheckRequest(
        session_id="test-session-3",
        latitude=-36.8210,
        longitude=-73.0543,
        speed_mps=13.88,
        heading_degrees=180.0,
        timestamp=now_iso,
    )
    res_div = spatial_service.evaluar_alerta_proximidad(mock_db, req_div)
    assert res_div.alerta_activa is False
    assert res_div.telemetria_status == "SUPRIMIDO_TRAYECTORIA_DIVERGENTE"

    # 5. Acercamiento pero TTC > 12s
    mock_row_lejos = MagicMock()
    mock_row_lejos.id_punto = 102
    mock_row_lejos.lat = -36.8190
    mock_row_lejos.lon = -73.0543
    mock_row_lejos.distancia_m = 180.0
    mock_row_lejos.fallecidos = 0
    mock_row_lejos.total_siniestros = 10

    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = [
        mock_row_lejos
    ]
    req_ttc = AlertCheckRequest(
        session_id="test-session-4",
        latitude=-36.8210,
        longitude=-73.0543,
        speed_mps=5.0,  # 5 m/s -> TTC = 180 / 5 = 36s > 12s
        heading_degrees=0.0,
        timestamp=now_iso,
    )
    res_ttc = spatial_service.evaluar_alerta_proximidad(mock_db, req_ttc)
    assert res_ttc.alerta_activa is False
    assert res_ttc.telemetria_status == "SUPRIMIDO_TTC_MAYOR_12S"

    # Una BD ausente no debe fabricar una alerta.
    with pytest.raises(HTTPException) as error:
        spatial_service.evaluar_alerta_proximidad(None, req_alerta)
    assert error.value.status_code == 503


def test_evaluar_alerta_proximidad_rb13_rb14_completo():
    """Verifica RB-13 (timestamp <= 5s, accuracy <= 30m, speed >= 1.38) y RB-14 (sesión y desempate)."""
    mock_db = MagicMock()
    ref_now = datetime(2026, 11, 30, 12, 0, 10, tzinfo=timezone.utc)

    def _make_row(pid: int, dist_m: float, lat: float = -36.8200):
        row = MagicMock()
        row.id_punto = pid
        row.lat = lat
        row.lon = -73.0543
        row.distancia_m = dist_m
        row.fallecidos = 1
        row.total_siniestros = 20
        return row

    p_101 = _make_row(101, 10.0)
    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = [
        p_101
    ]

    # RB-13: timestamp inválido -> TELEMETRIA_OBSOLETA
    req_bad_ts = AlertCheckRequest(
        session_id="s-rb13",
        latitude=-36.8210,
        longitude=-73.0543,
        speed_mps=10.0,
        heading_degrees=0.0,
        accuracy_m=10.0,
        timestamp="no-es-fecha",
    )
    res = spatial_service.evaluar_alerta_proximidad(mock_db, req_bad_ts, ahora=ref_now)
    assert res.alerta_activa is False
    assert res.telemetria_status == "TELEMETRIA_OBSOLETA"

    # RB-13: antigüedad > 5s (5.1s) -> TELEMETRIA_OBSOLETA
    ts_obsoleto = (ref_now - timedelta(seconds=5.1)).isoformat().replace("+00:00", "Z")
    req_obsoleto = req_bad_ts.model_copy(update={"timestamp": ts_obsoleto})
    res = spatial_service.evaluar_alerta_proximidad(
        mock_db, req_obsoleto, ahora=ref_now
    )
    assert res.alerta_activa is False
    assert res.telemetria_status == "TELEMETRIA_OBSOLETA"

    # RB-13: antigüedad == 5.0s y accuracy == 30.0m y speed == 1.38 m/s -> válida
    ts_limite = (ref_now - timedelta(seconds=5.0)).isoformat().replace("+00:00", "Z")
    req_limite = req_bad_ts.model_copy(
        update={"timestamp": ts_limite, "accuracy_m": 30.0, "speed_mps": 1.38}
    )
    res = spatial_service.evaluar_alerta_proximidad(mock_db, req_limite, ahora=ref_now)
    assert res.alerta_activa is True
    assert res.alerta.id_punto == 101

    # RB-13: accuracy > 30m (30.1m) -> BAJA_PRECISION_GPS
    req_baja_prec = req_limite.model_copy(update={"accuracy_m": 30.1})
    res = spatial_service.evaluar_alerta_proximidad(
        mock_db, req_baja_prec, ahora=ref_now
    )
    assert res.alerta_activa is False
    assert res.telemetria_status == "BAJA_PRECISION_GPS"

    # RB-13: speed < 1.38 m/s (1.37) -> SUPRIMIDO_VELOCIDAD_BAJA
    req_baja_vel = req_limite.model_copy(update={"speed_mps": 1.37})
    res = spatial_service.evaluar_alerta_proximidad(
        mock_db, req_baja_vel, ahora=ref_now
    )
    assert res.alerta_activa is False
    assert res.telemetria_status == "SUPRIMIDO_VELOCIDAD_BAJA"

    # RB-14: único punto ya advertido -> SUPRIMIDO_PUNTO_YA_ADVERTIDO
    req_ya_adv = req_limite.model_copy(update={"puntos_ya_advertidos_sesion": [101]})
    res = spatial_service.evaluar_alerta_proximidad(mock_db, req_ya_adv, ahora=ref_now)
    assert res.alerta_activa is False
    assert res.telemetria_status == "SUPRIMIDO_PUNTO_YA_ADVERTIDO"

    # RB-14: múltiples puntos convergentes -> menor TTC; ante empate, menor id_punto; omite ya advertidos
    p_200 = _make_row(200, 50.0)
    p_150 = _make_row(150, 50.0)
    p_120 = _make_row(120, 80.0)
    mock_db.query.return_value.outerjoin.return_value.filter.return_value.group_by.return_value.order_by.return_value.all.return_value = [
        p_200,
        p_150,
        p_120,
    ]
    req_multi = req_limite.model_copy(
        update={"speed_mps": 10.0, "puntos_ya_advertidos_sesion": []}
    )
    res_tie = spatial_service.evaluar_alerta_proximidad(
        mock_db, req_multi, ahora=ref_now
    )
    assert res_tie.alerta_activa is True
    assert res_tie.alerta.id_punto == 150

    # Si 150 ya fue advertido, elige 200 (siguiente menor TTC)
    req_skip = req_multi.model_copy(update={"puntos_ya_advertidos_sesion": [150]})
    res_skip = spatial_service.evaluar_alerta_proximidad(
        mock_db, req_skip, ahora=ref_now
    )
    assert res_skip.alerta_activa is True
    assert res_skip.alerta.id_punto == 200

    # Si 150 y 200 ya fueron advertidos, elige 120
    req_skip2 = req_multi.model_copy(update={"puntos_ya_advertidos_sesion": [150, 200]})
    res_skip2 = spatial_service.evaluar_alerta_proximidad(
        mock_db, req_skip2, ahora=ref_now
    )
    assert res_skip2.alerta_activa is True
    assert res_skip2.alerta.id_punto == 120


# ==============================================================================
# Pruebas de crud_service: Usuarios, Factores, Fichas, Fotos y Auditoria
# ==============================================================================


def test_crud_usuarios(db_session):
    """Verifica autenticación, filtros y CRUD con cuentas persistidas."""
    auth_ok = crud_service.authenticate_user(
        db_session,
        LoginRequest(correo="inspector@alervi.test", password="Dev-2026-ALERVI"),
    )
    assert auth_ok.usuario.id_usuario == 2
    assert auth_ok.usuario.rol == "inspector"

    users = crud_service.listar_usuarios(
        db_session, rol="inspector", activo=True, limit=1, offset=1
    )
    assert users.total == 2
    assert [user.id_usuario for user in users.usuarios] == [99]

    request = UsuarioCreateRequest(
        correo="nuevo@alervi.cl", clave="Segura123*", rol="inspector"
    )
    created = crud_service.crear_usuario(db_session, request)
    assert created.correo == "nuevo@alervi.cl"
    assert created.clave_temporal is None
    fetched = crud_service.obtener_usuario_por_id(db_session, created.id_usuario)
    assert fetched is not None
    assert fetched.model_dump() == created.model_dump(exclude={"clave_temporal"})

    with pytest.raises(HTTPException) as exc_rol:
        crud_service.actualizar_usuario(
            db_session,
            created.id_usuario,
            UsuarioUpdateRequest(rol="administrador", activo=False),
            current_user={"id_usuario": 1, "rol": "administrador"},
        )
    assert exc_rol.value.status_code == 403

    updated = crud_service.actualizar_usuario(
        db_session,
        created.id_usuario,
        UsuarioUpdateRequest(activo=False),
        current_user={"id_usuario": 1, "rol": "administrador"},
    )
    assert updated.rol == "inspector"
    assert updated.activo is False

    assert crud_service.obtener_usuario_por_id(db_session, 999999) is None
    assert (
        crud_service.actualizar_usuario(db_session, 999999, UsuarioUpdateRequest())
        is None
    )

    # Un duplicado debe hacer rollback y dejar operativa la siguiente consulta.
    with pytest.raises(HTTPException) as error:
        crud_service.crear_usuario(db_session, request)
    assert error.value.status_code == 409
    assert (
        crud_service.obtener_usuario_por_id(db_session, created.id_usuario) == updated
    )


def test_crud_factores_y_ponderaciones(db_session):
    """Verifica catálogo persistido, filtros de actividad y validación de pesos."""
    assert len(crud_service.listar_factores_riesgo(db_session)) == 2
    f_new = crud_service.crear_factor_riesgo(
        db_session,
        FactorRiesgoCreateRequest(
            nombre="Bache profundo", descripcion="Defecto en pavimento"
        ),
    )
    assert f_new.nombre == "Bache profundo"

    # Actualizar factor
    f_up = crud_service.actualizar_factor_riesgo(
        db_session,
        f_new.id_factor,
        FactorRiesgoUpdateRequest(
            nombre="Curva muy peligrosa", descripcion="Actualizado", activo=False
        ),
    )
    assert f_up is not None
    assert f_up.nombre == "Curva muy peligrosa"
    assert len(crud_service.listar_factores_riesgo(db_session)) == 2
    assert len(crud_service.listar_factores_riesgo(db_session, solo_activos=False)) == 3
    assert (
        crud_service.actualizar_factor_riesgo(
            db_session, 999999, FactorRiesgoUpdateRequest(activo=False)
        )
        is None
    )

    # Obtener ponderaciones
    p_actuales = crud_service.obtener_ponderaciones()
    assert p_actuales.w_severidad is not None

    with pytest.raises(HTTPException) as error:
        crud_service.calibrar_ponderaciones(
            PonderacionesUpdateRequest(
                w_severidad=0.5,
                w_frecuencia=0.5,
                w_tendencia=0.5,
                w_contexto=0.5,
                descripcion_cambio="Suma no permitida",
            )
        )
    assert error.value.status_code == 422
    assert "La suma de ponderaciones" in error.value.detail

    # Calibracion valida
    valid_req = PonderacionesUpdateRequest(
        w_severidad=0.40,
        w_frecuencia=0.30,
        w_tendencia=0.15,
        w_contexto=0.15,
        descripcion_cambio="Mayor peso a severidad",
    )
    calib = crud_service.calibrar_ponderaciones(valid_req)
    assert calib.w_severidad == 0.40
    assert calib.version == "v1.1-calibrada-2026"


def test_crud_fichas_y_fotografias(db_session, inspector_user, jpeg_photo):
    """Crear y editar una ficha debe persistir sus relaciones y el archivo de evidencia."""
    req_ficha = FichaInspeccionCreateRequest(
        id_punto=101,
        notas="Inspeccion visual",
        factores_riesgo_ids=[1],
        fecha_visita=date.today().isoformat(),
    )
    res_ficha = crud_service.crear_ficha_inspeccion(
        db_session, req_ficha, current_user=inspector_user
    )
    assert res_ficha.id_punto == 101
    assert res_ficha.id_inspector == 2

    id_ficha = res_ficha.id_ficha
    f_get = crud_service.obtener_ficha_por_id(db_session, id_ficha)
    assert f_get is not None
    assert f_get.id_ficha == id_ficha

    # Actualizar ficha
    req_up_ficha = FichaInspeccionUpdateRequest(
        notas="Notas actualizadas",
        factores_riesgo_ids=[2],
        fecha_visita=date.today().isoformat(),
    )
    f_up = crud_service.actualizar_ficha_inspeccion(
        db_session, id_ficha, req_up_ficha, current_user=inspector_user
    )
    assert f_up is not None
    assert f_up.notas == "Notas actualizadas"
    stored = db_session.get(FichaInspeccion, id_ficha)
    assert stored.notas == f_up.notas
    assert [factor.id_factor for factor in stored.factores_riesgo] == [2]

    fichas_list = crud_service.listar_fichas_de_punto(db_session, 101)
    assert [ficha.id_ficha for ficha in fichas_list] == [id_ficha, 1]

    foto_res = crud_service.agregar_fotografia_ficha(
        db_session,
        id_ficha,
        file_bytes=jpeg_photo,
        current_user=inspector_user,
    )
    assert foto_res.id_ficha == id_ficha
    uuid_str = foto_res.ruta.split(".")[0]
    assert uuid.UUID(uuid_str)
    assert foto_res.url is not None
    assert "/storage/fichas/" in foto_res.url
    assert db_session.get(Fotografia, foto_res.id_foto).ruta == foto_res.ruta
    assert (
        crud_service.obtener_ficha_por_id(db_session, id_ficha).fotografias[0].id_foto
        == foto_res.id_foto
    )

    assert crud_service.obtener_ficha_por_id(db_session, 999999) is None
    assert (
        crud_service.actualizar_ficha_inspeccion(
            db_session, 999999, req_up_ficha, current_user=inspector_user
        )
        is None
    )
    with pytest.raises(HTTPException) as error:
        crud_service.obtener_ficha_por_id(None, 999999)
    assert error.value.status_code == 503


def test_crud_auditoria_y_carga_vial(db_session):
    """Audita en PostgreSQL, procesa la carga vial batch y valida ponderaciones_calibrar."""
    event = crud_service.registrar_evento_auditoria(
        db_session,
        accion="login_ok",
        id_usuario=1,
        entidad_afectada="usuario",
        id_afectado=1,
    )
    auditoria = crud_service.listar_eventos_auditoria(
        db_session, accion="login_ok", id_usuario=1
    )
    assert auditoria.total == 1
    assert len(auditoria.eventos) == 1
    assert auditoria.eventos[0].id_evento == event.id_evento
    assert auditoria.eventos[0].accion == "login_ok"

    # Procesar carga vial válida (año 2023 no existe en fixtures.sql para punto 101)
    batch = CargaDatosBatchRequest(
        fuente="CONASET_ARCGIS",
        anio=2023,
        descripcion="CONASET 2023",
        registros=[
            RegistroSiniestroIngesta(
                latitud=-36.8271,
                longitud=-73.0543,
                cantidad_siniestros=10,
                fallecidos=1,
                graves=2,
                menos_graves=1,
                leves=3,
            )
        ],
    )
    res_carga = crud_service.procesar_carga_vial(
        db_session, batch, current_user={"id_usuario": 1}
    )
    assert res_carga.aceptados == 1
    assert res_carga.rechazados == 0
    assert res_carga.duplicados == 0
    assert res_carga.estado == "COMPLETADA"
    assert (
        crud_service.listar_eventos_auditoria(
            db_session, accion="ingesta_conaset"
        ).total
        >= 1
    )

    # Calibración de ponderaciones con sesión BD registra ponderaciones_calibrar
    crud_service.calibrar_ponderaciones(
        PonderacionesUpdateRequest(
            w_severidad=0.40,
            w_frecuencia=0.20,
            w_tendencia=0.20,
            w_contexto=0.20,
            descripcion_cambio="Ajuste auditado",
        ),
        db=db_session,
        current_user={"id_usuario": 1, "correo": "admin@alervi.test"},
    )
    assert (
        crud_service.listar_eventos_auditoria(
            db_session, accion="ponderaciones_calibrar"
        ).total
        >= 1
    )

    # Sin sesión BD activa, @persistent responde 503
    with pytest.raises(HTTPException) as error:
        crud_service.procesar_carga_vial(None, batch)
    assert error.value.status_code == 503


def test_login_attempt_tracker_unit():
    """Verifica lógica interna de conteo, bloqueo y expiración de LoginAttemptTracker (RNF-S-6)."""
    from app.services.crud_service import LoginAttemptTracker

    tracker = LoginAttemptTracker(max_attempts=5, lockout_duration_seconds=1)
    email = "test.tracker@alervi.cl"

    # Intentos 1 a 4
    for i in range(1, 5):
        intentos, is_locked = tracker.register_failed_attempt(email)
        assert intentos == i
        assert is_locked is False
        assert tracker.is_locked(email) is False

    # Intento 5: se bloquea
    intentos, is_locked = tracker.register_failed_attempt(email)
    assert intentos == 5
    assert is_locked is True
    assert tracker.is_locked(email) is True

    # Intento 6 (mientras está bloqueado)
    intentos, is_locked = tracker.register_failed_attempt(email)
    assert is_locked is True

    # Reseteo manual
    tracker.reset_attempts(email)
    assert tracker.is_locked(email) is False

    # Expiración temporal automática
    exp_tracker = LoginAttemptTracker(max_attempts=1, lockout_duration_seconds=0)
    exp_tracker.register_failed_attempt("exp@alervi.cl")
    # Al tener duración 0, inmediatamente ahora >= bloqueado_hasta
    import time

    time.sleep(0.01)
    assert exp_tracker.is_locked("exp@alervi.cl") is False


def test_authenticate_user_bloqueo_y_auditoria_unit(db_session):
    """RNF-S-6 / RNF-S-4: Verifica que authenticate_user lanza 403/429 en el 6to intento y audita."""
    from fastapi import HTTPException

    from app.services.crud_service import (
        authenticate_user,
        registrar_evento_auditoria,
        reset_login_attempts,
    )

    test_mail = "funcionario.bloqueo.unit@alervi.cl"
    reset_login_attempts(test_mail)

    try:
        # 5 intentos fallidos levantan 401
        for _ in range(5):
            with pytest.raises(HTTPException) as exc_info:
                authenticate_user(
                    db_session,
                    LoginRequest(correo=test_mail, password="ClaveInvalida123*"),
                )
            assert exc_info.value.status_code == 401

        # El 6to intento levanta 403 o 429
        with pytest.raises(HTTPException) as exc_info:
            authenticate_user(
                db_session,
                LoginRequest(correo=test_mail, password="ClaveInvalida123*"),
            )
        assert exc_info.value.status_code in (403, 429)
        assert "bloqueada" in exc_info.value.detail.lower()

        # Registro directo en auditoría
        ev = registrar_evento_auditoria(
            db_session,
            accion="login_fallido",
            correo_usuario=test_mail,
            detalles="Prueba unitaria de auditoría",
        )
        assert ev.id_evento > 0
        assert ev.accion == "login_fallido"
    finally:
        reset_login_attempts(test_mail)


def test_verify_mfa_code_unit():
    """Verifica validación de segundo factor MFA (RFC 6238 y código canónico)."""
    from app.core.config import settings
    from app.core.security import verify_mfa_code

    # Código canónico por defecto
    assert verify_mfa_code("482910") is True

    # Desactivación de código fijo en producción / configuración vacía
    with patch.object(settings, "admin_mfa_default_code", ""):
        assert verify_mfa_code("482910") is False

    with patch.object(settings, "admin_mfa_default_code", "disabled"):
        assert verify_mfa_code("482910") is False

    with patch.object(settings, "admin_mfa_default_code", "none"):
        assert verify_mfa_code("482910") is False

    # Códigos inválidos o malformados
    assert verify_mfa_code(None) is False
    assert verify_mfa_code("") is False
    assert verify_mfa_code("12345") is False
    assert verify_mfa_code("1234567") is False
    assert verify_mfa_code("abcdef") is False
    assert verify_mfa_code("000000") is False


def test_authenticate_user_admin_mfa_unit(db_session):
    """RNF-S-1: Login de administrador exige código MFA antes de entregar token Bearer."""
    from fastapi import HTTPException

    from app.services.crud_service import authenticate_user

    # Admin sin código MFA -> debe levantar HTTP 401
    with pytest.raises(HTTPException) as exc_info:
        authenticate_user(
            db_session,
            LoginRequest(correo="admin@alervi.test", password="Dev-2026-ALERVI"),
        )
    assert exc_info.value.status_code == 401
    assert "MFA" in exc_info.value.detail

    # Admin con código MFA inválido -> debe levantar HTTP 401
    with pytest.raises(HTTPException) as exc_info:
        authenticate_user(
            db_session,
            LoginRequest(
                correo="admin@alervi.test",
                password="Dev-2026-ALERVI",
                codigo_mfa="111111",
            ),
        )
    assert exc_info.value.status_code == 401
    assert "inválido" in exc_info.value.detail.lower()

    # Admin con código MFA válido -> debe entregar token Bearer
    resp = authenticate_user(
        db_session,
        LoginRequest(
            correo="admin@alervi.test",
            password="Dev-2026-ALERVI",
            codigo_mfa="482910",
        ),
    )
    assert resp.access_token is not None
    assert resp.usuario.rol == "administrador"
