"""
Suite de pruebas de integracion para ALERVI Backend API mediante pytest.
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Verifica el cumplimiento de todos los endpoints y contratos:
1. Mapeo de tablas de base de datos en SQLAlchemy Base.metadata
2. CORS (http://localhost:3000)
3. POST  /api/v1/auth/login
4. GET, POST, PATCH /api/v1/usuarios y /api/v1/usuarios/{id}
5. POST  /api/v1/cargas
6. GET   /api/v1/publico/riesgo
7. GET   /api/v1/ranking
8. GET   /api/v1/puntos/{id_punto}
9. GET, POST, PATCH /api/v1/factores y GET, PUT /api/v1/factores/ponderaciones
10. POST, GET, PATCH /api/v1/inspections y /api/v1/inspections/{id_ficha}
11. POST /api/v1/inspections/{id_ficha}/fotos
12. GET  /api/v1/puntos/{id_punto}/fichas
13. POST /api/v1/alerts
14. GET  /api/v1/auditoria
"""

import uuid

from fastapi.testclient import TestClient

from app.models import Base


def test_orm_models_tables_mapped():
    """Verifica que los modelos ORM de SQLAlchemy mapean las tablas del esquema SQL."""
    tables = set(Base.metadata.tables.keys())
    expected_tables = {
        "comuna",
        "punto_critico",
        "registro",
        "elemento_urbano",
        "usuario",
        "factor_riesgo",
        "ficha_inspeccion",
        "registra",
        "fotografia",
        "evento_auditoria",
    }
    for table in expected_tables:
        assert table in tables, f"La tabla {table} debe estar mapeada en Base.metadata"


