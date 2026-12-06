"""
ALERVI Backend API -- Entry Point
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Alerta y Evaluacion de Riesgo Vial en Concepcion.
Implementacion integral de los endpoints del contrato OpenAPI 3.1
(packages/shared-contracts/openapi.yaml) y alineado a la base de datos
PostgreSQL/PostGIS (packages/db/migrations/).

Levantar en desarrollo:
    uvicorn app.main:app --reload --port 8000

Documentacion interactiva:
    http://localhost:8000/docs    (Swagger UI)
    http://localhost:8000/redoc   (ReDoc)
"""

import logging
from typing import List, Optional

from fastapi import (
    Depends,
    FastAPI,
    File,
    HTTPException,
    Path,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

try:
    from sqlalchemy.orm import Session
except ImportError:
    Session = object  # type: ignore

from app.core.config import settings
from app.core.database import get_db
from app.core.observability import (
    CORRELATION_HEADER,
    ObservabilityMiddleware,
    metrics_registry,
)
from app.core.security import (
    create_access_token,
    decode_first_access_ticket,
    get_current_user,
    require_admin,
    require_inspector,
)
from app.models.db_models import Usuario
from app.schemas.api_models import (
    AlertCheckRequest,
    AlertCheckResponse,
    AuditoriaListResponse,
    CargaDatosBatchRequest,
    CargaDatosResponse,
    FactorRiesgoCreateRequest,
    FactorRiesgoDto,
    FactorRiesgoUpdateRequest,
    FichaInspeccionCreateRequest,
    FichaInspeccionListResponse,
    FichaInspeccionResponse,
    FichaInspeccionUpdateRequest,
    FotografiaResponse,
    GeoJsonFeatureCollection,
    LoginRequest,
    LoginResponse,
    ObservabilityMetricsResponse,
    PonderacionesScoringDto,
    PonderacionesUpdateRequest,
    PrimerAccesoRequest,
    PuntoCriticoTecnicoDetail,
    RankingResponse,
    ResumenInspeccionesResponse,
    UsuarioCreateRequest,
    UsuarioListResponse,
    UsuarioProvisionResponse,
    UsuarioResponse,
    UsuarioUpdateRequest,
)
from app.services import crud_service, spatial_service, storage_service

logger = logging.getLogger("alervi.api")

app = FastAPI(
    title="ALERVI System API (Web DSS & Mobile Citizen)",
    summary="Contrato unificado de servicios REST para la plataforma Web Municipal (DSS) y la App Movil Ciudadana.",
    description="Backend REST API para Alerta y Evaluacion de Riesgo Vial en Concepcion (ALERVI).",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
)

# -- CORS ----------------------------------------------------------------------
cors_origins = [origin.strip() for origin in settings.cors_origins]
if "http://localhost:3000" not in cors_origins:
    cors_origins.append("http://localhost:3000")

# Registrar ObservabilityMiddleware antes de CORSMiddleware para que CORS quede
# como capa más externa y añada cabeceras CORS incluso ante errores 500.
app.add_middleware(ObservabilityMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[CORRELATION_HEADER],
)


# ==============================================================================
# OPERACIONES Y SALUD
# ==============================================================================
@app.get("/health", tags=["Operaciones y Salud"])
async def health_check():
    """Health check y warm-up del backend (RNF-D-1)."""
    return {
        "status": "ok",
        "service": "alervi-api",
        "version": "1.0.0",
    }


@app.get(
    "/api/v1/metrics",
    response_model=ObservabilityMetricsResponse,
    status_code=status.HTTP_200_OK,
    tags=["Operaciones y Salud"],
    summary="Consultar métricas operacionales de latencia, tráfico y errores",
)
@app.get(
    "/metrics",
    response_model=ObservabilityMetricsResponse,
    status_code=status.HTTP_200_OK,
    tags=["Operaciones y Salud"],
    summary="Consultar métricas operacionales (alias)",
    include_in_schema=False,
)
async def get_observability_metrics(
    current_user: dict = Depends(require_admin),
):
    """Métricas de cantidad, duración (p50/p95/p99) y errores del backend sin datos sensibles (RNF-M-3, RNF-S-8)."""
    return metrics_registry.snapshot()


@app.get("/", tags=["Operaciones y Salud"])
async def root():
    """Redirige a la documentacion interactiva."""
    return {
        "message": "ALERVI API esta corriendo",
        "docs": "/docs",
    }


@app.get("/storage/fichas/{filename}", include_in_schema=False)
def get_local_photo(filename: str):
    """Las evidencias locales usan URLs UUID, igual que el bucket público configurado."""
    if settings.photo_storage_backend != "local":
        raise HTTPException(404, "Fotografía no encontrada.")
    try:
        path = storage_service.local_photo_path(filename)
    except ValueError:
        raise HTTPException(404, "Fotografía no encontrada.")
    if not path.is_file():
        raise HTTPException(404, "Fotografía no encontrada.")
    return FileResponse(
        path,
        media_type="image/png" if path.suffix == ".png" else "image/jpeg",
        headers={"X-Content-Type-Options": "nosniff"},
    )


# ==============================================================================
# 1. AUTENTICACIÓN Y SESIÓN (RF-9, RNF-S-1, RNF-S-6, tabla `usuario`)
# ==============================================================================
@app.post(
    "/api/v1/auth/login",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    tags=["Autenticación y Sesión"],
    summary="Inicio de sesión de funcionarios municipales",
)
async def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """Inicia sesión y genera token de autenticación (RF-9)."""
    return crud_service.authenticate_user(db, payload)


@app.post(
    "/api/v1/auth/primer-acceso",
    response_model=LoginResponse,
    status_code=status.HTTP_200_OK,
    tags=["Autenticación y Sesión"],
    summary="Cambio obligatorio de clave temporal en primer acceso",
)
async def primer_acceso(
    payload: PrimerAccesoRequest,
    response: Response,
    db: Session = Depends(get_db),
):
    """Completa el cambio de clave inicial usando el ticket emitido por /auth/login."""
    try:
        claims = decode_first_access_ticket(payload.ticket_primer_acceso)
    except Exception as exc:
        logger.warning("Ticket de primer acceso inválido: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ticket de primer acceso inválido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )

    uid = claims["id_usuario"]
    user = db.query(Usuario).filter(Usuario.id_usuario == uid).first()
    if not user or user.correo != claims.get("correo"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ticket de primer acceso inválido o revocado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not user.activo:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="La cuenta está desactivada y no puede completar primer acceso",
        )
    if claims.get("version_sesion", 0) != int(getattr(user, "version_sesion", 0) or 0):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Ticket de primer acceso revocado",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not bool(getattr(user, "requiere_cambio_clave", False)):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="La cuenta ya completó el cambio de clave inicial",
        )

    updated = crud_service.cambiar_clave_usuario(
        db, uid, payload.clave_nueva, current_user=claims
    )
    refreshed = db.query(Usuario).filter(Usuario.id_usuario == uid).first()
    new_version = int(
        getattr(
            refreshed or updated, "version_sesion", claims.get("version_sesion", 0) + 1
        )
        or 0
    )
    usuario_dto = (
        updated
        if isinstance(updated, UsuarioResponse)
        else crud_service.obtener_usuario_por_id(db, uid)
    )
    if not usuario_dto:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La cuenta de la sesión ya no está disponible.",
        )

    token = create_access_token(
        {
            "sub": str(usuario_dto.id_usuario),
            "id_usuario": usuario_dto.id_usuario,
            "correo": usuario_dto.correo,
            "rol": usuario_dto.rol,
            "version_sesion": new_version,
        }
    )
    response.headers["Cache-Control"] = "no-store"
    return LoginResponse(
        access_token=token,
        token_type="bearer",
        expires_in=28800,
        mfa_requerido=False,
        requiere_cambio_clave=False,
        ticket_primer_acceso=None,
        usuario=usuario_dto,
    )


