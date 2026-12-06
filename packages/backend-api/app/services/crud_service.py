"""Operaciones municipales respaldadas por PostgreSQL y almacenamiento de fotografías."""

import logging
import math
import secrets
import threading
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException
from sqlalchemy import desc, func
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.persistence import persistent
from app.core.security import (
    create_access_token,
    create_first_access_ticket,
    get_password_hash,
    invalidate_user_cache,
    verify_mfa_code,
    verify_password,
)
from app.models.db_models import (
    Comuna,
    EventoAuditoria,
    FactorRiesgo,
    FichaInspeccion,
    Fotografia,
    PuntoCritico,
    Registro,
    Usuario,
)
from app.schemas.api_models import (
    AuditoriaListResponse,
    CargaDatosBatchRequest,
    CargaDatosResponse,
    EventoAuditoriaResponse,
    FactorRiesgoCreateRequest,
    FactorRiesgoDto,
    FactorRiesgoUpdateRequest,
    FichaInspeccionCreateRequest,
    FichaInspeccionListResponse,
    FichaInspeccionResponse,
    FichaInspeccionUpdateRequest,
    FotografiaResponse,
    LoginRequest,
    LoginResponse,
    PonderacionesScoringDto,
    PonderacionesUpdateRequest,
    PuntoInspeccionesResumen,
    RegistroRechazadoDetalle,
    ResumenInspeccionesResponse,
    UsuarioCreateRequest,
    UsuarioListResponse,
    UsuarioProvisionResponse,
    UsuarioResponse,
    UsuarioUpdateRequest,
)
from app.services import storage_service

logger = logging.getLogger(__name__)

_PONDERACIONES_VIGENTES = {
    "version": "v1.0-oficial-2026",
    "w_severidad": 0.35,
    "w_frecuencia": 0.25,
    "w_tendencia": 0.20,
    "w_contexto": 0.20,
    "fecha_calibracion": "2026-10-10T12:00:00Z",
    "modificado_por": "admin@alervi.test",
    "descripcion_cambio": "Calibración oficial inicial.",
    "es_vigente": True,
}


class LoginAttemptTracker:
    """Conteo de intentos consecutivos y bloqueo temporal de cuenta (RNF-S-6)."""

    def __init__(self, max_attempts: int = 5, lockout_duration_seconds: int = 900):
        self.max_attempts = max_attempts
        self.lockout_duration_seconds = lockout_duration_seconds
        self._lock = threading.Lock()
        self._records: dict = {}

    def is_locked(self, correo: str) -> bool:
        c = (correo or "").strip().lower()
        with self._lock:
            rec = self._records.get(c)
            if not rec or not rec.get("bloqueado_hasta"):
                return False
            if datetime.now(timezone.utc) < rec["bloqueado_hasta"]:
                return True
            del self._records[c]
            return False

    def register_failed_attempt(self, correo: str) -> Tuple[int, bool]:
        c = (correo or "").strip().lower()
        now = datetime.now(timezone.utc)
        with self._lock:
            rec = self._records.get(c)
            if rec and rec.get("bloqueado_hasta"):
                if now < rec["bloqueado_hasta"]:
                    return rec["intentos"], True
                rec = None
            if not rec:
                rec = {"intentos": 0, "bloqueado_hasta": None}
                self._records[c] = rec
            rec["intentos"] += 1
            rec["ultimo_fallo"] = now
            locked = rec["intentos"] >= self.max_attempts
            if locked:
                rec["bloqueado_hasta"] = now + timedelta(
                    seconds=self.lockout_duration_seconds
                )
            return rec["intentos"], locked

    def reset_attempts(self, correo: str) -> None:
        with self._lock:
            self._records.pop((correo or "").strip().lower(), None)

    def reset_all(self) -> None:
        with self._lock:
            self._records.clear()


_login_tracker = LoginAttemptTracker(
    settings.auth_max_failed_attempts, settings.auth_lockout_duration_seconds
)


def reset_login_attempts(correo: Optional[str] = None) -> None:
    if correo:
        _login_tracker.reset_attempts(correo)
    else:
        _login_tracker.reset_all()


def _add_event(
    db: Session,
    accion: str,
    uid: Optional[int],
    entidad: Optional[str],
    entity_id: Optional[int],
):
    event = EventoAuditoria(
        id_usuario=uid,
        accion=accion,
        entidad_afectada=entidad,
        id_afectado=entity_id,
        fecha_hora=datetime.now(timezone.utc),
    )
    db.add(event)
    return event


