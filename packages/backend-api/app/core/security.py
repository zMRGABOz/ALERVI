"""
Módulo de seguridad, hashing de contraseñas y autenticación JWT Bearer.
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Cumple con RF-9, RNF-S-1, TC-30 y TC-31.
"""

import base64
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Dict, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import settings
from app.core.database import get_db
from app.core.persistence import persistent
from app.models.db_models import Usuario

logger = logging.getLogger("alervi.security")


def invalidate_user_cache(id_usuario: Optional[int] = None) -> None:
    """No-op mantenido por compatibilidad: la validación de sesión consulta la BD en cada request."""
    return None


# Esquema de seguridad Bearer para OpenAPI y FastAPI
bearer_scheme = HTTPBearer(auto_error=False)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifica si la contraseña en texto plano coincide con el hash almacenado (RNF-S-1)."""
    if not plain_password or not hashed_password:
        return False

    # 1. Soporte oficial para Argon2id (RNF-S-1)
    if hashed_password.startswith("$argon2"):
        try:
            from argon2 import PasswordHasher
            from argon2.exceptions import VerificationError

            ph = PasswordHasher()
            try:
                return ph.verify(hashed_password, plain_password)
            except VerificationError:
                return False
        except (ImportError, Exception):
            pass

    # 2. Soporte para hashes bcrypt existentes en semillas
    if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            import bcrypt

            return bcrypt.checkpw(
                plain_password.encode("utf-8"), hashed_password.encode("utf-8")
            )
        except (ImportError, Exception):
            pass

    # 3. Soporte para PBKDF2 / SHA256 si fue generado localmente
    if hashed_password.startswith("pbkdf2:"):
        try:
            _, salt_hex, key_hex = hashed_password.split(":")
            calc = hashlib.pbkdf2_hmac(
                "sha256",
                plain_password.encode("utf-8"),
                bytes.fromhex(salt_hex),
                100000,
            )
            return hmac.compare_digest(calc.hex(), key_hex)
        except Exception:
            return False

    return False


def get_password_hash(password: str) -> str:
    """Genera un hash seguro para la contraseña usando Argon2id como algoritmo oficial (RNF-S-1)."""
    try:
        from argon2 import PasswordHasher

        ph = PasswordHasher()
        return ph.hash(password)
    except (ImportError, Exception):
        try:
            import bcrypt

            salt = bcrypt.gensalt()
            return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")
        except (ImportError, Exception):
            salt = hashlib.sha256(str(time.time()).encode("utf-8")).hexdigest()[:16]
            key = hashlib.pbkdf2_hmac(
                "sha256", password.encode("utf-8"), bytes.fromhex(salt), 100000
            )
            return f"pbkdf2:{salt}:{key.hex()}"


def verify_mfa_code(code: Optional[str], secret: Optional[str] = None) -> bool:
    """Valida un código MFA de 6 dígitos para administradores (RNF-S-1).

    Acepta el código canónico de desarrollo '482910' (o settings.admin_mfa_default_code)
    o un código TOTP según RFC 6238 con ventana de +/- 30 segundos.
    """
    if not code or not isinstance(code, str):
        return False
    c = code.strip()
    if len(c) != 6 or not c.isdigit():
        return False

    # 1. Código canónico oficial de desarrollo y pruebas (solo activo si está configurado y no deshabilitado)
    canonical = (getattr(settings, "admin_mfa_default_code", "") or "").strip()
    if (
        settings.backend_debug
        and canonical
        and canonical.lower() not in ("none", "disabled", "false", "0")
    ):
        if hmac.compare_digest(c, canonical):
            return True

    # 2. Validación estándar RFC 6238 TOTP
    try:
        import struct

        totp_secret = secret or getattr(
            settings, "admin_totp_secret", "JBSWY3DPEHPK3PXP"
        )
        if not totp_secret:
            return False
        key = base64.b32decode(totp_secret, casefold=True)
        now = int(time.time())
        for step_offset in (-1, 0, 1):
            counter = int((now // 30) + step_offset)
            msg = struct.pack(">Q", counter)
            hmac_hash = hmac.new(key, msg, hashlib.sha1).digest()
            offset = hmac_hash[-1] & 0x0F
            truncated = (
                struct.unpack(">I", hmac_hash[offset : offset + 4])[0] & 0x7FFFFFFF
            )
            totp_code = str(truncated % 1000000).zfill(6)
            if hmac.compare_digest(c, totp_code):
                return True
    except Exception:
        pass

    return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("utf-8").rstrip("=")


def _b64url_decode(s: str) -> bytes:
    rem = len(s) % 4
    if rem:
        s += "=" * (4 - rem)
    return base64.urlsafe_b64decode(s.encode("utf-8"))


def create_access_token(
    data: Dict[str, Any], expires_delta_seconds: int = 28800
) -> str:
    """Crea un token JWT Bearer firmado con HS256."""
    header = {"alg": "HS256", "typ": "JWT"}
    payload = data.copy()
    now = int(time.time())
    payload["iat"] = now
    payload["exp"] = now + expires_delta_seconds

    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    )

    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    signature = hmac.new(
        settings.backend_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    sig_b64 = _b64url_encode(signature)

    return f"{header_b64}.{payload_b64}.{sig_b64}"


def create_first_access_ticket(
    data: Dict[str, Any], expires_delta_seconds: int = 900
) -> str:
    """Crea un ticket JWT efímero exclusivo para /api/v1/auth/primer-acceso."""
    payload = data.copy()
    payload["tipo"] = "primer_acceso"
    payload["version_sesion"] = int(data.get("version_sesion", 0))
    return create_access_token(payload, expires_delta_seconds=expires_delta_seconds)


def _decode_jwt_payload(token: str) -> Dict[str, Any]:
    """Valida firma HS256, vencimiento e identidad base de un JWT."""
    if not token:
        raise ValueError("Token vacío")

    parts = token.split(".")
    if len(parts) != 3:
        raise ValueError("Estructura de token JWT inválida")

    header_b64, payload_b64, sig_b64 = parts
    header = json.loads(_b64url_decode(header_b64).decode("utf-8"))
    if (
        not isinstance(header, dict)
        or header.get("alg") != "HS256"
        or header.get("typ") != "JWT"
    ):
        raise ValueError("Cabecera JWT inválida")
    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = hmac.new(
        settings.backend_secret_key.encode("utf-8"),
        signing_input,
        hashlib.sha256,
    ).digest()
    expected_sig_b64 = _b64url_encode(expected_sig)

    if not hmac.compare_digest(sig_b64, expected_sig_b64):
        raise ValueError("Firma criptográfica JWT inválida")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise ValueError(f"Payload no decodificable: {exc}")

    if not isinstance(payload, dict) or type(payload.get("exp")) is not int:
        raise ValueError("Vencimiento JWT ausente o inválido")
    if payload["exp"] <= int(time.time()):
        raise ValueError("Token expirado")

    uid = payload.get("id_usuario")
    if type(uid) is not int or uid <= 0 or payload.get("sub") != str(uid):
        raise ValueError("Identidad JWT inválida")
    if payload.get("rol") not in ("inspector", "administrador"):
        raise ValueError("Rol JWT inválido")

    if "version_sesion" in payload:
        vs = payload.get("version_sesion")
        if type(vs) is not int or vs < 0:
            raise ValueError("Versión de sesión JWT inválida")

    return payload


def decode_access_token(token: str) -> Dict[str, Any]:
    """Valida y decodifica un token JWT Bearer de sesión normal."""
    payload = _decode_jwt_payload(token)
    if payload.get("tipo") == "primer_acceso":
        raise ValueError("Ticket de primer acceso no válido como token de sesión")
    return payload


def decode_first_access_ticket(token: str) -> Dict[str, Any]:
    """Valida y decodifica un ticket efímero de primer acceso."""
    payload = _decode_jwt_payload(token)
    if payload.get("tipo") != "primer_acceso":
        raise ValueError("El token no corresponde a un ticket de primer acceso")
    return payload


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db=Depends(get_db),
) -> Dict[str, Any]:
    """Dependencia de FastAPI para requerir autenticación Bearer JWT (TC-31)."""
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticación requerida: cabecera Authorization con token Bearer ausente",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user_data = decode_access_token(credentials.credentials)
    except Exception as exc:
        logger.warning("Intento de acceso con token inválido: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación inválido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return _active_user(db, user_data)


@persistent
def _active_user(db, claims: Dict[str, Any]) -> Dict[str, Any]:
    uid = claims["id_usuario"]
    user = db.query(Usuario).filter(Usuario.id_usuario == uid).first()
    if not user or not user.activo or user.correo != claims.get("correo"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La cuenta de la sesión ya no está disponible.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token_version = claims.get("version_sesion", 0)
    db_version = int(getattr(user, "version_sesion", 0) or 0)
    if token_version != db_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La sesión fue revocada. Inicie sesión nuevamente.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if bool(getattr(user, "requiere_cambio_clave", False)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Debe completar el cambio obligatorio de clave en primer acceso.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return {**claims, "rol": user.rol, "version_sesion": db_version}


def require_admin(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    """Dependencia de FastAPI para endpoints exclusivos de administradores."""
    if current_user.get("rol") != "administrador":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permisos insuficientes: se requiere rol de administrador municipal",
        )
    return current_user


def require_inspector(
    current_user: Dict[str, Any] = Depends(get_current_user),
) -> Dict[str, Any]:
    if current_user.get("rol") != "inspector":
        raise HTTPException(
            403, "El registro de fichas está reservado al rol Inspector."
        )
    return current_user