def test_cors_header(client: TestClient):
    """Verifica que el middleware CORS responde al origen http://localhost:3000."""
    response = client.options(
        "/api/v1/publico/riesgo",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert response.status_code == 200
    assert (
        response.headers.get("access-control-allow-origin") == "http://localhost:3000"
    )


def test_auth_login(client: TestClient):
    """Verifica inicio de sesion (POST /api/v1/auth/login)."""
    payload = {
        "correo": "inspector@alervi.test",
        "password": "Dev-2026-ALERVI",
        "codigo_mfa": "482910",
    }
    response = client.post("/api/v1/auth/login", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 28800
    assert data["usuario"]["rol"] == "inspector"


def test_usuarios_crud(client: TestClient, admin_auth_headers: dict):
    """Verifica gestion de usuarios (GET, POST, PATCH /api/v1/usuarios)."""
    # Listar
    res_list = client.get("/api/v1/usuarios", headers=admin_auth_headers)
    assert res_list.status_code == 200
    assert res_list.json()["total"] >= 1

    # Crear
    unique_correo = f"nuevo_{uuid.uuid4().hex[:8]}@alervi.test"
    res_create = client.post(
        "/api/v1/usuarios",
        json={
            "correo": unique_correo,
            "clave": "PasswordSegura2026*",
            "rol": "inspector",
        },
        headers=admin_auth_headers,
    )
    assert res_create.status_code == 201
    assert res_create.json()["correo"] == unique_correo
    created_id = res_create.json()["id_usuario"]

    # Detalle
    res_get = client.get(f"/api/v1/usuarios/{created_id}", headers=admin_auth_headers)
    assert res_get.status_code == 200
    assert res_get.json()["id_usuario"] == created_id

    # Modificar (modifica el usuario recién creado para no contaminar al inspector seed)
    res_patch = client.patch(
        f"/api/v1/usuarios/{created_id}",
        json={"activo": False},
        headers=admin_auth_headers,
    )
    assert res_patch.status_code == 200
    assert not res_patch.json()["activo"]


def test_cargas_batch(client: TestClient, admin_auth_headers: dict):
    """Verifica ingesta batch HTTP (POST /api/v1/cargas) y su evento de auditoría."""
    payload = {
        "fuente": "CONASET_ARCGIS",
        "anio": 2023,
        "descripcion": "Lote pruebas",
        "registros": [
            {
                "latitud": -36.8271,
                "longitud": -73.0543,
                "cantidad_siniestros": 10,
            }
        ],
    }
    response = client.post("/api/v1/cargas", json=payload, headers=admin_auth_headers)
    assert response.status_code == 201
    data = response.json()
    assert data["aceptados"] == 1
    assert data["duplicados"] == 0
    assert data["rechazados"] == 0
    assert data["estado"] == "COMPLETADA"

    res_aud = client.get(
        "/api/v1/auditoria?accion=ingesta_conaset", headers=admin_auth_headers
    )
    assert res_aud.status_code == 200
    assert res_aud.json()["total"] >= 1


def test_publico_riesgo_geojson(client: TestClient):
    """Verifica capa de riesgo GeoJSON (GET /api/v1/publico/riesgo)."""
    response = client.get("/api/v1/publico/riesgo?comuna=Concepción")
    assert response.status_code == 200
    data = response.json()
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) > 0

    primera_feature = data["features"][0]
    assert primera_feature["type"] == "Feature"
    assert primera_feature["geometry"]["type"] == "Point"
    assert len(primera_feature["geometry"]["coordinates"]) == 2
    assert "id_punto" in primera_feature["properties"]


def test_ranking(client: TestClient, auth_headers: dict):
    """Verifica calculo de ranking multicriterio (GET /api/v1/ranking)."""
    response = client.get(
        "/api/v1/ranking?comuna=Concepción&limit=5", headers=auth_headers
    )
    assert response.status_code == 200
    data = response.json()
    assert "total_puntos" in data
    assert "puntos" in data
    assert len(data["puntos"]) > 0

    # Consulta con anio específico
    res_anio = client.get("/api/v1/ranking?anio=2024", headers=auth_headers)
    assert res_anio.status_code == 200
    assert res_anio.json()["periodo"] == "2024"

    # Validación: anio con intervalo contradictorio retorna 400
    res_bad = client.get(
        "/api/v1/ranking?anio=2024&periodo_inicio=2021&periodo_fin=2023",
        headers=auth_headers,
    )
    assert res_bad.status_code == 400
    assert "contradictorios" in res_bad.json()["detail"]

    # Validación: periodo_inicio > periodo_fin retorna 400
    res_range_bad = client.get(
        "/api/v1/ranking?periodo_inicio=2025&periodo_fin=2020", headers=auth_headers
    )
    assert res_range_bad.status_code == 400
    assert "mayor" in res_range_bad.json()["detail"]

    # Validación: año fuera del rango 2020-2025 retorna 422
    res_out_rank = client.get("/api/v1/ranking?anio=2019", headers=auth_headers)
    assert res_out_rank.status_code == 422


def test_detalle_punto_tecnico(client: TestClient, auth_headers: dict):
    """Verifica detalle tecnico de un punto critico (GET /api/v1/puntos/{id_punto}) y su filtro temporal."""
    response = client.get("/api/v1/puntos/101", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["id_punto"] == 101
    assert "historico_anual" in data
    assert "desglose_scoring" in data
    assert len(data["historico_anual"]) == 2

    # Filtro por año específico
    res_anio = client.get("/api/v1/puntos/101?anio=2024", headers=auth_headers)
    assert res_anio.status_code == 200
    data_2024 = res_anio.json()
    assert [h["anio"] for h in data_2024["historico_anual"]] == [2024]
    assert data_2024["estado_indice"] == "CALCULADO"

    # Filtro por rango temporal
    res_rango = client.get(
        "/api/v1/puntos/101?periodo_inicio=2025&periodo_fin=2025",
        headers=auth_headers,
    )
    assert res_rango.status_code == 200
    data_2025 = res_rango.json()
    assert [h["anio"] for h in data_2025["historico_anual"]] == [2025]
    assert data_2025["indice_prioridad"] != data_2024["indice_prioridad"]

    # Año sin registros -> SIN_INDICE_DISPONIBLE
    res_vacio = client.get("/api/v1/puntos/101?anio=2020", headers=auth_headers)
    assert res_vacio.status_code == 200
    assert res_vacio.json()["estado_indice"] == "SIN_INDICE_DISPONIBLE"
    assert res_vacio.json()["historico_anual"] == []

    # Parámetros contradictorios -> 400
    res_bad = client.get(
        "/api/v1/puntos/101?anio=2024&periodo_inicio=2021&periodo_fin=2023",
        headers=auth_headers,
    )
    assert res_bad.status_code == 400

    # Rango invertido -> 400
    res_inv = client.get(
        "/api/v1/puntos/101?periodo_inicio=2025&periodo_fin=2020",
        headers=auth_headers,
    )
    assert res_inv.status_code == 400

    # Año fuera de 2020-2025 -> 422
    res_out = client.get("/api/v1/puntos/101?anio=2026", headers=auth_headers)
    assert res_out.status_code == 422


def test_factores_y_ponderaciones(client: TestClient, admin_auth_headers: dict):
    """Verifica catalogo de factores y calibracion de ponderaciones."""
    # Listar factores
    res_list = client.get("/api/v1/factores", headers=admin_auth_headers)
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 1

    # Crear factor
    res_create = client.post(
        "/api/v1/factores",
        json={"nombre": "Nuevo factor de prueba", "descripcion": "Descripcion corta"},
        headers=admin_auth_headers,
    )
    assert res_create.status_code == 201

    # Crear factor usando alias /api/v1/factores-riesgo
    res_create_alias = client.post(
        "/api/v1/factores-riesgo",
        json={"nombre": "Otro factor alias", "descripcion": "Descripcion alias"},
        headers=admin_auth_headers,
    )
    assert res_create_alias.status_code == 201

    # Modificar factor
    res_patch = client.patch(
        "/api/v1/factores/1",
        json={"activo": False},
        headers=admin_auth_headers,
    )
    assert res_patch.status_code == 200

    # Consultar ponderaciones
    res_pond = client.get("/api/v1/factores/ponderaciones", headers=admin_auth_headers)
    assert res_pond.status_code == 200
    assert res_pond.json()["suma_pesos"] == 1.0

    # Calibrar ponderaciones
    res_update_pond = client.put(
        "/api/v1/factores/ponderaciones",
        json={
            "w_severidad": 0.40,
            "w_frecuencia": 0.20,
            "w_tendencia": 0.20,
            "w_contexto": 0.20,
        },
        headers=admin_auth_headers,
    )
    assert res_update_pond.status_code == 200
    assert res_update_pond.json()["w_severidad"] == 0.40

    # Calibrar ponderaciones via alias /api/v1/ponderaciones
    res_update_pond_alias = client.put(
        "/api/v1/ponderaciones",
        json={
            "w_severidad": 0.35,
            "w_frecuencia": 0.25,
            "w_tendencia": 0.20,
            "w_contexto": 0.20,
        },
        headers=admin_auth_headers,
    )
    assert res_update_pond_alias.status_code == 200
    assert res_update_pond_alias.json()["w_severidad"] == 0.35


def test_inspections_y_fotos(client: TestClient, auth_headers: dict, jpeg_photo):
    """Verifica registro, detalle, edicion y fotos de inspecciones."""
    # Crear ficha valida
    payload = {
        "id_punto": 101,
        "fecha_visita": "2026-11-02",
        "notas": "Inspección técnica en terreno.",
        "factores_riesgo_ids": [1],
    }
    res_create = client.post("/api/v1/inspections", json=payload, headers=auth_headers)
    assert res_create.status_code == 201
    id_ficha = res_create.json()["id_ficha"]

    # Validacion restriccion 500 caracteres (SQL CHECK)
    res_invalid = client.post(
        "/api/v1/inspections",
        json={"id_punto": 101, "fecha_visita": "2026-11-02", "notas": "X" * 501},
        headers=auth_headers,
    )
    assert res_invalid.status_code == 422

    # Detalle ficha
    res_get = client.get(f"/api/v1/inspections/{id_ficha}", headers=auth_headers)
    assert res_get.status_code == 200

    # Editar ficha (PATCH)
    res_patch = client.patch(
        f"/api/v1/inspections/{id_ficha}",
        json={"notas": "Notas actualizadas del inspector."},
        headers=auth_headers,
    )
    assert res_patch.status_code == 200

    # Adjuntar foto (POST /inspections/{id}/fotos)
    res_foto = client.post(
        f"/api/v1/inspections/{id_ficha}/fotos",
        files={"foto": ("evidencia.jpg", jpeg_photo, "image/jpeg")},
        headers=auth_headers,
    )
    assert res_foto.status_code == 201
    assert "ruta" in res_foto.json()

    # Historial de fichas por punto (GET /puntos/{id}/fichas)
    res_historial = client.get("/api/v1/puntos/101/fichas", headers=auth_headers)
    assert res_historial.status_code == 200
    assert isinstance(res_historial.json(), list)

    # Historial de fichas por punto via alias /puntos/{id}/inspections
    res_historial_alias = client.get(
        "/api/v1/puntos/101/inspections", headers=auth_headers
    )
    assert res_historial_alias.status_code == 200
    assert isinstance(res_historial_alias.json(), list)


def test_alerts_evaluacion(client: TestClient, sample_telemetry_payload: dict):
    """Verifica evaluacion cinematica (POST /api/v1/alerts)."""
    response = client.post("/api/v1/alerts", json=sample_telemetry_payload)
    assert response.status_code == 200
    data = response.json()
    assert data["alerta_activa"] is True
    assert data["telemetria_status"] == "EVALUADO_CON_ALERTA"


def test_auditoria(client: TestClient, admin_auth_headers: dict):
    """Verifica consulta de bitacora inmutable (GET /api/v1/auditoria)."""
    response = client.get("/api/v1/auditoria", headers=admin_auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["total"] >= 1
    assert len(data["eventos"]) >= 1