@persistent
def registrar_evento_auditoria(
    db: Session,
    accion: str,
    id_usuario: Optional[int] = None,
    correo_usuario: Optional[str] = None,
    entidad_afectada: Optional[str] = None,
    id_afectado: Optional[int] = None,
    detalles: Optional[str] = None,
) -> EventoAuditoria:
    """No confirma un evento si la base no lo ha guardado."""
    event = _add_event(db, accion, id_usuario, entidad_afectada, id_afectado)
    db.commit()
    db.refresh(event)
    return event


def _usuario_response(user: Usuario, total_fichas: int = 0) -> UsuarioResponse:
    return UsuarioResponse(
        id_usuario=user.id_usuario,
        correo=user.correo,
        rol=user.rol,
        activo=user.activo,
        requiere_cambio_clave=bool(user.requiere_cambio_clave),
        total_fichas=total_fichas,
        fecha_creacion=None,
    )


def _usuario_provision_response(
    user: Usuario, clave_temporal: Optional[str]
) -> UsuarioProvisionResponse:
    base = _usuario_response(user)
    return UsuarioProvisionResponse(
        **base.model_dump(),
        clave_temporal=clave_temporal,
    )


def _contar_fichas_usuario(db: Session, id_usuario: int) -> int:
    return int(
        db.query(func.count(FichaInspeccion.id_ficha))
        .filter(FichaInspeccion.id_usuario == id_usuario)
        .scalar()
        or 0
    )


def _lock_usuario_activo(db: Session, current_user: Optional[dict]) -> int:
    """Bloquea la fila del usuario para serializar escrituras y bajas."""
    if not current_user:
        raise HTTPException(401, "Autenticación requerida.")
    uid = current_user.get("id_usuario")
    user = (
        db.query(Usuario)
        .filter(Usuario.id_usuario == uid)
        .with_for_update()
        .first()
    )
    if not user or not user.activo:
        raise HTTPException(403, "La cuenta de la sesión ya no está disponible.")
    return uid


@persistent
def authenticate_user(db: Session, payload: LoginRequest) -> LoginResponse:
    correo = payload.correo.strip().lower()
    user = db.query(Usuario).filter(Usuario.correo == correo).first()
    uid = user.id_usuario if user else None

    def audit(accion: str):
        registrar_evento_auditoria(
            db, accion, uid, correo, "usuario" if user else None, uid
        )

    if _login_tracker.is_locked(correo):
        audit("login_fallido")
        raise HTTPException(
            settings.auth_lockout_status_code,
            "Cuenta bloqueada temporalmente tras 5 intentos fallidos consecutivos. Intente más tarde.",
            headers={"Retry-After": str(settings.auth_lockout_duration_seconds)},
        )

    def auth_failed(detail: str):
        _login_tracker.register_failed_attempt(correo)
        audit("login_fallido")
        raise HTTPException(401, detail, headers={"WWW-Authenticate": "Bearer"})

    if (
        not user
        or not user.activo
        or not verify_password(payload.password, user.hash_clave)
    ):
        auth_failed("Credenciales incorrectas: correo o contraseña inválida")

    if user.rol == "administrador":
        if not payload.codigo_mfa:
            audit("login_fallido")
            raise HTTPException(
                401,
                "Segundo factor de autenticación (MFA) requerido para el rol administrador",
                headers={"WWW-Authenticate": "Bearer"},
            )
        if not verify_mfa_code(payload.codigo_mfa):
            auth_failed("Código MFA inválido o expirado")

    _login_tracker.reset_attempts(correo)
    audit("login_ok")
    version_sesion = int(getattr(user, "version_sesion", 0) or 0)
    token_claims = {
        "sub": str(user.id_usuario),
        "id_usuario": user.id_usuario,
        "correo": user.correo,
        "rol": user.rol,
        "version_sesion": version_sesion,
    }
    if bool(getattr(user, "requiere_cambio_clave", False)):
        return LoginResponse(
            access_token=None,
            token_type="bearer",
            expires_in=None,
            mfa_requerido=False,
            requiere_cambio_clave=True,
            ticket_primer_acceso=create_first_access_ticket(token_claims),
            usuario=_usuario_response(user),
        )
    return LoginResponse(
        access_token=create_access_token(token_claims),
        token_type="bearer",
        expires_in=28800,
        mfa_requerido=False,
        requiere_cambio_clave=False,
        ticket_primer_acceso=None,
        usuario=_usuario_response(user),
    )


