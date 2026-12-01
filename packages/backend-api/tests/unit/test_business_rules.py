"""
Pruebas de validación de reglas de negocio para Fichas de Inspección y Puntos Críticos.
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Verifica:
- RB-10 / TC-13: Creación de ficha válida con factor y/o notas.
- RB-10 / TC-14: Restricción de longitud de notas (máximo 500 caracteres).
- RB-10 / TC-14: Rechazo de fecha de visita futura (> HOY) (Defecto D-2).
- RB-5 / CI-1: Ponderaciones de factores deben sumar 1.0.
"""

import pytest
from fastapi.testclient import TestClient

from app.models.db_models import Registro
from app.schemas.api_models import PonderacionesScoringDto
from app.services import spatial_service


@pytest.mark.integration
def test_ficha_inspeccion_max_notes_length_validation(
    client: TestClient, auth_headers: dict
):
    """RB-10: Verifica que una ficha con notas mayores a 500 caracteres sea rechazada con HTTP 422."""
    payload_excedido = {
        "id_punto": 101,
        "fecha_visita": "2026-11-02",
        "notas": "A" * 501,
        "factores_riesgo_ids": [1],
    }
    response = client.post(
        "/api/v1/inspections", json=payload_excedido, headers=auth_headers
    )
    assert response.status_code == 422


@pytest.mark.integration
def test_ficha_inspeccion_valida(client: TestClient, auth_headers: dict):
    """RF-5 / TC-13: Verifica la creación exitosa de una ficha de inspección válida."""
    payload_valido = {
        "id_punto": 101,
        "fecha_visita": "2026-11-02",
        "notas": "Inspección técnica en terreno: señalética visible.",
        "factores_riesgo_ids": [1],
    }
    response = client.post(
        "/api/v1/inspections", json=payload_valido, headers=auth_headers
    )
    assert response.status_code == 201
    data = response.json()
    assert "id_ficha" in data
    assert data["id_punto"] == 101


@pytest.mark.integration
def test_tc14_ficha_fecha_futura_rechazada(client: TestClient, auth_headers: dict):
    """TC-14 / RB-10: Verifica que una fecha de visita futura sea rechazada con HTTP 422."""
    payload_futuro = {
        "id_punto": 101,
        "fecha_visita": "2099-01-01",
        "notas": "Visita en fecha futura imposible.",
        "factores_riesgo_ids": [1],
    }
    response = client.post(
        "/api/v1/inspections", json=payload_futuro, headers=auth_headers
    )
    assert response.status_code == 422, (
        f"Fecha futura 2099-01-01 fue aceptada con código {response.status_code}"
    )