@app.get(
    "/api/v1/auth/me",
    response_model=UsuarioResponse,
    status_code=status.HTTP_200_OK,
    tags=["Autenticación y Sesión"],
    summary="Consultar datos del usuario autenticado",
)
async def get_me(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna el perfil del usuario autenticado con total_fichas y requiere_cambio_clave."""
    u = crud_service.obtener_usuario_por_id(db, current_user["id_usuario"])
    if not u:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="La cuenta de la sesión ya no está disponible.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return u


# ==============================================================================
# 2. GESTIÓN DE USUARIOS (RF-9, RB-15, tabla `usuario`)
# ==============================================================================
@app.get(
    "/api/v1/usuarios",
    response_model=UsuarioListResponse,
    status_code=status.HTTP_200_OK,
    tags=["Gestión de Usuarios"],
    summary="Listar cuentas de usuarios municipales",
)
async def list_usuarios(
    rol: Optional[str] = Query(
        None, description="Filtrar por rol (inspector | administrador)"
    ),
    activo: Optional[bool] = Query(
        None, description="Filtrar por estado activo/inactivo"
    ),
    limit: Optional[int] = Query(20, description="Límite de registros"),
    offset: Optional[int] = Query(0, description="Desplazamiento"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Administra cuentas de usuario y asignación de roles. Exclusivo Administrador (RF-9)."""
    return crud_service.listar_usuarios(
        db, rol=rol, activo=activo, limit=limit or 20, offset=offset or 0
    )


@app.post(
    "/api/v1/usuarios",
    response_model=UsuarioProvisionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Gestión de Usuarios"],
    summary="Crear una nueva cuenta de usuario municipal",
)
async def create_usuario(
    payload: UsuarioCreateRequest,
    response: Response,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Registra una nueva cuenta de Inspector y devuelve la temporal una sola vez (RF-9)."""
    if payload.rol != "inspector":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Solo se permite crear cuentas con rol inspector vía API.",
        )
    created = crud_service.crear_usuario(db, payload, current_user=current_user)
    if getattr(created, "clave_temporal", None):
        response.headers["Cache-Control"] = "no-store"
    return created


@app.get(
    "/api/v1/usuarios/{id_usuario}",
    response_model=UsuarioResponse,
    status_code=status.HTTP_200_OK,
    tags=["Gestión de Usuarios"],
    summary="Consultar detalle de un usuario municipal",
)
async def get_usuario_by_id(
    id_usuario: int = Path(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Consulta técnica de una cuenta de usuario municipal por ID."""
    u = crud_service.obtener_usuario_por_id(db, id_usuario)
    if not u:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado"
        )
    return u


@app.patch(
    "/api/v1/usuarios/{id_usuario}",
    response_model=UsuarioResponse,
    status_code=status.HTTP_200_OK,
    tags=["Gestión de Usuarios"],
    summary="Modificar estado de cuenta de inspector (baja lógica)",
)
async def update_usuario(
    id_usuario: int = Path(...),
    payload: UsuarioUpdateRequest = ...,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Permite baja lógica de inspectores bloqueando cambios de rol, clave o baja de administradores."""
    if payload.rol is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No está permitido cambiar el rol de una cuenta vía PATCH /usuarios.",
        )
    if payload.clave_nueva is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="El cambio de contraseña solo está permitido vía /api/v1/auth/primer-acceso.",
        )

    target = crud_service.obtener_usuario_por_id(db, id_usuario)
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado"
        )
    if target.rol == "administrador" and payload.activo is False:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="No está permitido dar de baja una cuenta con rol administrador.",
        )
    if not target.activo and payload.activo is True:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No está permitido reactivar una cuenta desactivada.",
        )

    u = crud_service.actualizar_usuario(
        db, id_usuario, payload, current_user=current_user
    )
    if not u:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado"
        )
    return u


# ==============================================================================
# 3. INGESTA Y CARGAS VIALES (RF-1, RB-1 a RB-4)
# ==============================================================================
@app.post(
    "/api/v1/cargas",
    response_model=CargaDatosResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Ingesta y Cargas"],
    summary="Ingesta batch de siniestros viales (CONASET)",
)
async def cargar_datos_viales(
    payload: CargaDatosBatchRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Carga antecedentes viales, registra fuentes y valida registros territoriales (RF-1)."""
    return crud_service.procesar_carga_vial(db, payload, current_user=current_user)


# ==============================================================================
# 4. MAPA PÚBLICO (RF-2, RB-6, RNF-U-1, tablas `punto_critico`, `comuna`, `registro`)
# ==============================================================================
@app.get(
    "/api/v1/publico/riesgo",
    response_model=GeoJsonFeatureCollection,
    status_code=status.HTTP_200_OK,
    tags=["Mapa Público"],
    summary="Capa pública de puntos críticos (GeoJSON)",
)
async def get_puntos_criticos_publicos(
    comuna: Optional[str] = Query(
        None, description="Filtrar puntos por nombre de comuna (ej. 'Concepción')"
    ),
    bbox: Optional[str] = Query(
        None, description="Bounding box en formato 'minLon,minLat,maxLon,maxLat'"
    ),
    db: Session = Depends(get_db),
):
    """Capa pública de puntos críticos (ubicación, nivel y antecedentes públicos en GeoJSON) (RF-2)."""
    return spatial_service.obtener_capa_riesgo_publico(db, comuna=comuna, bbox=bbox)


# ==============================================================================
# 5. RANKING Y ANALÍTICA DSS (RF-3, RB-5, RB-7, tablas `punto_critico`, `registro`)
# ==============================================================================
@app.get(
    "/api/v1/ranking",
    response_model=RankingResponse,
    status_code=status.HTTP_200_OK,
    tags=["Ranking y Analítica"],
    summary="Consultar ranking jerarquizado de puntos críticos",
)
@app.get(
    "/ranking",
    response_model=RankingResponse,
    status_code=status.HTTP_200_OK,
    tags=["Ranking y Analítica"],
    summary="Consultar ranking jerarquizado de puntos críticos (alias)",
    include_in_schema=False,
)
def get_ranking(
    comuna: Optional[str] = Query("Concepción", description="Comuna de análisis"),
    anio: Optional[int] = Query(
        None,
        ge=2020,
        le=2025,
        description="Filtrar cálculo para un año específico (2020-2025)",
    ),
    periodo_inicio: Optional[int] = Query(
        None,
        ge=2020,
        le=2025,
        description="Año de inicio del rango temporal analizado",
    ),
    periodo_fin: Optional[int] = Query(
        None,
        ge=2020,
        le=2025,
        description="Año de término del rango temporal analizado",
    ),
    limit: int = Query(10, ge=1, le=500, description="Cantidad de puntos a retornar"),
    offset: int = Query(0, ge=0, description="Desplazamiento para paginación"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Ranking ordenado de puntos con su índice; filtros por comuna y período (RF-3)."""
    if anio is not None:
        if (periodo_inicio is not None and periodo_inicio != anio) or (
            periodo_fin is not None and periodo_fin != anio
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Parámetros temporales contradictorios: no se puede especificar 'anio' junto con un intervalo diferente.",
            )
        p_ini = anio
        p_fin = anio
    else:
        p_ini = periodo_inicio if periodo_inicio is not None else 2020
        p_fin = periodo_fin if periodo_fin is not None else 2025
        if p_ini > p_fin:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El año de inicio (periodo_inicio) no puede ser mayor que el año de fin (periodo_fin).",
            )

    return spatial_service.obtener_ranking(
        db,
        comuna=comuna,
        anio=anio,
        periodo_inicio=p_ini,
        periodo_fin=p_fin,
        limit=limit or 10,
        offset=offset or 0,
    )


# ==============================================================================
# 6. PUNTOS CRÍTICOS - DETALLE DSS (RF-3, RB-5, tablas `punto_critico`, `registro`)
# ==============================================================================
@app.get(
    "/api/v1/puntos/{id_punto}",
    response_model=PuntoCriticoTecnicoDetail,
    status_code=status.HTTP_200_OK,
    tags=["Puntos Críticos"],
    summary="Detalle técnico y explicación del índice de un punto crítico",
)
async def get_detalle_punto_tecnico(
    id_punto: int = Path(
        ..., description="Identificador único del punto crítico", examples=[101]
    ),
    anio: Optional[int] = Query(
        None,
        ge=2020,
        le=2025,
        description="Filtrar cálculo para un año específico (2020-2025)",
    ),
    periodo_inicio: Optional[int] = Query(
        None,
        ge=2020,
        le=2025,
        description="Año de inicio del rango temporal analizado",
    ),
    periodo_fin: Optional[int] = Query(
        None,
        ge=2020,
        le=2025,
        description="Año de término del rango temporal analizado",
    ),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Detalle del punto, desglose de factores y explicación del índice (RF-3)."""
    if anio is not None:
        if (periodo_inicio is not None and periodo_inicio != anio) or (
            periodo_fin is not None and periodo_fin != anio
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Parámetros temporales contradictorios: no se puede especificar 'anio' junto con un intervalo diferente.",
            )
        p_ini: Optional[int] = anio
        p_fin: Optional[int] = anio
    else:
        p_ini = periodo_inicio
        p_fin = periodo_fin
        if p_ini is not None and p_fin is not None and p_ini > p_fin:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="El año de inicio (periodo_inicio) no puede ser mayor que el año de fin (periodo_fin).",
            )

    detalle = spatial_service.obtener_detalle_punto(
        db,
        id_punto,
        anio=anio,
        periodo_inicio=p_ini,
        periodo_fin=p_fin,
    )
    if not detalle:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Punto crítico no encontrado",
        )
    return detalle


# ==============================================================================
# 7. FACTORES Y PONDERACIONES (RF-4, RB-5, RB-8, tabla `factor_riesgo`)
# ==============================================================================
@app.get(
    "/api/v1/factores",
    response_model=List[FactorRiesgoDto],
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Consultar catálogo de factores de riesgo vial",
)
async def list_factores_riesgo(
    solo_activos: bool = Query(True, description="Retornar solo factores activos"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Configura factores de riesgo y ponderaciones del índice de priorización (RF-4)."""
    return crud_service.listar_factores_riesgo(db, solo_activos=solo_activos)


@app.post(
    "/api/v1/factores",
    response_model=FactorRiesgoDto,
    status_code=status.HTTP_201_CREATED,
    tags=["Factores y Ponderaciones"],
    summary="Registrar nuevo factor de riesgo",
)
@app.post(
    "/api/v1/factores-riesgo",
    response_model=FactorRiesgoDto,
    status_code=status.HTTP_201_CREATED,
    tags=["Factores y Ponderaciones"],
    summary="Registrar nuevo factor de riesgo",
    include_in_schema=False,
)
async def create_factor_riesgo(
    payload: FactorRiesgoCreateRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Registra un nuevo factor de riesgo en el catálogo municipal (RF-4)."""
    return crud_service.crear_factor_riesgo(db, payload, current_user=current_user)


@app.patch(
    "/api/v1/factores/{id_factor}",
    response_model=FactorRiesgoDto,
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Modificar o activar/desactivar factor de riesgo",
)
@app.patch(
    "/api/v1/factores-riesgo/{id_factor}",
    response_model=FactorRiesgoDto,
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Modificar o activar/desactivar factor de riesgo",
    include_in_schema=False,
)
async def update_factor_riesgo(
    id_factor: int = Path(...),
    payload: FactorRiesgoUpdateRequest = ...,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Actualiza descripción o estado activo de un factor (RF-4)."""
    f = crud_service.actualizar_factor_riesgo(
        db, id_factor, payload, current_user=current_user
    )
    if not f:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Factor de riesgo no encontrado",
        )
    return f


@app.get(
    "/api/v1/factores/ponderaciones",
    response_model=PonderacionesScoringDto,
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Consultar ponderaciones vigentes del índice",
)
@app.get(
    "/api/v1/ponderaciones",
    response_model=PonderacionesScoringDto,
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Consultar ponderaciones vigentes del índice",
    include_in_schema=False,
)
async def get_ponderaciones_vigentes(
    db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)
):
    """Retorna la configuración activa de pesos del índice multicriterio (RF-4, RB-8)."""
    return crud_service.obtener_ponderaciones()


@app.put(
    "/api/v1/factores/ponderaciones",
    response_model=PonderacionesScoringDto,
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Calibrar y versionar ponderaciones del índice",
)
@app.put(
    "/api/v1/ponderaciones",
    response_model=PonderacionesScoringDto,
    status_code=status.HTTP_200_OK,
    tags=["Factores y Ponderaciones"],
    summary="Calibrar y versionar ponderaciones del índice",
    include_in_schema=False,
)
async def update_ponderaciones(
    payload: PonderacionesUpdateRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Calibra y versiona las ponderaciones del índice de priorización (RF-4, RB-8)."""
    return crud_service.calibrar_ponderaciones(
        payload, db=db, current_user=current_user
    )


# ==============================================================================
# 8. FICHAS DE INSPECCIÓN TÉCNICA (RF-5, RF-6, RF-7, RB-9 a RB-12)
# ==============================================================================
@app.get(
    "/api/v1/inspections/resumen",
    response_model=ResumenInspeccionesResponse,
    status_code=status.HTTP_200_OK,
    tags=["Fichas de Inspección"],
    summary="Consultar el total de inspecciones registradas",
)
def get_resumen_inspecciones(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Total global para el resumen municipal, disponible para Inspector y Administrador."""
    return crud_service.obtener_resumen_inspecciones(db)


@app.get(
    "/api/v1/inspections",
    response_model=FichaInspeccionListResponse,
    status_code=status.HTTP_200_OK,
    tags=["Fichas de Inspección"],
    summary="Listar fichas de inspección técnica",
)
async def list_fichas_inspeccion(
    id_punto: Optional[int] = Query(None, description="Filtrar por punto crítico"),
    id_inspector: Optional[int] = Query(
        None, description="Filtrar por inspector autor"
    ),
    fecha_desde: Optional[str] = Query(
        None, description="Fecha mínima de visita (YYYY-MM-DD)"
    ),
    fecha_hasta: Optional[str] = Query(
        None, description="Fecha máxima de visita (YYYY-MM-DD)"
    ),
    limit: int = Query(20, ge=1, le=200, description="Límite de registros"),
    offset: int = Query(0, ge=0, description="Desplazamiento"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna fichas de inspección con filtros opcionales (RF-6, RB-11)."""
    return crud_service.listar_fichas_inspeccion(
        db,
        id_punto=id_punto,
        id_inspector=id_inspector,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        limit=limit,
        offset=offset,
    )


@app.post(
    "/api/v1/inspections",
    response_model=FichaInspeccionResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Fichas de Inspección"],
    summary="Crear ficha de inspección de terreno",
)
async def create_ficha_inspeccion(
    payload: FichaInspeccionCreateRequest,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_inspector),
):
    return crud_service.crear_ficha_inspeccion(db, payload, current_user=current_user)


@app.get(
    "/api/v1/inspections/{id_ficha}",
    response_model=FichaInspeccionResponse,
    status_code=status.HTTP_200_OK,
    tags=["Fichas de Inspección"],
    summary="Consultar detalle de una ficha de inspección",
)
async def get_ficha_inspeccion_by_id(
    id_ficha: int = Path(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Retorna la información completa de una ficha de inspección técnica."""
    f = crud_service.obtener_ficha_por_id(db, id_ficha)
    if not f:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ficha de inspección no encontrada",
        )
    return f


@app.patch(
    "/api/v1/inspections/{id_ficha}",
    response_model=FichaInspeccionResponse,
    status_code=status.HTTP_200_OK,
    tags=["Fichas de Inspección"],
    summary="Editar ficha de inspección propia",
)
async def update_ficha_inspeccion(
    id_ficha: int = Path(...),
    payload: FichaInspeccionUpdateRequest = ...,
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_inspector),
):
    """Actualiza observaciones de una ficha existente de autoría propia (RF-7, RB-11)."""
    f = crud_service.actualizar_ficha_inspeccion(
        db, id_ficha, payload, current_user=current_user
    )
    if not f:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ficha de inspección no encontrada",
        )
    return f


@app.delete(
    "/api/v1/inspections/{id_ficha}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Fichas de Inspección"],
    summary="Eliminar ficha de inspección",
)
async def delete_ficha_inspeccion(
    id_ficha: int = Path(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Elimina una ficha en BD (transaccional) y luego borra sus archivos en storage (best-effort)."""
    rutas_fotos = crud_service.eliminar_ficha_inspeccion(
        db, id_ficha, current_user=current_user
    )
    if rutas_fotos is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Ficha de inspección no encontrada",
        )
    for ruta in rutas_fotos:
        try:
            storage_service.delete_photo(ruta)
        except Exception as exc:
            logger.warning(
                "Error eliminando archivo de fotografía '%s' tras eliminar ficha %s: %s",
                ruta,
                id_ficha,
                exc,
            )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post(
    "/api/v1/inspections/{id_ficha}/fotos",
    response_model=FotografiaResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Fichas de Inspección"],
    summary="Adjuntar fotografía de evidencia a una ficha",
)
@app.post(
    "/inspections/{id_ficha}/fotos",
    response_model=FotografiaResponse,
    status_code=status.HTTP_201_CREATED,
    tags=["Fichas de Inspección"],
    summary="Adjuntar fotografía de evidencia a una ficha",
    include_in_schema=False,
)
async def upload_foto_inspeccion(
    id_ficha: int = Path(
        ..., description="Identificador único de la ficha de inspección"
    ),
    foto: UploadFile = File(
        ..., description="Archivo binario de imagen (JPEG o PNG, máx 5 MB)."
    ),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_inspector),
):
    """
    Adjunta evidencia fotográfica a una ficha de inspección (RF-5, RB-10, RNF-S-7).
    Sanitiza metadatos EXIF (coordenadas GPS) y guarda en bucket 'fichas' bajo UUID único.
    """
    file_bytes = await foto.read(storage_service.MAX_FILE_SIZE_BYTES + 1)
    filename = foto.filename or ""
    content_type = foto.content_type or ""

    return crud_service.agregar_fotografia_ficha(
        db,
        id_ficha,
        file_bytes=file_bytes,
        filename=filename,
        content_type=content_type,
        current_user=current_user,
    )


@app.get(
    "/api/v1/puntos/{id_punto}/fichas",
    response_model=List[FichaInspeccionResponse],
    status_code=status.HTTP_200_OK,
    tags=["Fichas de Inspección"],
    summary="Consultar historial cronológico de fichas de un punto crítico",
)
@app.get(
    "/api/v1/puntos/{id_punto}/inspections",
    response_model=List[FichaInspeccionResponse],
    status_code=status.HTTP_200_OK,
    tags=["Fichas de Inspección"],
    summary="Consultar historial cronológico de inspecciones de un punto crítico",
    include_in_schema=False,
)
async def get_historial_fichas_punto(
    id_punto: int = Path(...),
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    """Consulta el historial de fichas de inspección asociadas a un punto (RF-6, RB-12)."""
    return crud_service.listar_fichas_de_punto(db, id_punto)


# ==============================================================================
# 9. ALERTAS DE PROXIMIDAD - CLIENTE MÓVIL (RF-8, RB-13, RB-14, RNF-S-8)
# ==============================================================================
@app.post(
    "/api/v1/alerts",
    response_model=AlertCheckResponse,
    status_code=status.HTTP_200_OK,
    tags=["Alertas Proximidad"],
    summary="Evaluar telemetría de vehículo para alerta de proximidad",
)
@app.post(
    "/alerts",
    response_model=AlertCheckResponse,
    status_code=status.HTTP_200_OK,
    tags=["Alertas Proximidad"],
    summary="Evaluar telemetría de vehículo para alerta de proximidad (alias)",
    include_in_schema=False,
)
def evaluate_proximity_alert(
    payload: AlertCheckRequest,
    db: Session = Depends(get_db),
):
    """Evalúa coordenadas para activar alerta de proximidad a puntos críticos (RF-8, RNF-S-8)."""
    return spatial_service.evaluar_alerta_proximidad(db, payload)


# ==============================================================================
# 10. AUDITORÍA Y TRAZABILIDAD (RNF-S-4, tabla `evento_auditoria`)
# ==============================================================================
@app.get(
    "/api/v1/auditoria",
    response_model=AuditoriaListResponse,
    status_code=status.HTTP_200_OK,
    tags=["Auditoría y Trazabilidad"],
    summary="Consultar bitácora inmutable de auditoría",
)
async def get_eventos_auditoria(
    accion: Optional[str] = Query(None, description="Filtrar por código de acción"),
    id_usuario: Optional[int] = Query(None, description="Filtrar por usuario"),
    limit: Optional[int] = Query(50, description="Límite de registros"),
    offset: Optional[int] = Query(0, description="Desplazamiento"),
    db: Session = Depends(get_db),
    current_user: dict = Depends(require_admin),
):
    """Consulta el registro y trazabilidad de eventos del sistema. Exclusivo Administrador (RNF-S-4)."""
    return crud_service.listar_eventos_auditoria(
        db, accion=accion, id_usuario=id_usuario, limit=limit or 50, offset=offset or 0
    )