@persistent
def listar_usuarios(
    db: Session,
    rol: Optional[str] = None,
    activo: Optional[bool] = None,
    limit: int = 20,
    offset: int = 0,
) -> UsuarioListResponse:
    query = db.query(Usuario)
    if rol:
        query = query.filter(Usuario.rol == rol)
    if activo is not None:
        query = query.filter(Usuario.activo == activo)

    total = query.count()
    fichas_por_usuario = (
        db.query(
            FichaInspeccion.id_usuario.label("id_usuario"),
            func.count(FichaInspeccion.id_ficha).label("total_fichas"),
        )
        .group_by(FichaInspeccion.id_usuario)
        .subquery()
    )
    rows = (
        query.outerjoin(
            fichas_por_usuario,
            fichas_por_usuario.c.id_usuario == Usuario.id_usuario,
        )
        .with_entities(
            Usuario,
            func.coalesce(fichas_por_usuario.c.total_fichas, 0),
        )
        .order_by(Usuario.id_usuario)
        .offset(offset)
        .limit(limit)
        .all()
    )
    return UsuarioListResponse(
        total=total,
        usuarios=[
            _usuario_response(user, int(total_fichas))
            for user, total_fichas in rows
        ],
    )


@persistent
def crear_usuario(
    db: Session,
    payload: UsuarioCreateRequest,
    current_user: Optional[dict] = None,
) -> UsuarioProvisionResponse:
    if payload.rol != "inspector":
        raise HTTPException(
            403,
            "El alta de cuentas administradoras se realiza por el procedimiento de operación.",
        )

    clave_temporal: Optional[str] = None
    if payload.clave:
        hash_clave = get_password_hash(payload.clave)
        requiere_cambio_clave = False
    else:
        clave_temporal = secrets.token_urlsafe(9)
        hash_clave = get_password_hash(clave_temporal)
        requiere_cambio_clave = True

    user = Usuario(
        correo=payload.correo.strip().lower(),
        hash_clave=hash_clave,
        rol=payload.rol,
        activo=True,
        requiere_cambio_clave=requiere_cambio_clave,
        version_sesion=0,
    )
    db.add(user)
    db.flush()
    _add_event(
        db,
        "usuario_crear",
        (current_user or {}).get("id_usuario"),
        "usuario",
        user.id_usuario,
    )
    db.commit()
    db.refresh(user)
    invalidate_user_cache(user.id_usuario)
    return _usuario_provision_response(user, clave_temporal)


@persistent
def obtener_usuario_por_id(db: Session, id_usuario: int) -> Optional[UsuarioResponse]:
    user = db.query(Usuario).filter(Usuario.id_usuario == id_usuario).first()
    if not user:
        return None
    return _usuario_response(user, _contar_fichas_usuario(db, id_usuario))


@persistent
def actualizar_usuario(
    db: Session,
    id_usuario: int,
    payload: UsuarioUpdateRequest,
    current_user: Optional[dict] = None,
) -> Optional[UsuarioResponse]:
    user = (
        db.query(Usuario)
        .filter(Usuario.id_usuario == id_usuario)
        .with_for_update()
        .first()
    )
    if not user:
        return None

    if payload.rol is not None:
        raise HTTPException(403, "No se permite cambiar el rol desde este endpoint.")
    if payload.clave_nueva is not None:
        raise HTTPException(
            403, "El cambio de clave se realiza en el primer acceso del titular."
        )
    if user.rol == "administrador" and payload.activo is not None:
        raise HTTPException(
            403, "No se puede modificar el estado de una cuenta administradora."
        )

    if payload.activo is True and not user.activo:
        raise HTTPException(409, "No se puede reactivar una cuenta dada de baja.")

    if payload.activo is False:
        if not current_user or current_user.get("rol") != "administrador":
            raise HTTPException(
                403, "Solo un administrador puede dar de baja una cuenta."
            )
        user.activo = False
        user.requiere_cambio_clave = False
        user.hash_clave = get_password_hash(secrets.token_urlsafe(32))
        user.version_sesion = (user.version_sesion or 0) + 1
        _add_event(
            db,
            "usuario_desactivar",
            current_user["id_usuario"],
            "usuario",
            user.id_usuario,
        )
        db.commit()
        invalidate_user_cache(id_usuario)
        db.refresh(user)
        return _usuario_response(user, _contar_fichas_usuario(db, id_usuario))

    return _usuario_response(user, _contar_fichas_usuario(db, id_usuario))