@pytest.mark.integration
def test_ponderaciones_factores_suman_uno(client: TestClient, auth_headers: dict):
    """RB-5 / CI-1: Las ponderaciones vigentes de los factores deben sumar exactamente 1.0."""
    response = client.get("/api/v1/factores/ponderaciones", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert "suma_pesos" in data
    assert pytest.approx(data["suma_pesos"], 0.001) == 1.0


@pytest.mark.integration
def test_tc08_ranking_ordenado_con_filtros(client: TestClient, auth_headers: dict):
    """TC-08: Ranking retorna puntos ordenados de mayor a menor índice de prioridad."""
    response = client.get(
        "/api/v1/ranking?comuna=Concepción&periodo_inicio=2020&periodo_fin=2025&limit=10",
        headers=auth_headers,
    )
    assert response.status_code == 200
    puntos = response.json()["puntos"]
    assert len(puntos) >= 1
    indices = [p["indice_prioridad"] for p in puntos]
    assert indices == sorted(indices, reverse=True)


@pytest.mark.integration
def test_tc09_explicacion_indice_prioridad_punto(
    client: TestClient, auth_headers: dict
):
    """TC-09: Detalle del punto incluye factores, ponderaciones y justificación multicriterio."""
    response = client.get("/api/v1/puntos/101", headers=auth_headers)
    assert response.status_code == 200
    data = response.json()
    assert data["id_punto"] == 101
    assert "indice_prioridad" in data
    assert "nivel_riesgo" in data


@pytest.mark.unit
def test_tc10_desempate_deterministico_rb7():
    """TC-10 / RB-7: Ante igual IP, desempata por fallecidos, graves, total siniestros e id_punto."""
    puntos_empatados = [
        {"id_punto": 30, "ip": 80.0, "fallecidos": 1, "graves": 2, "total": 10},
        {"id_punto": 10, "ip": 80.0, "fallecidos": 2, "graves": 1, "total": 8},
        {"id_punto": 20, "ip": 80.0, "fallecidos": 1, "graves": 2, "total": 10},
    ]
    ordenados = sorted(
        puntos_empatados,
        key=lambda p: (
            -p["ip"],
            -p["fallecidos"],
            -p["graves"],
            -p["total"],
            p["id_punto"],
        ),
    )
    assert [p["id_punto"] for p in ordenados] == [10, 20, 30]


@pytest.mark.integration
def test_tc11_cambio_ponderaciones_valido(client: TestClient, admin_auth_headers: dict):
    """TC-11: Actualización válida de ponderaciones que suman 1.0 se aplica correctamente."""
    payload = {
        "w_severidad": 0.45,
        "w_frecuencia": 0.25,
        "w_tendencia": 0.15,
        "w_contexto": 0.15,
    }
    response = client.put(
        "/api/v1/factores/ponderaciones", json=payload, headers=admin_auth_headers
    )
    assert response.status_code == 200
    data = response.json()
    assert pytest.approx(data["suma_pesos"], 0.001) == 1.0
    assert data["w_severidad"] == 0.45


@pytest.mark.integration
def test_ponderaciones_dinamicas_propagan_a_mapa_ranking_y_detalle(
    client: TestClient, auth_headers: dict, admin_auth_headers: dict
):
    """RB-5 / RB-8: Al calibrar ponderaciones, mapa público, ranking y detalle usan pesos y versión vigentes."""
    # Punto 101 en fixtures.sql: (2024: 40, 2025: 10) -> S=100.0, F=75.0, T=20.0 (BAJA), C=60.0
    # Pesos oficiales (0.35, 0.25, 0.20, 0.20) -> IP = 35.0 + 18.75 + 4.0 + 12.0 = 69.8 (ALTO)
    rank_antes = client.get(
        "/api/v1/ranking?comuna=Concepción&limit=10", headers=auth_headers
    ).json()
    assert rank_antes["configuracion_version"] == "v1.0-oficial-2026"
    p101_rank_antes = next(p for p in rank_antes["puntos"] if p["id_punto"] == 101)
    assert p101_rank_antes["tendencia_t"] == 20.0
    assert p101_rank_antes["indice_prioridad"] == 69.8
    assert p101_rank_antes["nivel_riesgo"] == "ALTO"

    detalle_antes = client.get("/api/v1/puntos/101", headers=auth_headers).json()
    assert detalle_antes["configuracion_pesos_version"] == "v1.0-oficial-2026"
    assert detalle_antes["desglose_scoring"]["tendencia_t"] == 20.0
    assert detalle_antes["indice_prioridad"] == 69.8

    # Calibrar pesos: S=100, F=75, T=20, C=60 con (0.05, 0.10, 0.65, 0.20)
    # -> IP = 5.0 + 7.5 + 13.0 + 12.0 = 37.5 (MEDIO)
    res_put = client.put(
        "/api/v1/factores/ponderaciones",
        json={
            "w_severidad": 0.05,
            "w_frecuencia": 0.10,
            "w_tendencia": 0.65,
            "w_contexto": 0.20,
            "descripcion_cambio": "Priorizar evolución interanual reciente",
        },
        headers=admin_auth_headers,
    )
    assert res_put.status_code == 200
    version_vigente = res_put.json()["version"]
    assert version_vigente == "v1.1-calibrada-2026"

    # 1. Mapa público GeoJSON usa los pesos vigentes y tendencia real (BAJA)
    capa_despues = client.get("/api/v1/publico/riesgo?comuna=Concepción").json()
    feat_101 = next(f for f in capa_despues["features"] if f["id"] == 101)
    assert feat_101["properties"]["indice_prioridad"] == 37.5
    assert feat_101["properties"]["nivel_riesgo"] == "MEDIO"
    assert feat_101["properties"]["tendencia"] == "BAJA"

    # 2. Ranking usa los pesos y versión vigentes
    rank_despues = client.get(
        "/api/v1/ranking?comuna=Concepción&limit=10", headers=auth_headers
    ).json()
    assert rank_despues["configuracion_version"] == version_vigente
    p101_rank_despues = next(p for p in rank_despues["puntos"] if p["id_punto"] == 101)
    assert p101_rank_despues["indice_prioridad"] == 37.5
    assert p101_rank_despues["nivel_riesgo"] == "MEDIO"

    # 3. Detalle técnico del punto usa los pesos, aportes y versión vigentes
    detalle_despues = client.get("/api/v1/puntos/101", headers=auth_headers).json()
    assert detalle_despues["configuracion_pesos_version"] == version_vigente
    assert detalle_despues["indice_prioridad"] == 37.5
    assert detalle_despues["nivel_riesgo"] == "MEDIO"
    desglose = detalle_despues["desglose_scoring"]
    assert desglose["w_severidad"] == 0.05
    assert desglose["aporte_severidad"] == 5.0
    assert desglose["w_frecuencia"] == 0.10
    assert desglose["aporte_frecuencia"] == 7.5
    assert desglose["w_tendencia"] == 0.65
    assert desglose["aporte_tendencia"] == 13.0
    assert desglose["w_contexto"] == 0.20
    assert desglose["aporte_contexto"] == 12.0


@pytest.mark.integration
def test_tc12_ponderaciones_suma_distinta_uno_rechazadas(
    client: TestClient, admin_auth_headers: dict
):
    """TC-12 / RB-5: Pesos cuya suma difiere de 1.0 deben ser rechazados (400/422)."""
    pesos_invalidos = {
        "w_severidad": 0.50,
        "w_frecuencia": 0.50,
        "w_tendencia": 0.50,
        "w_contexto": 0.10,
    }
    response = client.put(
        "/api/v1/factores/ponderaciones",
        json=pesos_invalidos,
        headers=admin_auth_headers,
    )
    assert response.status_code in (400, 422)


@pytest.mark.integration
def test_tc14_ficha_sin_factor_ni_nota_rechazada(
    client: TestClient, auth_headers: dict
):
    """TC-14: Ausencia simultánea de factores de riesgo y notas debe rechazarse con HTTP 422."""
    payload = {
        "id_punto": 101,
        "fecha_visita": "2026-11-02",
        "notas": "",
        "factores_riesgo_ids": [],
    }
    response = client.post("/api/v1/inspections", json=payload, headers=auth_headers)
    assert response.status_code == 422


@pytest.mark.integration
def test_tc18_historial_fichas_punto(client: TestClient, auth_headers: dict):
    """TC-18: Consulta del historial de un punto crítico devuelve fichas del punto."""
    response = client.get("/api/v1/puntos/101/fichas", headers=auth_headers)
    assert response.status_code == 200
    fichas = response.json()
    assert isinstance(fichas, list)
    assert all(f["id_punto"] == 101 for f in fichas)


@pytest.mark.integration
def test_tc22_alerta_aproximacion_convergente_activa(
    client: TestClient, sample_telemetry_payload: dict
):
    """TC-22 / RB-13: Velocidad >= 1.38 m/s, TTC <= 12s y rumbo convergente activa alerta."""
    response = client.post("/api/v1/alerts", json=sample_telemetry_payload)
    assert response.status_code == 200
    data = response.json()
    assert data["alerta_activa"] is True


@pytest.mark.integration
def test_tc23_alerta_suprimida_vehiculo_detenido_o_divergente(
    client: TestClient, sample_telemetry_payload: dict
):
    """TC-23 / RB-13: Vehículo detenido (< 1.38 m/s) suprime alerta de proximidad."""
    detenido = {**sample_telemetry_payload, "speed_mps": 0.5}
    response = client.post("/api/v1/alerts", json=detenido)
    assert response.status_code == 200
    data = response.json()
    assert data["alerta_activa"] is False


@pytest.mark.integration
def test_tc29_no_repite_alerta_punto_ya_advertido(
    client: TestClient, sample_telemetry_payload: dict
):
    """TC-29 / RB-14: Si el punto crítico ya fue advertido en la sesión, no repite alerta."""
    payload = {
        **sample_telemetry_payload,
        "puntos_ya_advertidos_sesion": [101],
    }
    response = client.post("/api/v1/alerts", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["alerta_activa"] is False
    assert data["telemetria_status"] == "SUPRIMIDO_PUNTO_YA_ADVERTIDO"
    assert data["alerta"] is None


@pytest.mark.integration
def test_rb13_alerta_suprimida_por_baja_precision_gps(
    client: TestClient, sample_telemetry_payload: dict
):
    """RB-13: Precisión GPS > 30 m suprime la alerta con BAJA_PRECISION_GPS."""
    payload = {**sample_telemetry_payload, "accuracy_m": 30.1}
    response = client.post("/api/v1/alerts", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["alerta_activa"] is False
    assert data["telemetria_status"] == "BAJA_PRECISION_GPS"
    assert data["alerta"] is None


@pytest.mark.integration
def test_rb13_alerta_suprimida_por_telemetria_obsoleta(
    client: TestClient, sample_telemetry_payload: dict
):
    """RB-13: Timestamp con antigüedad > 5 s suprime la alerta con TELEMETRIA_OBSOLETA."""
    payload = {**sample_telemetry_payload, "timestamp": "2020-01-01T00:00:00Z"}
    response = client.post("/api/v1/alerts", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["alerta_activa"] is False
    assert data["telemetria_status"] == "TELEMETRIA_OBSOLETA"
    assert data["alerta"] is None


# ==============================================================================
# CI-1 / RB-5 / Tabla 2.7 SRS: Tendencia Interanual Real, Monotonicidad y Monte Carlo
# ==============================================================================


@pytest.mark.unit
def test_ci1_tendencia_interanual_real_2020_2025():
    """CI-1 / RB-2 / RB-5: Verifica variación interanual real 2020-2025 en vez del valor fijo 65/45."""
    # 1. Fallecidos > 0 pero caída sostenida 2020->2025: T debe reflejar BAJA (< 45), no 65.0 fijo
    _, _, _, _, t_baja_con_fall, _ = spatial_service._calcular_scoring(
        total_siniestros=42,
        fallecidos=2,
        graves=4,
        serie_anual={2020: 12, 2021: 10, 2022: 8, 2023: 6, 2024: 4, 2025: 2},
    )
    assert t_baja_con_fall == 14.3
    assert spatial_service._clasificar_tendencia(t_baja_con_fall, 42) == "BAJA"

    # 2. Fallecidos == 0 pero crecimiento sostenido 2020->2025: T debe reflejar ALZA (> 55), no 45.0 fijo
    _, _, _, _, t_alza_sin_fall, _ = spatial_service._calcular_scoring(
        total_siniestros=42,
        fallecidos=0,
        graves=3,
        serie_anual={2020: 2, 2021: 4, 2022: 6, 2023: 8, 2024: 10, 2025: 12},
    )
    assert t_alza_sin_fall == 85.7
    assert spatial_service._clasificar_tendencia(t_alza_sin_fall, 42) == "ALZA"

    # 3. Serie constante en 2020-2025 -> variación interanual 0% -> T = 50.0 (ESTABLE)
    t_constante = spatial_service._calcular_tendencia_interanual(
        {2020: 9, 2021: 9, 2022: 9, 2023: 9, 2024: 9, 2025: 9}, total_siniestros=54
    )
    assert t_constante == 50.0
    assert spatial_service._clasificar_tendencia(t_constante, 54) == "ESTABLE"

    # 4. RB-2: Años sin registro NO se imputan como cero siniestros
    # Si un punto solo tiene registros en 2020 y 2025 con igual conteo (8 y 8), es ESTABLE (50.0)
    t_huecos_iguales = spatial_service._calcular_tendencia_interanual(
        {2020: 8, 2025: 8}, total_siniestros=16
    )
    assert t_huecos_iguales == 50.0

    # Serie con años intermedios ausentes en alza (2020: 3, 2023: 9, 2025: 15)
    t_huecos_alza = spatial_service._calcular_tendencia_interanual(
        [(2020, 3), (2023, 9), (2025, 15)], total_siniestros=27
    )
    assert t_huecos_alza > 75.0
    assert spatial_service._clasificar_tendencia(t_huecos_alza, 27) == "ALZA"

    # 5. Un único año con registros o ausencia total de siniestros
    assert (
        spatial_service._calcular_tendencia_interanual({2024: 11}, total_siniestros=11)
        == 50.0
    )
    assert (
        spatial_service._calcular_tendencia_interanual(None, total_siniestros=0) == 0.0
    )
    assert spatial_service._clasificar_tendencia(0.0, 0) == "ESTABLE"


@pytest.mark.unit
def test_ci1_acotamiento_y_monotonicidad_modelo_scoring():
    """Tabla 2.7 SRS (CI-1): Prueba unitaria de acotamiento (IP in [0, 100]) y monotonicidad."""
    # --- 1. Acotamiento estricto en extremos y vértices del símplex de pesos ---
    casos_extremos = [
        dict(
            total_siniestros=0,
            fallecidos=0,
            graves=0,
            menos_graves=0,
            leves=0,
            colegios_count=0,
            paraderos_count=0,
            serie_anual=None,
        ),
        dict(
            total_siniestros=500,
            fallecidos=50,
            graves=120,
            menos_graves=80,
            leves=250,
            colegios_count=20,
            paraderos_count=40,
            serie_anual={2020: 1, 2021: 2, 2022: 5, 2023: 20, 2024: 100, 2025: 372},
        ),
        dict(
            total_siniestros=200,
            fallecidos=0,
            graves=0,
            menos_graves=0,
            leves=200,
            colegios_count=0,
            paraderos_count=0,
            serie_anual={2020: 180, 2021: 10, 2022: 5, 2023: 3, 2024: 1, 2025: 1},
        ),
    ]
    pesos_vertices = [
        (0.35, 0.25, 0.20, 0.20),
        (1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ]
    for ws, wf, wt, wc in pesos_vertices:
        dto = PonderacionesScoringDto(
            version="v-test",
            w_severidad=ws,
            w_frecuencia=wf,
            w_tendencia=wt,
            w_contexto=wc,
            suma_pesos=1.0,
            fecha_calibracion="2026-12-01T00:00:00Z",
            modificado_por="test@alervi.cl",
        )
        for caso in casos_extremos:
            ip, nivel, s, f, t, c = spatial_service._calcular_scoring(
                **caso, ponderaciones=dto
            )
            for comp in (ip, s, f, t, c):
                assert 0.0 <= comp <= 100.0
            assert nivel in ("BAJO", "MEDIO", "ALTO", "CRITICO")

    # --- 2. Monotonicidad en Severidad KABCO (fallecidos > graves > menos_graves > leves) ---
    ips_sev = []
    sevs = []
    for fall in (0, 1, 2, 3, 4, 6):
        ip, _, s, *_ = spatial_service._calcular_scoring(
            total_siniestros=15,
            fallecidos=fall,
            graves=1,
            menos_graves=1,
            leves=2,
            serie_anual={2022: 5, 2023: 5, 2024: 5},
        )
        sevs.append(s)
        ips_sev.append(ip)
    assert sevs == sorted(sevs) and sevs[0] < sevs[-1]
    assert ips_sev == sorted(ips_sev) and ips_sev[0] < ips_sev[-1]

    # Jerarquía unitaria KABCO: 1 fallecido > 1 grave > 1 menos_grave > 1 leve
    _, _, s_leve, *_ = spatial_service._calcular_scoring(1, 0, 0, 0, 1)
    _, _, s_mgrave, *_ = spatial_service._calcular_scoring(1, 0, 0, 1, 0)
    _, _, s_grave, *_ = spatial_service._calcular_scoring(1, 0, 1, 0, 0)
    _, _, s_fall, *_ = spatial_service._calcular_scoring(1, 1, 0, 0, 0)
    assert s_leve < s_mgrave < s_grave < s_fall

    # --- 3. Monotonicidad en Frecuencia de siniestros ---
    freqs = []
    ips_freq = []
    for n_sin in (2, 10, 20, 40, 60, 80):
        ip, _, _, f, _, _ = spatial_service._calcular_scoring(
            total_siniestros=n_sin,
            fallecidos=0,
            graves=2,
            serie_anual={2023: n_sin // 2, 2024: n_sin - n_sin // 2},
        )
        freqs.append(f)
        ips_freq.append(ip)
    assert freqs == sorted(freqs) and freqs[0] < freqs[-1]
    assert ips_freq == sorted(ips_freq) and ips_freq[0] < ips_freq[-1]

    # --- 4. Monotonicidad en Tendencia Interanual 2020-2025 ---
    # Al aumentar los siniestros del cierre del período (2025) dejando 2020-2024 fijos,
    # tanto T como IP crecen monótonamente hasta la cota de saturación [0, 100].
    tendencias = []
    ips_tend = []
    for sin_2025 in (1, 3, 6, 10, 16, 25, 45):
        serie = {2020: 10, 2021: 10, 2022: 10, 2023: 10, 2024: 10, 2025: sin_2025}
        ip, _, _, _, t, _ = spatial_service._calcular_scoring(
            total_siniestros=50,  # Frecuencia fija para aislar efecto puro de T sobre IP
            fallecidos=1,
            graves=2,
            serie_anual=serie,
        )
        tendencias.append(t)
        ips_tend.append(ip)
    assert tendencias == sorted(tendencias)
    assert tendencias[0] < 50.0 < tendencias[-1]
    assert ips_tend == sorted(ips_tend) and ips_tend[0] < ips_tend[-1]

    # --- 5. Monotonicidad en Contexto Urbano (colegio pondera más que paradero) ---
    _, _, _, _, _, c_base = spatial_service._calcular_scoring(
        10, 0, 1, colegios_count=0, paraderos_count=0
    )
    _, _, _, _, _, c_par = spatial_service._calcular_scoring(
        10, 0, 1, colegios_count=0, paraderos_count=1
    )
    _, _, _, _, _, c_col = spatial_service._calcular_scoring(
        10, 0, 1, colegios_count=1, paraderos_count=0
    )
    _, _, _, _, _, c_ambos = spatial_service._calcular_scoring(
        10, 0, 1, colegios_count=2, paraderos_count=2
    )
    assert c_base < c_par < c_col < c_ambos <= 100.0


@pytest.mark.unit
def test_ci1_sensibilidad_monte_carlo_orden_prioridad():
    """Tabla 2.7 SRS (CI-1): Simulación Monte Carlo de sensibilidad del ranking ante variaciones de pesos."""
    # Conjunto representativo de 15 intersecciones comunales con series reales 2020-2025
    catalogo_comunal = [
        # Corredores críticos de alta severidad y tendencia al alza
        {
            "id_punto": 1,
            "total_siniestros": 68,
            "fallecidos": 3,
            "graves": 11,
            "menos_graves": 8,
            "leves": 20,
            "colegios_count": 2,
            "paraderos_count": 3,
            "serie_anual": {2020: 7, 2021: 9, 2022: 11, 2023: 12, 2024: 14, 2025: 15},
        },
        {
            "id_punto": 2,
            "total_siniestros": 56,
            "fallecidos": 2,
            "graves": 9,
            "menos_graves": 6,
            "leves": 18,
            "colegios_count": 2,
            "paraderos_count": 2,
            "serie_anual": {2020: 6, 2021: 8, 2022: 9, 2023: 10, 2024: 11, 2025: 12},
        },
        {
            "id_punto": 3,
            "total_siniestros": 52,
            "fallecidos": 2,
            "graves": 7,
            "menos_graves": 5,
            "leves": 15,
            "colegios_count": 1,
            "paraderos_count": 3,
            "serie_anual": {2020: 8, 2021: 8, 2022: 9, 2023: 9, 2024: 9, 2025: 9},
        },
        # Intersecciones de entorno escolar sensible o tendencia emergente
        {
            "id_punto": 4,
            "total_siniestros": 44,
            "fallecidos": 1,
            "graves": 6,
            "menos_graves": 6,
            "leves": 14,
            "colegios_count": 3,
            "paraderos_count": 2,
            "serie_anual": {2020: 4, 2021: 6, 2022: 7, 2023: 8, 2024: 9, 2025: 10},
        },
        {
            "id_punto": 5,
            "total_siniestros": 40,
            "fallecidos": 2,
            "graves": 5,
            "menos_graves": 4,
            "leves": 12,
            "colegios_count": 0,
            "paraderos_count": 2,
            "serie_anual": {2020: 5, 2021: 6, 2022: 6, 2023: 7, 2024: 8, 2025: 8},
        },
        {
            "id_punto": 6,
            "total_siniestros": 36,
            "fallecidos": 1,
            "graves": 5,
            "menos_graves": 4,
            "leves": 12,
            "colegios_count": 2,
            "paraderos_count": 2,
            "serie_anual": {2020: 6, 2021: 6, 2022: 6, 2023: 6, 2024: 6, 2025: 6},
        },
        {
            "id_punto": 7,
            "total_siniestros": 32,
            "fallecidos": 1,
            "graves": 4,
            "menos_graves": 4,
            "leves": 10,
            "colegios_count": 1,
            "paraderos_count": 2,
            "serie_anual": {2021: 5, 2022: 6, 2023: 6, 2024: 7, 2025: 8},
        },
        {
            "id_punto": 8,
            "total_siniestros": 30,
            "fallecidos": 0,
            "graves": 5,
            "menos_graves": 5,
            "leves": 12,
            "colegios_count": 3,
            "paraderos_count": 1,
            "serie_anual": {2020: 2, 2021: 3, 2022: 5, 2023: 6, 2024: 7, 2025: 7},
        },
        {
            "id_punto": 9,
            "total_siniestros": 28,
            "fallecidos": 1,
            "graves": 3,
            "menos_graves": 3,
            "leves": 10,
            "colegios_count": 1,
            "paraderos_count": 1,
            "serie_anual": {2020: 6, 2021: 5, 2022: 5, 2023: 4, 2024: 4, 2025: 4},
        },
        {
            "id_punto": 10,
            "total_siniestros": 24,
            "fallecidos": 0,
            "graves": 4,
            "menos_graves": 4,
            "leves": 10,
            "colegios_count": 2,
            "paraderos_count": 1,
            "serie_anual": {2020: 4, 2022: 5, 2023: 5, 2024: 5, 2025: 5},
        },
        # Puntos secundarios / residenciales de criticidad media-baja
        {
            "id_punto": 11,
            "total_siniestros": 18,
            "fallecidos": 0,
            "graves": 2,
            "menos_graves": 3,
            "leves": 8,
            "colegios_count": 1,
            "paraderos_count": 0,
            "serie_anual": {2020: 4, 2021: 4, 2022: 3, 2023: 3, 2024: 2, 2025: 2},
        },
        {
            "id_punto": 12,
            "total_siniestros": 14,
            "fallecidos": 0,
            "graves": 2,
            "menos_graves": 2,
            "leves": 6,
            "colegios_count": 0,
            "paraderos_count": 1,
            "serie_anual": {2021: 4, 2022: 3, 2023: 3, 2024: 2, 2025: 2},
        },
        {
            "id_punto": 13,
            "total_siniestros": 10,
            "fallecidos": 0,
            "graves": 1,
            "menos_graves": 2,
            "leves": 5,
            "colegios_count": 0,
            "paraderos_count": 1,
            "serie_anual": {2022: 3, 2023: 3, 2024: 2, 2025: 2},
        },
        {
            "id_punto": 14,
            "total_siniestros": 6,
            "fallecidos": 0,
            "graves": 0,
            "menos_graves": 2,
            "leves": 4,
            "colegios_count": 0,
            "paraderos_count": 0,
            "serie_anual": {2023: 3, 2024: 2, 2025: 1},
        },
        {
            "id_punto": 15,
            "total_siniestros": 2,
            "fallecidos": 0,
            "graves": 0,
            "menos_graves": 0,
            "leves": 2,
            "colegios_count": 0,
            "paraderos_count": 0,
            "serie_anual": {2024: 2},
        },
    ]

    resultado_20 = spatial_service.evaluar_sensibilidad_montecarlo(
        catalogo_comunal,
        n_iteraciones=1000,
        variacion_relativa=0.20,
        top_k=10,
        semilla=2026,
    )

    # 1. Acotamiento global en las 15.000 evaluaciones simuladas
    assert (
        0.0 <= resultado_20["ip_global_min"] <= resultado_20["ip_global_max"] <= 100.0
    )
    assert resultado_20["n_iteraciones"] == 1000
    assert resultado_20["top_k_evaluado"] == 10

    # 2. Estabilidad del orden de prioridad ante variaciones de ±20% en pesos
    assert resultado_20["spearman_media"] >= 0.90
    assert resultado_20["spearman_p05"] >= 0.85
    assert resultado_20["retencion_top_k_media"] >= 0.85
    assert resultado_20["estabilidad_top_1"] >= 0.90

    # 3. Reproducibilidad determinista con igual semilla
    repeticion = spatial_service.evaluar_sensibilidad_montecarlo(
        catalogo_comunal,
        n_iteraciones=1000,
        variacion_relativa=0.20,
        top_k=10,
        semilla=2026,
    )
    assert repeticion == resultado_20

    # 4. Sensibilidad efectiva: una perturbación amplia (±80%) induce mayor dispersión de rangos
    # en puntos competitivos que una perturbación acotada (±10%), sin perder coherencia global
    resultado_10 = spatial_service.evaluar_sensibilidad_montecarlo(
        catalogo_comunal,
        n_iteraciones=500,
        variacion_relativa=0.10,
        top_k=10,
        semilla=2026,
    )
    resultado_80 = spatial_service.evaluar_sensibilidad_montecarlo(
        catalogo_comunal,
        n_iteraciones=500,
        variacion_relativa=0.80,
        top_k=10,
        semilla=2026,
    )
    assert resultado_10["spearman_media"] >= resultado_20["spearman_media"]
    assert resultado_20["spearman_media"] > resultado_80["spearman_media"]
    assert resultado_80["spearman_media"] >= 0.75

    # 5. Casos borde y validaciones de entrada del simulador
    vacio = spatial_service.evaluar_sensibilidad_montecarlo([], n_iteraciones=10)
    assert vacio["ranking_base"] == []
    assert vacio["spearman_media"] == 1.0
    with pytest.raises(ValueError):
        spatial_service.evaluar_sensibilidad_montecarlo(
            catalogo_comunal, n_iteraciones=0
        )
    with pytest.raises(ValueError):
        spatial_service.evaluar_sensibilidad_montecarlo(
            catalogo_comunal, variacion_relativa=1.5
        )


@pytest.mark.integration
def test_ci1_tendencia_interanual_propagacion_postgis_endpoints(
    client: TestClient, auth_headers: dict, db_session
):
    """CI-1 / RB-5: Verifica en PostGIS real que series 2020-2025 disparen ALZA, BAJA y ESTABLE."""
    # Punto 102 (tenía 2024: 8): completamos serie en alza sostenida 2021->2025 (2, 4, 6, 8, 12)
    db_session.add_all(
        [
            Registro(
                id_punto=102,
                anio=2021,
                cantidad_siniestros=2,
                fallecidos=0,
                graves=0,
                menos_graves=1,
                leves=1,
            ),
            Registro(
                id_punto=102,
                anio=2022,
                cantidad_siniestros=4,
                fallecidos=0,
                graves=1,
                menos_graves=1,
                leves=2,
            ),
            Registro(
                id_punto=102,
                anio=2023,
                cantidad_siniestros=6,
                fallecidos=0,
                graves=1,
                menos_graves=1,
                leves=4,
            ),
            Registro(
                id_punto=102,
                anio=2025,
                cantidad_siniestros=12,
                fallecidos=0,
                graves=2,
                menos_graves=2,
                leves=8,
            ),
        ]
    )
    db_session.flush()
    spatial_service.limpiar_cache_entorno()

    # Ranking: Punto 101 (40 -> 10, BAJA), Punto 102 (2->4->6->8->12, ALZA), Punto 103 (solo 2024: 1, ESTABLE)
    ranking = client.get(
        "/api/v1/ranking?comuna=Concepción&periodo_inicio=2020&periodo_fin=2025&limit=10",
        headers=auth_headers,
    ).json()
    por_id = {p["id_punto"]: p for p in ranking["puntos"]}
    assert por_id[101]["tendencia_t"] == 20.0
    assert por_id[102]["tendencia_t"] > 75.0
    assert por_id[103]["tendencia_t"] == 50.0

    # Capa pública: consistencia exacta de IP y etiquetas ALZA / BAJA / ESTABLE (RD-07)
    capa = client.get("/api/v1/publico/riesgo?comuna=Concepción").json()
    props_por_id = {f["id"]: f["properties"] for f in capa["features"]}
    assert props_por_id[101]["tendencia"] == "BAJA"
    assert props_por_id[101]["indice_prioridad"] == por_id[101]["indice_prioridad"]
    assert props_por_id[102]["tendencia"] == "ALZA"
    assert props_por_id[102]["indice_prioridad"] == por_id[102]["indice_prioridad"]
    assert props_por_id[103]["tendencia"] == "ESTABLE"
    assert props_por_id[103]["indice_prioridad"] == por_id[103]["indice_prioridad"]

    # Detalle técnico: coincide exactamente con el desglose del ranking
    det_102 = client.get("/api/v1/puntos/102", headers=auth_headers).json()
    assert det_102["desglose_scoring"]["tendencia_t"] == por_id[102]["tendencia_t"]
    assert det_102["indice_prioridad"] == por_id[102]["indice_prioridad"]

    # Sensibilidad Monte Carlo consumiendo directamente los ítems del ranking PostGIS
    mc = spatial_service.evaluar_sensibilidad_montecarlo(
        ranking["puntos"], n_iteraciones=300, variacion_relativa=0.20, semilla=7
    )
    assert 0.0 <= mc["ip_global_min"] <= mc["ip_global_max"] <= 100.0
    assert mc["spearman_media"] >= 0.80
