"""Límite de persistencia: un fallo de PostgreSQL nunca se convierte en datos ficticios."""

from functools import wraps

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.core.observability import emit_structured_log


def persistent(operation):
    """Exige una sesión real y revierte la transacción si la operación falla."""

    @wraps(operation)
    def wrapped(db, *args, **kwargs):
        if db is None:
            raise HTTPException(503, "La base de datos no está disponible.")
        try:
            return operation(db, *args, **kwargs)
        except HTTPException:
            db.rollback()
            raise
        except IntegrityError as exc:
            db.rollback()
            emit_structured_log(
                component="alervi-persistence",
                operation=operation.__name__,
                resultado="CLIENT_ERROR",
                status_code=409,
                error_type=type(exc).__name__,
                message=f"Conflicto de persistencia en {operation.__name__}",
            )
            raise HTTPException(
                409, "La operación entra en conflicto con los datos almacenados."
            ) from exc
        except SQLAlchemyError as exc:
            db.rollback()
            # No registrar parámetros SQL: pueden contener credenciales o telemetría GPS.
            emit_structured_log(
                component="alervi-persistence",
                operation=operation.__name__,
                resultado="SERVER_ERROR",
                status_code=503,
                error_type=type(exc).__name__,
                message=f"Error de persistencia en {operation.__name__} ({type(exc).__name__})",
            )
            raise HTTPException(
                503, "No fue posible completar la operación en la base de datos."
            ) from exc

    return wrapped