@persistent
def cambiar_clave_usuario(
    db: Session,
    id_usuario: int,
    clave_nueva: str,
    current_user: Optional[dict] = None,
) -> Optional[UsuarioResponse]:
    """Consume el primer acceso: cambia la temporal por la clave del titular."""
    user = (
        db.query(Usuario)
        .filter(Usuario.id_usuario == id_usuario)
        .with_for_update()
        .first()
    )
    if not user:
        return None
    if current_user and current_user.get("id_usuario") != id_usuario:
        raise HTTPException(
            403, "El ticket de primer acceso no corresponde al titular."
        )
    if not user.activo:
        raise HTTPException(403, "La cuenta está dada de baja.")
    if not user.requiere_cambio_clave:
        raise HTTPException(409, "La cuenta no está pendiente de primer acceso.")
    if len(clave_nueva) < 8:
        raise HTTPException(422, "La nueva clave debe tener al menos 8 caracteres.")
    if verify_password(clave_nueva, user.hash_clave):
        raise HTTPException(422, "La nueva clave debe ser distinta de la temporal.")

    user.hash_clave = get_password_hash(clave_nueva)
    user.requiere_cambio_clave = False
    user.version_sesion = (user.version_sesion or 0) + 1
    _add_event(
        db,
        "usuario_cambiar_clave",
        (current_user or {}).get("id_usuario") or user.id_usuario,
        "usuario",
        user.id_usuario,
    )
    db.commit()
    invalidate_user_cache(id_usuario)
    db.refresh(user)
    return _usuario_response(user, _contar_fichas_usuario(db, id_usuario))


def _factor_response(factor: FactorRiesgo) -> FactorRiesgoDto:
    return FactorRiesgoDto(
        id_factor=factor.id_factor,
        nombre=factor.nombre,
        descripcion=factor.descripcion,
        activo=factor.activo,
    )


@persistent
def listar_factores_riesgo(
    db: Session, solo_activos: bool = True
) -> List[FactorRiesgoDto]:
    query = db.query(FactorRiesgo)
    if solo_activos:
        query = query.filter(FactorRiesgo.activo.is_(True))
    return [_factor_response(f) for f in query.order_by(FactorRiesgo.id_factor).all()]


@persistent
def crear_factor_riesgo(
    db: Session,
    payload: FactorRiesgoCreateRequest,
    current_user: Optional[dict] = None,
) -> FactorRiesgoDto:
    factor = FactorRiesgo(
        nombre=payload.nombre.strip(), descripcion=payload.descripcion, activo=True
    )
    db.add(factor)
    db.flush()
    _add_event(
        db,
        "factor_crear",
        (current_user or {}).get("id_usuario"),
        "factor_riesgo",
        factor.id_factor,
    )
    db.commit()
    db.refresh(factor)
    return _factor_response(factor)


@persistent
def actualizar_factor_riesgo(
    db: Session,
    id_factor: int,
    payload: FactorRiesgoUpdateRequest,
    current_user: Optional[dict] = None,
) -> Optional[FactorRiesgoDto]:
    factor = db.query(FactorRiesgo).filter(FactorRiesgo.id_factor == id_factor).first()
    if not factor:
        return None
    if payload.nombre is not None:
        factor.nombre = payload.nombre.strip()
    if payload.descripcion is not None:
        factor.descripcion = payload.descripcion
    if payload.activo is not None:
        factor.activo = payload.activo
    _add_event(
        db,
        "factor_editar",
        (current_user or {}).get("id_usuario"),
        "factor_riesgo",
        factor.id_factor,
    )
    db.commit()
    db.refresh(factor)
    return _factor_response(factor)


def obtener_ponderaciones() -> PonderacionesScoringDto:
    suma = sum(
        _PONDERACIONES_VIGENTES[k]
        for k in ("w_severidad", "w_frecuencia", "w_tendencia", "w_contexto")
    )
    return PonderacionesScoringDto(**_PONDERACIONES_VIGENTES, suma_pesos=round(suma, 4))


