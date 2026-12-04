"""
Pruebas de Observabilidad, Correlación y Privacidad de Logs/Métricas (RNF-M-3, RNF-S-8).
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Verifica:
1. Inyección y propagación de ``X-Correlation-ID`` en todas las respuestas (2xx, 4xx, 5xx).
2. Descarte de ``X-Correlation-ID`` inseguros (coordenadas GPS, JWTs, saltos de línea).
3. Logs estructurados JSON con 100 % de campos requeridos por RNF-M-3:
   ``timestamp``, ``component``, ``operation``, ``resultado`` y ``correlation_id``.
4. Correlación extremo a extremo entre petición HTTP y fallas de persistencia (SQLAlchemy).
5. Métricas exactas de cantidad, errores (4xx/5xx) y percentiles de latencia (p50/p95/p99).
6. Cero coordenadas GPS, contraseñas, códigos MFA o tokens en logs y métricas (RNF-S-8).
"""

import json
import logging
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.database import get_db
from app.core.observability import (
    CORRELATION_HEADER,
    MetricsRegistry,
    ObservabilityMiddleware,
    _percentile,
    classify_outcome,
    configure_observability_logging,
    get_correlation_id,
    metrics_registry,
    redact_sensitive_text,
    reset_metrics,
    sanitize_correlation_id,
)
from app.core.persistence import persistent
from app.core.security import get_current_user
from app.main import app


def _parse_obs_logs(caplog: pytest.LogCaptureFixture):
    parsed = []
    for rec in caplog.records:
        if rec.name == "alervi.observability":
            parsed.append(json.loads(rec.getMessage()))
    return parsed


@pytest.mark.unit
def test_sanitize_correlation_id_y_redaccion():
    """Verifica validación de X-Correlation-ID y redacción defensiva de secretos/GPS."""
    valid_uuid = "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"
    assert sanitize_correlation_id(valid_uuid) == valid_uuid
    assert sanitize_correlation_id("  trace_rnf_m3:01  ") == "trace_rnf_m3:01"

    # Rechaza coordenadas, JWTs con puntos, números puros, vacíos e inyección CRLF
    for unsafe in (
        None,
        "",
        "   ",
        "-36.8281",
        "-36.8281,-73.0543",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload.sig",
        "123456",
        "bad\r\nheader",
        "a" * 65,
    ):
        generated = sanitize_correlation_id(unsafe)
        assert generated != (unsafe or "").strip()
        assert len(generated) == 36

    raw_msg = (
        "Auth Bearer eyJhbGciOiJIUzI1NiJ9.abc password=Clave123* "
        "latitude=-36.8281 longitude=-73.0543"
    )
    clean_msg = redact_sensitive_text(raw_msg)
    assert "eyJhbGciOiJIUzI1NiJ9" not in clean_msg
    assert "Clave123*" not in clean_msg
    assert "-36.8281" not in clean_msg
    assert "-73.0543" not in clean_msg
    assert redact_sensitive_text("") == ""

    assert classify_outcome(200) == "SUCCESS"
    assert classify_outcome(404) == "CLIENT_ERROR"
    assert classify_outcome(503) == "SERVER_ERROR"
    assert _percentile([], 95.0) == 0.0
    assert _percentile([12.3456], 95.0) == 12.346
    assert _percentile([10.0, 20.0, 30.0], 50.0) == 20.0


