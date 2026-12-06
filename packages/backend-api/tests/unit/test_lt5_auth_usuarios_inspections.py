"""Pruebas unitarias para el alcance LT-5 Acotado (auth, usuarios e inspecciones)."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.core.database import get_db
from app.core.security import (
    _active_user,
    create_access_token,
    create_first_access_ticket,
    decode_access_token,
    decode_first_access_ticket,
    get_current_user,
    require_admin,
)
from app.main import app
from app.schemas.api_models import (
    FichaInspeccionListResponse,
    UsuarioCreateResponse,
    UsuarioResponse,
)
from app.services import crud_service, storage_service


class _FakeQuery:
    def __init__(self, user):
        self._user = user

    def filter(self, *args, **kwargs):
        return self

    def first(self):
        return self._user


class _FakeDB:
    def __init__(self, user=None):
        self.user = user

    def query(self, model):
        return _FakeQuery(self.user)

    def rollback(self):
        return None


@pytest.fixture
def isolated_client():
    """Cliente aislado que limpia dependency_overrides al finalizar cada test."""
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


# ============================================================================
# 1. SEGURIDAD: version_sesion y ticket de primer acceso
# ============================================================================
def test_version_sesion_token_sin_claim_se_trata_como_cero():
    user = SimpleNamespace(
        id_usuario=10,
        correo="insp@alervi.test",
        rol="inspector",
        activo=True,
        version_sesion=0,
        requiere_cambio_clave=False,
    )
    db = _FakeDB(user)
    token = create_access_token(
        {
            "sub": "10",
            "id_usuario": 10,
            "correo": "insp@alervi.test",
            "rol": "inspector",
        }
    )
    claims = decode_access_token(token)
    resolved = _active_user(db, claims)
    assert resolved["version_sesion"] == 0
    assert resolved["rol"] == "inspector"


def test_version_sesion_revocacion_inmediata_sin_cache():
    user = SimpleNamespace(
        id_usuario=11,
        correo="insp2@alervi.test",
        rol="inspector",
        activo=True,
        version_sesion=1,
        requiere_cambio_clave=False,
    )
    db = _FakeDB(user)
    token = create_access_token(
        {
            "sub": "11",
            "id_usuario": 11,
            "correo": "insp2@alervi.test",
            "rol": "inspector",
            "version_sesion": 1,
        }
    )
    claims = decode_access_token(token)
    assert _active_user(db, claims)["version_sesion"] == 1

    # Incrementar version_sesion debe revocar inmediatamente sin ventana de 30s
    user.version_sesion = 2
    with pytest.raises(HTTPException) as exc:
        _active_user(db, claims)
    assert exc.value.status_code == 401


def test_active_user_rechaza_cuenta_con_requiere_cambio_clave():
    user = SimpleNamespace(
        id_usuario=12,
        correo="temp@alervi.test",
        rol="inspector",
        activo=True,
        version_sesion=0,
        requiere_cambio_clave=True,
    )
    db = _FakeDB(user)
    claims = {
        "sub": "12",
        "id_usuario": 12,
        "correo": "temp@alervi.test",
        "rol": "inspector",
        "version_sesion": 0,
    }
    with pytest.raises(HTTPException) as exc:
        _active_user(db, claims)
    assert exc.value.status_code == 401


def test_ticket_primer_acceso_no_sirve_como_token_de_sesion():
    ticket = create_first_access_ticket(
        {
            "sub": "15",
            "id_usuario": 15,
            "correo": "nuevo@alervi.test",
            "rol": "inspector",
            "version_sesion": 0,
        }
    )
    decoded = decode_first_access_ticket(ticket)
    assert decoded["tipo"] == "primer_acceso"
    assert decoded["version_sesion"] == 0

    with pytest.raises(ValueError):
        decode_access_token(ticket)

    normal_token = create_access_token(
        {
            "sub": "15",
            "id_usuario": 15,
            "correo": "nuevo@alervi.test",
            "rol": "inspector",
            "version_sesion": 0,
        }
    )
    with pytest.raises(ValueError):
        decode_first_access_ticket(normal_token)


# ============================================================================
# 2. ENDPOINTS AUTH: /api/v1/auth/me y /api/v1/auth/primer-acceso
# ============================================================================
def test_auth_me_retorna_perfil_con_total_fichas(isolated_client, monkeypatch):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    app.dependency_overrides[get_current_user] = lambda: {
        "id_usuario": 7,
        "correo": "insp@alervi.test",
        "rol": "inspector",
        "version_sesion": 0,
    }
    monkeypatch.setattr(
        crud_service,
        "obtener_usuario_por_id",
        lambda db, uid: UsuarioResponse(
            id_usuario=uid,
            correo="insp@alervi.test",
            rol="inspector",
            activo=True,
            requiere_cambio_clave=False,
            total_fichas=4,
        ),
    )

    res = isolated_client.get("/api/v1/auth/me")
    assert res.status_code == 200
    body = res.json()
    assert body["id_usuario"] == 7
    assert body["total_fichas"] == 4
    assert body["requiere_cambio_clave"] is False


def test_auth_me_rechaza_ticket_primer_acceso(isolated_client):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    ticket = create_first_access_ticket(
        {
            "sub": "7",
            "id_usuario": 7,
            "correo": "insp@alervi.test",
            "rol": "inspector",
            "version_sesion": 0,
        }
    )
    res = isolated_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {ticket}"}
    )
    assert res.status_code == 401


def test_primer_acceso_exitoso_y_errores(isolated_client, monkeypatch):
    user = SimpleNamespace(
        id_usuario=20,
        correo="nuevo@alervi.test",
        rol="inspector",
        activo=True,
        version_sesion=0,
        requiere_cambio_clave=True,
    )
    db = _FakeDB(user)
    app.dependency_overrides[get_db] = lambda: db

    def fake_cambiar_clave(db_arg, uid, clave_nueva, current_user=None):
        user.version_sesion += 1
        user.requiere_cambio_clave = False
        return UsuarioResponse(
            id_usuario=uid,
            correo=user.correo,
            rol=user.rol,
            activo=True,
            requiere_cambio_clave=False,
            total_fichas=0,
        )

    monkeypatch.setattr(
        crud_service, "cambiar_clave_usuario", fake_cambiar_clave, raising=False
    )

    ticket = create_first_access_ticket(
        {
            "sub": "20",
            "id_usuario": 20,
            "correo": "nuevo@alervi.test",
            "rol": "inspector",
            "version_sesion": 0,
        }
    )

    res_ok = isolated_client.post(
        "/api/v1/auth/primer-acceso",
        json={"ticket_primer_acceso": ticket, "clave_nueva": "NuevaClave2026*"},
    )
    assert res_ok.status_code == 200
    assert res_ok.headers.get("cache-control") == "no-store"
    data = res_ok.json()
    assert data["requiere_cambio_clave"] is False
    assert data["access_token"] is not None
    claims = decode_access_token(data["access_token"])
    assert claims["version_sesion"] == 1

    # Reusar el mismo ticket (version_sesion ya es 1) debe fallar con 401
    res_reused = isolated_client.post(
        "/api/v1/auth/primer-acceso",
        json={"ticket_primer_acceso": ticket, "clave_nueva": "OtraClave2026*"},
    )
    assert res_reused.status_code == 401

    # Ticket válido en versión pero con requiere_cambio_clave=False -> 409
    ticket_v1 = create_first_access_ticket(
        {
            "sub": "20",
            "id_usuario": 20,
            "correo": "nuevo@alervi.test",
            "rol": "inspector",
            "version_sesion": 1,
        }
    )
    res_conflict = isolated_client.post(
        "/api/v1/auth/primer-acceso",
        json={"ticket_primer_acceso": ticket_v1, "clave_nueva": "OtraClave2026*"},
    )
    assert res_conflict.status_code == 409

    # Cuenta inactiva -> 403
    user.activo = False
    res_inactive = isolated_client.post(
        "/api/v1/auth/primer-acceso",
        json={"ticket_primer_acceso": ticket_v1, "clave_nueva": "OtraClave2026*"},
    )
    assert res_inactive.status_code == 403


# ============================================================================
# 3. REGLAS DE PROTECCIÓN EN POST / PATCH /api/v1/usuarios
# ============================================================================
def test_post_usuarios_bloquea_administrador_y_envia_no_store_con_temporal(
    isolated_client, monkeypatch
):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    app.dependency_overrides[require_admin] = lambda: {
        "id_usuario": 1,
        "correo": "admin@alervi.test",
        "rol": "administrador",
    }

    mock_crear = MagicMock(
        return_value=UsuarioCreateResponse(
            id_usuario=30,
            correo="insp.nuevo@alervi.test",
            rol="inspector",
            activo=True,
            requiere_cambio_clave=True,
            total_fichas=0,
            clave_temporal="Temp-9xK2mP4q!",
        )
    )
    monkeypatch.setattr(crud_service, "crear_usuario", mock_crear)

    res_admin = isolated_client.post(
        "/api/v1/usuarios",
        json={"correo": "otro.admin@alervi.test", "rol": "administrador"},
    )
    assert res_admin.status_code == 403
    mock_crear.assert_not_called()

    res_insp = isolated_client.post(
        "/api/v1/usuarios",
        json={"correo": "insp.nuevo@alervi.test", "rol": "inspector"},
    )
    assert res_insp.status_code == 201
    assert res_insp.headers.get("cache-control") == "no-store"
    assert res_insp.json()["clave_temporal"] == "Temp-9xK2mP4q!"
    assert res_insp.json()["requiere_cambio_clave"] is True


def test_patch_usuarios_reglas_de_proteccion(isolated_client, monkeypatch):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    app.dependency_overrides[require_admin] = lambda: {
        "id_usuario": 1,
        "correo": "admin@alervi.test",
        "rol": "administrador",
    }

    usuarios = {
        1: UsuarioResponse(
            id_usuario=1,
            correo="admin@alervi.test",
            rol="administrador",
            activo=True,
            requiere_cambio_clave=False,
            total_fichas=0,
        ),
        2: UsuarioResponse(
            id_usuario=2,
            correo="insp@alervi.test",
            rol="inspector",
            activo=True,
            requiere_cambio_clave=False,
            total_fichas=2,
        ),
        3: UsuarioResponse(
            id_usuario=3,
            correo="inactivo@alervi.test",
            rol="inspector",
            activo=False,
            requiere_cambio_clave=False,
            total_fichas=1,
        ),
    }

    monkeypatch.setattr(
        crud_service, "obtener_usuario_por_id", lambda db, uid: usuarios.get(uid)
    )
    monkeypatch.setattr(
        crud_service,
        "actualizar_usuario",
        lambda db, uid, payload, current_user=None: UsuarioResponse(
            id_usuario=uid,
            correo=usuarios[uid].correo,
            rol=usuarios[uid].rol,
            activo=False,
            requiere_cambio_clave=False,
            total_fichas=usuarios[uid].total_fichas,
        ),
    )

    # Cambio de rol -> 403
    assert (
        isolated_client.patch(
            "/api/v1/usuarios/2", json={"rol": "administrador"}
        ).status_code
        == 403
    )
    # clave_nueva -> 403
    assert (
        isolated_client.patch(
            "/api/v1/usuarios/2", json={"clave_nueva": "OtraClave2026*"}
        ).status_code
        == 403
    )
    # Usuario inexistente -> 404
    assert (
        isolated_client.patch(
            "/api/v1/usuarios/999", json={"activo": False}
        ).status_code
        == 404
    )
    # Baja de administrador -> 403
    assert (
        isolated_client.patch("/api/v1/usuarios/1", json={"activo": False}).status_code
        == 403
    )
    # Reactivar cuenta inactiva -> 409
    assert (
        isolated_client.patch("/api/v1/usuarios/3", json={"activo": True}).status_code
        == 409
    )
    # Baja de inspector -> 200
    res_ok = isolated_client.patch("/api/v1/usuarios/2", json={"activo": False})
    assert res_ok.status_code == 200
    assert res_ok.json()["activo"] is False


# ============================================================================
# 4. INSPECCIONES: GET /api/v1/inspections y DELETE /api/v1/inspections/{id}
# ============================================================================
def test_get_inspections_pasa_filtros_a_servicio(isolated_client, monkeypatch):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    app.dependency_overrides[get_current_user] = lambda: {
        "id_usuario": 1,
        "correo": "admin@alervi.test",
        "rol": "administrador",
    }
    captured = {}

    def fake_listar(db, **kwargs):
        captured.update(kwargs)
        return FichaInspeccionListResponse(total=0, fichas=[])

    monkeypatch.setattr(crud_service, "listar_fichas_inspeccion", fake_listar)

    res = isolated_client.get("/api/v1/inspections?id_inspector=2&limit=10&offset=5")
    assert res.status_code == 200
    assert res.json() == {"total": 0, "fichas": []}
    assert captured["id_inspector"] == 2
    assert captured["limit"] == 10
    assert captured["offset"] == 5


def test_delete_ficha_404_y_borrado_post_commit_best_effort(
    isolated_client, monkeypatch, caplog
):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    app.dependency_overrides[require_admin] = lambda: {
        "id_usuario": 1,
        "correo": "admin@alervi.test",
        "rol": "administrador",
    }

    deleted_paths = []

    def fake_delete_photo(ruta):
        deleted_paths.append(ruta)
        if ruta == "fichas/fail.jpg":
            raise RuntimeError("disco lleno")

    monkeypatch.setattr(storage_service, "delete_photo", fake_delete_photo)

    # Caso 1: ficha no encontrada -> 404, no borra fotos
    monkeypatch.setattr(
        crud_service,
        "eliminar_ficha_inspeccion",
        lambda db, id_ficha, current_user=None: None,
        raising=False,
    )
    res_404 = isolated_client.delete("/api/v1/inspections/999")
    assert res_404.status_code == 404
    assert deleted_paths == []

    # Caso 2: ficha eliminada con 2 fotos, una falla al borrar archivo -> 204 + log warning
    monkeypatch.setattr(
        crud_service,
        "eliminar_ficha_inspeccion",
        lambda db, id_ficha, current_user=None: ["fichas/ok.jpg", "fichas/fail.jpg"],
        raising=False,
    )
    with caplog.at_level("WARNING", logger="alervi.api"):
        res_204 = isolated_client.delete("/api/v1/inspections/42")

    assert res_204.status_code == 204
    assert res_204.content == b""
    assert deleted_paths == ["fichas/ok.jpg", "fichas/fail.jpg"]
    assert any("fichas/fail.jpg" in rec.message for rec in caplog.records)


def test_delete_ficha_rechaza_rol_inspector(isolated_client):
    app.dependency_overrides[get_db] = lambda: _FakeDB()
    app.dependency_overrides[get_current_user] = lambda: {
        "id_usuario": 2,
        "correo": "insp@alervi.test",
        "rol": "inspector",
    }
    res = isolated_client.delete("/api/v1/inspections/42")
    assert res.status_code == 403