def calibrar_ponderaciones(
    payload: PonderacionesUpdateRequest,
    *,
    db: Optional[Session] = None,
    current_user: Optional[dict] = None,
) -> PonderacionesScoringDto:
    suma = (
        payload.w_severidad
        + payload.w_frecuencia
        + payload.w_tendencia
        + payload.w_contexto
    )
    if round(suma, 4) != 1.0:
        raise HTTPException(
            422, "La suma de ponderaciones debe ser exactamente 1.0 (RB-5)."
        )

    correo_calibrador = (current_user or {}).get("correo") or _PONDERACIONES_VIGENTES[
        "modificado_por"
    ]
    fecha_calibracion = datetime.now(timezone.utc).isoformat()

    # La API pasa db; las llamadas directas de test pueden omitirlo.
    if db is not None:
        _add_event(
            db,
            "ponderaciones_calibrar",
            (current_user or {}).get("id_usuario"),
            None,
            None,
        )
        db.commit()

    _PONDERACIONES_VIGENTES.update(
        w_severidad=payload.w_severidad,
        w_frecuencia=payload.w_frecuencia,
        w_tendencia=payload.w_tendencia,
        w_contexto=payload.w_contexto,
        version="v1.1-calibrada-2026",
        fecha_calibracion=fecha_calibracion,
        modificado_por=correo_calibrador,
        descripcion_cambio=payload.descripcion_cambio or "Calibración actualizada.",
    )
    return obtener_ponderaciones()


def _require_author(ficha: FichaInspeccion, current_user: Optional[dict]) -> int:
    if not current_user:
        raise HTTPException(401, "Autenticación requerida.")
    uid = current_user.get("id_usuario")
    if current_user.get("rol") != "inspector" or uid != ficha.id_usuario:
        raise HTTPException(
            403,
            "Solo el inspector autor de la ficha puede modificarla o adjuntar fotos (RB-11).",
        )
    return uid


def _factores_validos(db: Session, ids: Optional[List[int]]) -> List[FactorRiesgo]:
    ids = ids or []
    if len(set(ids)) != len(ids) or any(i <= 0 for i in ids):
        raise HTTPException(
            422, "Los identificadores de factores deben ser positivos y no repetidos."
        )
    factores = (
        db.query(FactorRiesgo)
        .filter(FactorRiesgo.id_factor.in_(ids), FactorRiesgo.activo.is_(True))
        .all()
        if ids
        else []
    )
    if len(factores) != len(ids):
        raise HTTPException(422, "Uno o más factores no existen o están inactivos.")
    return factores


def _validate_ficha_content(notas: Optional[str], factores) -> None:
    if not (notas or "").strip() and not factores:
        raise HTTPException(
            422,
            "La ficha requiere al menos un factor de riesgo o una nota descriptiva.",
        )


def _foto_response(foto: Fotografia) -> FotografiaResponse:
    return FotografiaResponse(
        id_foto=foto.id_foto,
        id_ficha=foto.id_ficha,
        ruta=foto.ruta,
        url=storage_service.photo_url(foto.ruta),
        tamano_bytes=None,
        fecha_subida=None,
    )


def _ficha_response(ficha: FichaInspeccion) -> FichaInspeccionResponse:
    return FichaInspeccionResponse(
        id_ficha=ficha.id_ficha,
        id_punto=ficha.id_punto,
        nombre_interseccion=f"Intersección #{ficha.id_punto} (Concepción)",
        id_inspector=ficha.id_usuario,
        correo_inspector=ficha.usuario.correo,
        fecha_visita=ficha.fecha_visita.isoformat(),
        fecha_registro=None,
        notas=ficha.notas,
        factores_riesgo=[
            _factor_response(f)
            for f in sorted(ficha.factores_riesgo, key=lambda f: f.id_factor)
        ],
        fotografias=[
            _foto_response(f)
            for f in sorted(ficha.fotografias, key=lambda f: f.id_foto)
        ],
    )