@pytest.mark.unit
def test_middleware_asgi_aislado_errores_500_y_no_http(
    caplog: pytest.LogCaptureFixture,
):
    """Verifica correlación, captura de excepciones no controladas (500) y passthrough no-HTTP."""
    configure_observability_logging()
    local_registry = MetricsRegistry()
    assert local_registry.snapshot()["latency_ms"]["count"] == 0

    mini_app = FastAPI()
    mini_app.add_middleware(ObservabilityMiddleware, registry=local_registry)

    @mini_app.get("/ok")
    async def ok_route():
        return {"cid": get_correlation_id()}

    @mini_app.get("/boom")
    async def boom_route():
        raise RuntimeError("Falla controlada con coordenada -36.8281 y token=secreto")

    test_client = TestClient(mini_app, raise_server_exceptions=False)

    with caplog.at_level(logging.INFO, logger="alervi.observability"):
        # 1. Solicitud exitosa con X-Correlation-ID provisto
        r_ok = test_client.get("/ok", headers={CORRELATION_HEADER: "corr-ok-01"})
        assert r_ok.status_code == 200
        assert r_ok.headers[CORRELATION_HEADER] == "corr-ok-01"
        assert r_ok.json()["cid"] == "corr-ok-01"

        # 2. Excepción interna no controlada -> HTTP 500 con X-Correlation-ID y sin filtrar mensaje crudo
        r_boom = test_client.get("/boom", headers={CORRELATION_HEADER: "corr-err-500"})
        assert r_boom.status_code == 500
        assert r_boom.headers[CORRELATION_HEADER] == "corr-err-500"
        assert "-36.8281" not in r_boom.text
        assert "secreto" not in r_boom.text

        # 3. Ruta inexistente con coordenadas en la URL -> UNMATCHED_ROUTE sin filtrar coordenadas
        r_404 = test_client.get("/api/v1/-36.8281/-73.0543?lat=-36.8281&lon=-73.0543")
        assert r_404.status_code == 404
        assert r_404.headers.get(CORRELATION_HEADER)

    logs = _parse_obs_logs(caplog)
    assert len(logs) == 3

    for entry in logs:
        assert {
            "timestamp",
            "component",
            "operation",
            "resultado",
            "correlation_id",
            "status_code",
            "duration_ms",
        } <= set(entry.keys())
        assert "-36.8281" not in json.dumps(entry)
        assert "-73.0543" not in json.dumps(entry)
        assert "secreto" not in json.dumps(entry)

    boom_log = next(e for e in logs if e["correlation_id"] == "corr-err-500")
    assert boom_log["resultado"] == "SERVER_ERROR"
    assert boom_log["status_code"] == 500
    assert boom_log["error_type"] == "RuntimeError"

    unmatched_log = next(e for e in logs if e["status_code"] == 404)
    assert unmatched_log["path"] == "UNMATCHED_ROUTE"
    assert unmatched_log["resultado"] == "CLIENT_ERROR"

    snap = local_registry.snapshot()
    assert snap["requests_total"] == 3
    assert snap["errors_total"] == 2
    assert snap["client_errors_4xx"] == 1
    assert snap["server_errors_5xx"] == 1
    assert snap["status_codes"] == {"200": 1, "404": 1, "500": 1}
    assert "GET /ok" in snap["operations"]
    assert "GET /boom" in snap["operations"]
    assert "GET UNMATCHED_ROUTE" in snap["operations"]
    assert "-36.8281" not in json.dumps(snap)

    # Passthrough para scope no-HTTP (ej. lifespan)
    called_non_http = []

    async def dummy_asgi(scope, receive, send):
        called_non_http.append(scope["type"])

    mw = ObservabilityMiddleware(dummy_asgi, registry=local_registry)
    import asyncio

    asyncio.run(mw({"type": "lifespan"}, None, None))
    assert called_non_http == ["lifespan"]


@pytest.mark.unit
def test_correlacion_entre_api_y_persistencia_y_privacidad_gps(
    caplog: pytest.LogCaptureFixture,
):
    """RNF-M-3 & RNF-S-8: Verifica trazas correlacionadas, RBAC de /metrics y cero GPS en /alerts."""
    reset_metrics()
    mock_db = MagicMock()
    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = lambda: mock_db

    try:
        local_client = TestClient(app)
        now_iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        lat_val = -36.828123
        lon_val = -73.054321

        with caplog.at_level(logging.INFO, logger="alervi.observability"):
            # 1. POST /api/v1/alerts con telemetría GPS y cabecera X-Correlation-ID
            res_alert = local_client.post(
                "/api/v1/alerts?lat=-36.828123&lon=-73.054321",
                headers={
                    CORRELATION_HEADER: "corr-alert-gps-01",
                    "Authorization": "Bearer token_super_secreto_ciudadano",
                },
                json={
                    "session_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
                    "latitude": lat_val,
                    "longitude": lon_val,
                    "speed_mps": 0.5,
                    "heading_degrees": 0.0,
                    "accuracy_m": 5.0,
                    "timestamp": now_iso,
                },
            )
            assert res_alert.status_code == 200
            assert res_alert.headers[CORRELATION_HEADER] == "corr-alert-gps-01"

            # 2. Falla controlada de persistencia en operación decorada con @persistent
            @persistent
            def _falla_db(db):
                raise OperationalError("SELECT 1", {"lat": lat_val}, Exception("conn"))

            @persistent
            def _conflicto_db(db):
                raise IntegrityError("INSERT", {"clave": "Secreta"}, Exception("dup"))

            with patch(
                "app.services.spatial_service.obtener_capa_riesgo_publico",
                side_effect=lambda db, **kw: _falla_db(db),
            ):
                res_503 = local_client.get(
                    "/api/v1/publico/riesgo?bbox=-73.09,-36.85,-72.98,-36.78",
                    headers={CORRELATION_HEADER: "corr-db-fail-503"},
                )
            assert res_503.status_code == 503
            assert res_503.headers[CORRELATION_HEADER] == "corr-db-fail-503"

            with patch(
                "app.services.spatial_service.obtener_capa_riesgo_publico",
                side_effect=lambda db, **kw: _conflicto_db(db),
            ):
                res_409 = local_client.get(
                    "/api/v1/publico/riesgo",
                    headers={CORRELATION_HEADER: "corr-db-conf-409"},
                )
            assert res_409.status_code == 409
            assert res_409.headers[CORRELATION_HEADER] == "corr-db-conf-409"

            # 3. RBAC en /api/v1/metrics: sin token -> 401/403; inspector -> 403; admin -> 200
            res_unauth = local_client.get("/api/v1/metrics")
            assert res_unauth.status_code in (401, 403)
            assert res_unauth.headers.get(CORRELATION_HEADER)

            app.dependency_overrides[get_current_user] = lambda: {
                "id_usuario": 2,
                "correo": "inspector@alervi.test",
                "rol": "inspector",
            }
            res_insp = local_client.get("/api/v1/metrics")
            assert res_insp.status_code == 403

            app.dependency_overrides[get_current_user] = lambda: {
                "id_usuario": 1,
                "correo": "admin@alervi.test",
                "rol": "administrador",
            }
            res_admin = local_client.get(
                "/api/v1/metrics", headers={CORRELATION_HEADER: "corr-metrics-admin"}
            )
            assert res_admin.status_code == 200
            assert res_admin.headers[CORRELATION_HEADER] == "corr-metrics-admin"
            metrics_body = res_admin.json()
            assert metrics_body["component"] == "alervi-backend-api"
            assert metrics_body["requests_total"] >= 5
            assert metrics_body["server_errors_5xx"] >= 1
            assert metrics_body["client_errors_4xx"] >= 3
            assert "POST /api/v1/alerts" in metrics_body["operations"]

        # Verificar correlación entre capa de persistencia y capa HTTP para corr-db-fail-503
        logs = _parse_obs_logs(caplog)
        traza_503 = [e for e in logs if e["correlation_id"] == "corr-db-fail-503"]
        assert len(traza_503) == 2
        componentes = {e["component"] for e in traza_503}
        assert componentes == {"alervi-persistence", "alervi-backend-api"}

        # Garantía estricta RNF-S-8 y RNF-M-3: cero coordenadas, tokens o secretos en logs y métricas
        full_logs_str = " ".join(r.getMessage() for r in caplog.records)
        full_metrics_str = json.dumps(metrics_registry.snapshot())
        for forbidden in (
            str(lat_val),
            str(lon_val),
            "-73.09",
            "-36.85",
            "token_super_secreto_ciudadano",
            "Secreta",
        ):
            assert forbidden not in full_logs_str
            assert forbidden not in full_metrics_str
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        reset_metrics()