@persistent
def crear_ficha_inspeccion(
    db: Session,
    payload: FichaInspeccionCreateRequest,
    current_user: Optional[dict] = None,
) -> FichaInspeccionResponse:
    if not current_user:
        raise HTTPException(401, "Autenticación requerida.")
    if current_user.get("rol") != "inspector":
        raise HTTPException(
            403, "El registro de fichas está reservado al rol Inspector."
        )
    uid = _lock_usuario_activo(db, current_user)
    if (
        not db.query(PuntoCritico)
        .filter(PuntoCritico.id_punto == payload.id_punto)
        .first()
    ):
        raise HTTPException(404, "Punto crítico no encontrado.")
    factores = _factores_validos(db, payload.factores_riesgo_ids)
    _validate_ficha_content(payload.notas, factores)
    ficha = FichaInspeccion(
        id_punto=payload.id_punto,
        id_usuario=uid,
        fecha_visita=date.fromisoformat(payload.fecha_visita),
        notas=payload.notas,
    )
    ficha.factores_riesgo = factores
    db.add(ficha)
    db.flush()
    _add_event(db, "ficha_crear", ficha.id_usuario, "ficha_inspeccion", ficha.id_ficha)
    db.commit()
    db.refresh(ficha)
    return _ficha_response(ficha)


@persistent
def obtener_ficha_por_id(
    db: Session, id_ficha: int
) -> Optional[FichaInspeccionResponse]:
    ficha = (
        db.query(FichaInspeccion).filter(FichaInspeccion.id_ficha == id_ficha).first()
    )
    return _ficha_response(ficha) if ficha else None


@persistent
def actualizar_ficha_inspeccion(
    db: Session,
    id_ficha: int,
    payload: FichaInspeccionUpdateRequest,
    current_user: Optional[dict] = None,
) -> Optional[FichaInspeccionResponse]:
    _lock_usuario_activo(db, current_user)
    ficha = (
        db.query(FichaInspeccion)
        .filter(FichaInspeccion.id_ficha == id_ficha)
        .with_for_update()
        .first()
    )
    if not ficha:
        return None
    uid = _require_author(ficha, current_user)
    if payload.notas is not None:
        ficha.notas = payload.notas
    if payload.fecha_visita is not None:
        ficha.fecha_visita = date.fromisoformat(payload.fecha_visita)
    if payload.factores_riesgo_ids is not None:
        ficha.factores_riesgo = _factores_validos(db, payload.factores_riesgo_ids)
    _validate_ficha_content(ficha.notas, ficha.factores_riesgo)
    _add_event(db, "ficha_editar", uid, "ficha_inspeccion", ficha.id_ficha)
    db.commit()
    db.refresh(ficha)
    return _ficha_response(ficha)