@pytest.mark.unit
def test_cors_en_error_500_y_json_puro_sin_prefijo_uvicorn(capsys):
    """Verifica cabeceras CORS en 500 no manejado y JSON puro sin prefijo del root logger."""
    from fastapi.middleware.cors import CORSMiddleware

    from app.core.observability import emit_structured_log
    from app.core.observability import logger as obs_logger

    # 1. CORSMiddleware debe quedar como capa más externa en app.main.app
    assert app.user_middleware[0].cls is CORSMiddleware
    assert app.user_middleware[1].cls is ObservabilityMiddleware

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = lambda: MagicMock()
    try:
        local_client = TestClient(app, raise_server_exceptions=False)
        with patch(
            "app.services.spatial_service.obtener_capa_riesgo_publico",
            side_effect=RuntimeError("Falla inesperada 500"),
        ):
            res_500 = local_client.get(
                "/api/v1/publico/riesgo",
                headers={
                    "Origin": "http://localhost:3000",
                    CORRELATION_HEADER: "corr-cors-500",
                },
            )
        assert res_500.status_code == 500
        assert (
            res_500.headers.get("access-control-allow-origin")
            == "http://localhost:3000"
        )
        assert CORRELATION_HEADER in res_500.headers.get(
            "access-control-expose-headers", ""
        )
        assert res_500.headers.get(CORRELATION_HEADER) == "corr-cors-500"
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)
        reset_metrics()

    # 2. Fuera de pytest (Uvicorn/Docker), propagate=False evita prefijos del root logger
    import io
    import sys

    root_logger = logging.getLogger()
    root_buf = io.StringIO()
    root_handler = logging.StreamHandler(root_buf)
    root_handler.setFormatter(logging.Formatter("INFO:root:%(message)s"))
    root_logger.addHandler(root_handler)
    prev_handlers = list(obs_logger.handlers)
    obs_logger.handlers.clear()

    try:
        saved_pytest = sys.modules.pop("pytest", None)
        try:
            configure_observability_logging()
            assert obs_logger.propagate is False
            capsys.readouterr()
            emit_structured_log(
                operation="GET /health",
                resultado="SUCCESS",
                component="alervi-backend-api",
                correlation_id="corr-uvicorn-json",
            )
            captured = capsys.readouterr()
        finally:
            if saved_pytest is not None:
                sys.modules["pytest"] = saved_pytest
        assert root_buf.getvalue() == ""
        line = captured.out.strip()
        assert line.startswith("{")
        parsed = json.loads(line)
        assert parsed["correlation_id"] == "corr-uvicorn-json"
    finally:
        root_logger.removeHandler(root_handler)
        obs_logger.handlers[:] = prev_handlers
        configure_observability_logging()