@persistent
def agregar_fotografia_ficha(
    db: Session,
    id_ficha: int,
    file_bytes: Optional[bytes] = None,
    filename: str = "",
    content_type: str = "",
    current_user: Optional[dict] = None,
) -> FotografiaResponse:
    """Serializa subidas por ficha y confirma archivo, metadatos y auditoría reales."""
    _lock_usuario_activo(db, current_user)
    ficha = (
        db.query(FichaInspeccion)
        .filter(FichaInspeccion.id_ficha == id_ficha)
        .with_for_update()
        .first()
    )
    if not ficha:
        raise HTTPException(404, "Ficha de inspección no encontrada.")
    uid = _require_author(ficha, current_user)
    if file_bytes is None:
        raise HTTPException(400, "Se requiere un archivo de imagen.")
    try:
        sanitized_bytes, ext, mime = storage_service.sanitize_image_exif(
            file_bytes, filename
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if db.query(Fotografia).filter(Fotografia.id_ficha == id_ficha).count() >= 3:
        raise HTTPException(400, "La ficha admite un máximo de 3 fotografías.")
    try:
        path, url, size = storage_service.upload_photo(sanitized_bytes, ext, mime)
    except (IOError, RuntimeError) as exc:
        logger.exception("No fue posible almacenar la fotografía")
        raise HTTPException(
            502, "No fue posible almacenar la fotografía en el proveedor configurado."
        ) from exc
    try:
        foto = Fotografia(id_ficha=id_ficha, ruta=path)
        db.add(foto)
        db.flush()
        _add_event(db, "foto_subir", uid, "fotografia", foto.id_foto)
        response = FotografiaResponse(
            id_foto=foto.id_foto,
            id_ficha=id_ficha,
            ruta=path,
            url=url,
            tamano_bytes=size,
            fecha_subida=datetime.now(timezone.utc).isoformat(),
        )
        db.commit()
        return response
    except Exception:
        db.rollback()
        try:
            storage_service.delete_photo(path)
        except Exception:
            logger.exception(
                "No fue posible retirar el archivo tras fallar su registro"
            )
        raise


@persistent
def eliminar_ficha_inspeccion(
    db: Session,
    id_ficha: int,
    current_user: Optional[dict] = None,
) -> Optional[List[str]]:
    """Elimina ficha, fotos y asociaciones; devuelve las rutas para el storage."""
    if not current_user or current_user.get("rol") != "administrador":
        raise HTTPException(
            403, "Solo un administrador puede eliminar fichas de inspección."
        )
    ficha = (
        db.query(FichaInspeccion)
        .filter(FichaInspeccion.id_ficha == id_ficha)
        .with_for_update()
        .first()
    )
    if not ficha:
        return None

    rutas = [foto.ruta for foto in ficha.fotografias]
    db.delete(ficha)
    _add_event(
        db,
        "ficha_eliminar",
        current_user["id_usuario"],
        "ficha_inspeccion",
        id_ficha,
    )
    db.commit()
    return rutas


@persistent
def obtener_resumen_inspecciones(db: Session) -> ResumenInspeccionesResponse:
    """Cuenta fichas persistidas una sola vez, sin multiplicarlas por factores o fotos."""
    rows = (
        db.query(
            FichaInspeccion.id_punto,
            func.count(FichaInspeccion.id_ficha).label("total_fichas"),
        )
        .group_by(FichaInspeccion.id_punto)
        .order_by(desc("total_fichas"), FichaInspeccion.id_punto)
        .all()
    )
    puntos = [
        PuntoInspeccionesResumen(
            id_punto=row.id_punto, total_fichas_inspeccion=row.total_fichas
        )
        for row in rows
    ]
    return ResumenInspeccionesResponse(
        total_fichas_inspeccion=sum(p.total_fichas_inspeccion for p in puntos),
        puntos=puntos,
    )


@persistent
def listar_fichas_de_punto(db: Session, id_punto: int) -> List[FichaInspeccionResponse]:
    if not db.query(PuntoCritico).filter(PuntoCritico.id_punto == id_punto).first():
        raise HTTPException(404, "Punto crítico no encontrado.")
    fichas = (
        db.query(FichaInspeccion)
        .filter(FichaInspeccion.id_punto == id_punto)
        .order_by(desc(FichaInspeccion.fecha_visita), desc(FichaInspeccion.id_ficha))
        .all()
    )
    return [_ficha_response(f) for f in fichas]


@persistent
def listar_fichas_inspeccion(
    db: Session,
    id_punto: Optional[int] = None,
    id_inspector: Optional[int] = None,
    fecha_desde: Optional[str] = None,
    fecha_hasta: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
) -> FichaInspeccionListResponse:
    query = db.query(FichaInspeccion)
    if id_punto is not None:
        query = query.filter(FichaInspeccion.id_punto == id_punto)
    if id_inspector is not None:
        query = query.filter(FichaInspeccion.id_usuario == id_inspector)
    if fecha_desde:
        try:
            d_desde = date.fromisoformat(fecha_desde)
        except ValueError:
            raise HTTPException(400, "Formato inválido para fecha_desde (YYYY-MM-DD).")
        query = query.filter(FichaInspeccion.fecha_visita >= d_desde)
    if fecha_hasta:
        try:
            d_hasta = date.fromisoformat(fecha_hasta)
        except ValueError:
            raise HTTPException(400, "Formato inválido para fecha_hasta (YYYY-MM-DD).")
        query = query.filter(FichaInspeccion.fecha_visita <= d_hasta)
    total = query.count()
    fichas = (
        query.order_by(
            desc(FichaInspeccion.fecha_visita), desc(FichaInspeccion.id_ficha)
        )
        .offset(offset)
        .limit(limit)
        .all()
    )
    return FichaInspeccionListResponse(
        total=total,
        fichas=[_ficha_response(f) for f in fichas],
    )


@persistent
def listar_eventos_auditoria(
    db: Session,
    accion: Optional[str] = None,
    id_usuario: Optional[int] = None,
    limit: int = 50,
    offset: int = 0,
) -> AuditoriaListResponse:
    query = db.query(EventoAuditoria)
    if accion:
        query = query.filter(EventoAuditoria.accion == accion)
    if id_usuario is not None:
        query = query.filter(EventoAuditoria.id_usuario == id_usuario)
    return AuditoriaListResponse(
        total=query.count(),
        eventos=[
            EventoAuditoriaResponse(
                id_evento=e.id_evento,
                id_usuario=e.id_usuario,
                correo_usuario=e.usuario.correo if e.usuario else "sistema@alervi.test",
                accion=e.accion,
                entidad_afectada=e.entidad_afectada,
                id_afectado=str(e.id_afectado) if e.id_afectado is not None else None,
                fecha_hora=e.fecha_hora.isoformat(),
                detalles=f"Acción {e.accion} registrada en {e.entidad_afectada or 'sistema'}.",
            )
            for e in query.order_by(desc(EventoAuditoria.fecha_hora))
            .offset(offset)
            .limit(limit)
            .all()
        ],
    )


@persistent
def procesar_carga_vial(
    db: Session,
    payload: CargaDatosBatchRequest,
    current_user: Optional[dict] = None,
) -> CargaDatosResponse:
    """Ingesta un lote validando territorio, período y duplicados."""

    total_procesados = len(payload.registros)
    aceptados = 0
    rechazados = 0
    duplicados = 0
    detalles_rechazo: List[RegistroRechazadoDetalle] = []
    ids_puntos: dict = {}

    for indice, registro in enumerate(payload.registros, start=1):
        etiqueta = f"Fila {indice}"
        if registro.id_origen:
            etiqueta = f"{etiqueta} / ID {registro.id_origen}"

        try:
            longitud = float(registro.longitud)
            latitud = float(registro.latitud)
        except (TypeError, ValueError):
            rechazados += 1
            detalles_rechazo.append(
                RegistroRechazadoDetalle(
                    fila_o_id=etiqueta,
                    motivo="Coordenadas inválidas o no numéricas (RB-3).",
                )
            )
            continue

        if not (math.isfinite(longitud) and math.isfinite(latitud)):
            rechazados += 1
            detalles_rechazo.append(
                RegistroRechazadoDetalle(
                    fila_o_id=etiqueta,
                    motivo="Coordenadas no finitas (RB-3).",
                )
            )
            continue

        longitud = round(longitud, 6)
        latitud = round(latitud, 6)
        punto = func.ST_SetSRID(func.ST_MakePoint(longitud, latitud), 4326)

        dentro_concepcion = (
            db.query(func.ST_Within(punto, Comuna.geometry))
            .filter(Comuna.nombre.ilike("%Concepc%"))
            .scalar()
        )
        if not dentro_concepcion:
            rechazados += 1
            detalles_rechazo.append(
                RegistroRechazadoDetalle(
                    fila_o_id=etiqueta,
                    motivo=(
                        "Coordenadas fuera del polígono territorial de "
                        "Concepción (RB-1)."
                    ),
                )
            )
            continue

        clave_punto = (longitud, latitud)
        id_punto = ids_puntos.get(clave_punto)
        if id_punto is None:
            id_punto = db.execute(
                pg_insert(PuntoCritico)
                .values(geometry=punto)
                .on_conflict_do_update(
                    index_elements=[PuntoCritico.geometry],
                    set_={"geometry": punto},
                )
                .returning(PuntoCritico.id_punto)
            ).scalar_one()
            ids_puntos[clave_punto] = id_punto

        insertado = db.execute(
            pg_insert(Registro)
            .values(
                id_punto=id_punto,
                anio=payload.anio,
                cantidad_siniestros=registro.cantidad_siniestros,
                fallecidos=registro.fallecidos,
                graves=registro.graves,
                menos_graves=registro.menos_graves,
                leves=registro.leves,
            )
            .on_conflict_do_nothing(index_elements=["id_punto", "anio"])
            .returning(Registro.id_punto)
        ).scalar_one_or_none()

        if insertado is None:
            duplicados += 1
        else:
            aceptados += 1

    evento = _add_event(
        db,
        "ingesta_conaset",
        (current_user or {}).get("id_usuario"),
        None,
        None,
    )
    db.flush()
    id_carga = evento.id_evento
    fecha_carga = evento.fecha_hora.isoformat()
    db.commit()

    # El lote debe reflejarse de inmediato en ranking y mapa.
    from app.services import spatial_service

    spatial_service.limpiar_cache_entorno()

    estado = (
        "COMPLETADA"
        if rechazados == 0 and duplicados == 0
        else "COMPLETADA_CON_ADVERTENCIAS"
    )
    return CargaDatosResponse(
        id_carga=id_carga,
        fuente=payload.fuente,
        anio=payload.anio,
        total_procesados=total_procesados,
        aceptados=aceptados,
        rechazados=rechazados,
        duplicados=duplicados,
        estado=estado,
        fecha_carga=fecha_carga,
        detalles_rechazo=detalles_rechazo,
    )
