"""
Servicio de operaciones geoespaciales y analíticas PostGIS para ALERVI.
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Provee funciones para:
- Capa pública de puntos críticos en formato GeoJSON FeatureCollection.
- Ranking jerarquizado según fórmula multicriterio (RF-3).
- Detalle técnico y contexto de entorno urbano (150m buffer).
- Evaluación en tiempo real de telemetría para alertas de proximidad (RF-8).
"""

import logging
import math
import random
import threading
from datetime import datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from fastapi import HTTPException

from app.core.persistence import persistent
from app.models.db_models import (
    Comuna,
    ElementoUrbano,
    FichaInspeccion,
    PuntoCritico,
    Registro,
)
from app.schemas.api_models import (
    AlertCheckRequest,
    AlertCheckResponse,
    AlertDetail,
    DesgloseFactoresScoring,
    ElementoUrbanoCercano,
    EntornoUrbanoContexto,
    GeoJsonFeature,
    GeoJsonFeatureCollection,
    GeoJsonPoint,
    HistoricoSiniestrosAnual,
    PonderacionesScoringDto,
    PuntoCriticoProperties,
    PuntoCriticoTecnicoDetail,
    PuntoRankingItem,
    PuntoSinIndiceItem,
    RankingResponse,
)
from app.services import crud_service

try:
    from geoalchemy2 import Geography
    from geoalchemy2.functions import (
        ST_X,
        ST_Y,
        ST_Contains,
        ST_Distance,
        ST_DWithin,
        ST_Intersects,
        ST_MakeEnvelope,
        ST_MakePoint,
        ST_SetSRID,
    )
    from sqlalchemy import cast, desc, func
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session
except ImportError:
    Geography = None  # type: ignore
    Session = object  # type: ignore

    class OperationalError(Exception):  # type: ignore
        pass


logger = logging.getLogger("alervi.spatial_service")


def _normalizar_comuna_filtro(comuna: Optional[str]) -> str:
    """Remueve tildes para búsqueda flexible contra la base de datos."""
    if not comuna:
        return "Concepc"
    c = comuna.strip().lower()
    c = (
        c.replace("á", "a")
        .replace("é", "e")
        .replace("í", "i")
        .replace("ó", "o")
        .replace("ú", "u")
    )
    if "concepc" in c:
        return "Concepc"
    return comuna.strip()


_ANIOS_HISTORICOS: Tuple[int, ...] = (2020, 2021, 2022, 2023, 2024, 2025)
_SerieAnualInput = Union[Mapping[int, int], Sequence[Tuple[int, int]]]


def _extraer_entero_opcional(valor: object) -> Optional[int]:
    """Convierte valores numéricos reales de SQLAlchemy a int, ignorando mocks o nulos."""
    if valor is None or isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float, Decimal)):
        return int(valor)
    return None


def _extraer_serie_fila(row: object) -> Tuple[Tuple[int, int], ...]:
    """Extrae la serie interanual (anio, siniestros) efectiva desde una fila agregada."""
    serie: List[Tuple[int, int]] = []
    for anio_hist in _ANIOS_HISTORICOS:
        val = _extraer_entero_opcional(getattr(row, f"sin_{anio_hist}", None))
        if val is not None and val > 0:
            serie.append((anio_hist, val))
    return tuple(serie)


def _calcular_tendencia_interanual(
    serie_anual: Optional[_SerieAnualInput] = None,
    total_siniestros: int = 0,
) -> float:
    """
    Calcula el factor normalizado de Tendencia Interanual T in [0, 100] (CI-1, RB-2, RB-5).

    Reglas:
    - Según RB-2, un año sin registros en el período 2020-2025 NO se interpreta como
      cero siniestros; la regresión opera únicamente sobre los años efectivamente
      registrados con conteos válidos (> 0).
    - Con 0 siniestros totales y sin serie válida retorna 0.0.
    - Con 1 solo año registrado (o sin desglose interanual pero con siniestros > 0),
      la variación interanual observable es nula -> valor neutro 50.0 (ESTABLE).
    - Con k >= 2 años registrados (t_1 < ... < t_k), estima la pendiente lineal por
      Mínimos Cuadrados Ordinarios (m, en siniestros/año) y calcula la variación
      relativa acumulada sobre el horizonte observado respecto al promedio anual:
          delta_rel = (m * (t_k - t_1)) / y_media
          T = clip(50.0 + 25.0 * delta_rel, 0.0, 100.0)
    """
    por_anio: Dict[int, int] = {}
    if serie_anual is not None:
        pares = serie_anual.items() if isinstance(serie_anual, Mapping) else serie_anual
        for anio_raw, conteo_raw in pares:
            anio_val = _extraer_entero_opcional(anio_raw)
            conteo_val = _extraer_entero_opcional(conteo_raw)
            if anio_val is not None and conteo_val is not None and conteo_val > 0:
                por_anio[anio_val] = por_anio.get(anio_val, 0) + conteo_val

    puntos_temporales = sorted(por_anio.items())
    k = len(puntos_temporales)
    if k == 0:
        return 50.0 if total_siniestros > 0 else 0.0
    if k == 1:
        return 50.0

    anios = [float(par[0]) for par in puntos_temporales]
    conteos = [float(par[1]) for par in puntos_temporales]
    t_media = sum(anios) / k
    y_media = sum(conteos) / k
    if y_media <= 0.0:
        return 0.0

    s_tt = sum((t - t_media) ** 2 for t in anios)
    if s_tt <= 0.0:
        return 50.0

    pendiente_m = (
        sum((t - t_media) * (y - y_media) for t, y in zip(anios, conteos)) / s_tt
    )
    horizonte = anios[-1] - anios[0]
    delta_rel = (pendiente_m * horizonte) / y_media
    t_norm = round(min(100.0, max(0.0, 50.0 + 25.0 * delta_rel)), 1)
    return 0.0 if t_norm == 0.0 else t_norm


def _clasificar_tendencia(tendencia_t: float, total_siniestros: int = 1) -> str:
    """Clasifica el factor T normalizado en etiqueta pública (ALZA | ESTABLE | BAJA)."""
    if total_siniestros <= 0:
        return "ESTABLE"
    if tendencia_t >= 55.0:
        return "ALZA"
    if tendencia_t <= 45.0:
        return "BAJA"
    return "ESTABLE"


def _calcular_scoring(
    total_siniestros: int,
    fallecidos: int,
    graves: int,
    menos_graves: int = 0,
    leves: int = 0,
    colegios_count: int = 0,
    paraderos_count: int = 0,
    ponderaciones: Optional[PonderacionesScoringDto] = None,
    serie_anual: Optional[_SerieAnualInput] = None,
) -> Tuple[float, str, float, float, float, float]:
    """
    Calcula severidad (S), frecuencia (F), tendencia (T), contexto (C)
    y el Índice de Prioridad (IP) según fórmula multicriterio y pesos vigentes:
    IP = w_s*S + w_f*F + w_t*T + w_c*C
    """
    pesos = (
        ponderaciones
        if ponderaciones is not None
        else crud_service.obtener_ponderaciones()
    )

    raw_s = (
        max(0, fallecidos) * 25.0
        + max(0, graves) * 8.0
        + max(0, menos_graves) * 3.0
        + max(0, leves) * 1.0
    )
    severidad_s = round(min(100.0, max(0.0, raw_s)), 1)

    frecuencia_f = round(min(100.0, max(0.0, total_siniestros * 1.5)), 1)
    tendencia_t = _calcular_tendencia_interanual(
        serie_anual=serie_anual,
        total_siniestros=total_siniestros,
    )
    contexto_c = round(
        min(
            100.0,
            max(
                0.0,
                max(0, colegios_count) * 20.0 + max(0, paraderos_count) * 10.0 + 30.0,
            ),
        ),
        1,
    )

    ip_raw = (
        pesos.w_severidad * severidad_s
        + pesos.w_frecuencia * frecuencia_f
        + pesos.w_tendencia * tendencia_t
        + pesos.w_contexto * contexto_c
    )
    ip = round(min(100.0, max(0.0, ip_raw)), 1)

    if ip >= 70.0:
        nivel = "CRITICO"
    elif ip >= 45.0:
        nivel = "ALTO"
    elif ip >= 20.0:
        nivel = "MEDIO"
    else:
        nivel = "BAJO"

    return ip, nivel, severidad_s, frecuencia_f, tendencia_t, contexto_c


def _correlacion_spearman(
    orden_base: Sequence[int], orden_actual: Sequence[int]
) -> float:
    """Coeficiente de correlación de rangos de Spearman exacto entre dos permutaciones."""
    n = len(orden_base)
    if n <= 1:
        return 1.0
    pos_base = {pid: idx + 1 for idx, pid in enumerate(orden_base)}
    pos_act = {pid: idx + 1 for idx, pid in enumerate(orden_actual)}
    suma_d2 = sum((pos_base[pid] - pos_act[pid]) ** 2 for pid in orden_base)
    return 1.0 - (6.0 * suma_d2) / (n * (n * n - 1))


def evaluar_sensibilidad_montecarlo(
    puntos_evaluados: Sequence[Union[Mapping[str, Any], Any]],
    ponderaciones_base: Optional[PonderacionesScoringDto] = None,
    n_iteraciones: int = 1000,
    variacion_relativa: float = 0.20,
    top_k: int = 10,
    semilla: int = 42,
) -> Dict[str, Any]:
    """
    Simulación Monte Carlo de sensibilidad del orden de prioridad ante variaciones
    estocásticas de las ponderaciones en el símplex suma(w_i) = 1, w_i >= 0 (CI-1, Tabla 2.7 SRS).
    """
    if n_iteraciones < 1:
        raise ValueError("n_iteraciones debe ser >= 1")
    if not (0.0 <= variacion_relativa <= 1.0):
        raise ValueError("variacion_relativa debe estar en el rango [0.0, 1.0]")

    pesos_ref = (
        ponderaciones_base
        if ponderaciones_base is not None
        else crud_service.obtener_ponderaciones()
    )

    def _leer_campo(obj: Any, clave: str, defecto: Any = None) -> Any:
        if isinstance(obj, Mapping):
            return obj.get(clave, defecto)
        return getattr(obj, clave, defecto)

    perfiles: List[Tuple[int, float, float, float, float, int, int, int]] = []
    for idx, item in enumerate(puntos_evaluados):
        id_p = int(_leer_campo(item, "id_punto", idx + 1))
        tot_sin = int(_leer_campo(item, "total_siniestros", 0) or 0)
        fall = int(
            _leer_campo(item, "total_fallecidos", _leer_campo(item, "fallecidos", 0))
            or 0
        )
        grav = int(
            _leer_campo(item, "total_graves", _leer_campo(item, "graves", 0)) or 0
        )

        s_pre = _leer_campo(item, "severidad_s")
        f_pre = _leer_campo(item, "frecuencia_f")
        t_pre = _leer_campo(item, "tendencia_t")
        c_pre = _leer_campo(item, "contexto_c")

        if (
            s_pre is not None
            and f_pre is not None
            and t_pre is not None
            and c_pre is not None
        ):
            s_val = float(s_pre)
            f_val = float(f_pre)
            t_val = float(t_pre)
            c_val = float(c_pre)
        else:
            _, _, s_val, f_val, t_val, c_val = _calcular_scoring(
                total_siniestros=tot_sin,
                fallecidos=fall,
                graves=grav,
                menos_graves=int(_leer_campo(item, "menos_graves", 0) or 0),
                leves=int(_leer_campo(item, "leves", 0) or 0),
                colegios_count=int(_leer_campo(item, "colegios_count", 0) or 0),
                paraderos_count=int(_leer_campo(item, "paraderos_count", 0) or 0),
                ponderaciones=pesos_ref,
                serie_anual=_leer_campo(item, "serie_anual"),
            )

        perfiles.append((id_p, s_val, f_val, t_val, c_val, fall, grav, tot_sin))

    if not perfiles:
        return {
            "n_iteraciones": n_iteraciones,
            "variacion_relativa": variacion_relativa,
            "top_k_evaluado": 0,
            "ranking_base": [],
            "spearman_media": 1.0,
            "spearman_min": 1.0,
            "spearman_p05": 1.0,
            "retencion_top_k_media": 1.0,
            "retencion_top_k_min": 1.0,
            "estabilidad_top_1": 1.0,
            "ip_global_min": 0.0,
            "ip_global_max": 0.0,
            "estabilidad_por_punto": {},
        }

    def _evaluar_con_pesos(
        ws: float, wf: float, wt: float, wc: float
    ) -> Tuple[List[int], Dict[int, float]]:
        evaluados = []
        ips_map: Dict[int, float] = {}
        for id_p, s_v, f_v, t_v, c_v, fall, grav, tot_sin in perfiles:
            ip_v = round(
                min(100.0, max(0.0, ws * s_v + wf * f_v + wt * t_v + wc * c_v)), 1
            )
            ips_map[id_p] = ip_v
            # RB-7: IP desc, fallecidos desc, graves desc, total_siniestros desc, id_punto asc
            evaluados.append((-ip_v, -fall, -grav, -tot_sin, id_p))
        evaluados.sort()
        return [ev[4] for ev in evaluados], ips_map

    orden_base, ips_base = _evaluar_con_pesos(
        pesos_ref.w_severidad,
        pesos_ref.w_frecuencia,
        pesos_ref.w_tendencia,
        pesos_ref.w_contexto,
    )
    k_eff = min(max(1, top_k), len(orden_base))
    top_k_base = set(orden_base[:k_eff])
    lider_base = orden_base[0]

    rng = random.Random(semilla)
    w0 = (
        pesos_ref.w_severidad,
        pesos_ref.w_frecuencia,
        pesos_ref.w_tendencia,
        pesos_ref.w_contexto,
    )

    spearman_vals: List[float] = []
    retencion_vals: List[float] = []
    aciertos_top_1 = 0
    ip_global_min = 100.0
    ip_global_max = 0.0

    suma_ips: Dict[int, float] = {p[0]: 0.0 for p in perfiles}
    min_ips: Dict[int, float] = {p[0]: 100.0 for p in perfiles}
    max_ips: Dict[int, float] = {p[0]: 0.0 for p in perfiles}
    suma_rangos: Dict[int, float] = {p[0]: 0.0 for p in perfiles}
    apariciones_top_k: Dict[int, int] = {p[0]: 0 for p in perfiles}

    for _ in range(n_iteraciones):
        crudos = [
            max(0.0, wb * (1.0 + rng.uniform(-variacion_relativa, variacion_relativa)))
            for wb in w0
        ]
        suma_w = sum(crudos)
        if suma_w <= 0.0:
            ws, wf, wt, wc = 0.25, 0.25, 0.25, 0.25
        else:
            ws, wf, wt, wc = (c / suma_w for c in crudos)

        orden_sim, ips_sim = _evaluar_con_pesos(ws, wf, wt, wc)
        spearman_vals.append(_correlacion_spearman(orden_base, orden_sim))

        top_k_sim = set(orden_sim[:k_eff])
        retencion_vals.append(len(top_k_base & top_k_sim) / k_eff)
        if orden_sim[0] == lider_base:
            aciertos_top_1 += 1

        for rank_idx, id_p in enumerate(orden_sim):
            ip_val = ips_sim[id_p]
            if ip_val < ip_global_min:
                ip_global_min = ip_val
            if ip_val > ip_global_max:
                ip_global_max = ip_val
            suma_ips[id_p] += ip_val
            min_ips[id_p] = min(min_ips[id_p], ip_val)
            max_ips[id_p] = max(max_ips[id_p], ip_val)
            suma_rangos[id_p] += rank_idx + 1
            if rank_idx < k_eff:
                apariciones_top_k[id_p] += 1

    spearman_ordenados = sorted(spearman_vals)
    idx_p05 = min(
        len(spearman_ordenados) - 1, max(0, int(0.05 * len(spearman_ordenados)))
    )

    resumen_puntos: Dict[int, Dict[str, float]] = {}
    for id_p, *_ in perfiles:
        resumen_puntos[id_p] = {
            "ip_base": ips_base[id_p],
            "ip_media": round(suma_ips[id_p] / n_iteraciones, 2),
            "ip_min": min_ips[id_p],
            "ip_max": max_ips[id_p],
            "rango_medio": round(suma_rangos[id_p] / n_iteraciones, 2),
            "probabilidad_top_k": round(apariciones_top_k[id_p] / n_iteraciones, 4),
        }

    return {
        "n_iteraciones": n_iteraciones,
        "variacion_relativa": variacion_relativa,
        "top_k_evaluado": k_eff,
        "ranking_base": orden_base,
        "spearman_media": round(sum(spearman_vals) / n_iteraciones, 4),
        "spearman_min": round(spearman_ordenados[0], 4),
        "spearman_p05": round(spearman_ordenados[idx_p05], 4),
        "retencion_top_k_media": round(sum(retencion_vals) / n_iteraciones, 4),
        "retencion_top_k_min": round(min(retencion_vals), 4),
        "estabilidad_top_1": round(aciertos_top_1 / n_iteraciones, 4),
        "ip_global_min": ip_global_min,
        "ip_global_max": ip_global_max,
        "estabilidad_por_punto": resumen_puntos,
    }


_ENTORNO_CACHE: Optional[Dict[int, Tuple[int, int]]] = None
_ALERTS_PUNTOS_CACHE: Optional[Tuple[Tuple[int, float, float, int, int], ...]] = None
_RANKING_BASE_CACHE: Dict[
    Tuple[str, int, int],
    Tuple[
        Tuple[
            int,
            float,
            float,
            str,
            int,
            int,
            int,
            int,
            int,
            Tuple[Tuple[int, int], ...],
        ],
        ...,
    ],
] = {}
_CAPA_BASE_CACHE: Dict[
    Tuple[str, Optional[int]],
    Tuple[
        Tuple[
            int,
            float,
            float,
            str,
            int,
            int,
            int,
            int,
            int,
            Tuple[Tuple[int, int], ...],
        ],
        ...,
    ],
] = {}
_ENTORNO_CACHE_LOCK = threading.Lock()
_SALIDA_QUERY_LOCK = threading.Lock()
_BUFFER_ENTORNO_METROS = 150.0
# Prefiltro en grados WGS84 (~265 m E-O x ~333 m N-S en Concepción) que habilita
# el índice GiST sobre `geometry(Point, 4326)` antes del cálculo exacto Geography.
_BUFFER_ENTORNO_GRADOS_BBOX = 0.003


def limpiar_cache_entorno() -> None:
    """Invalida los cachés en memoria de datos geoespaciales estáticos."""
    global _ENTORNO_CACHE, _ALERTS_PUNTOS_CACHE
    with _ENTORNO_CACHE_LOCK:
        _ENTORNO_CACHE = None
    with _SALIDA_QUERY_LOCK:
        _ALERTS_PUNTOS_CACHE = None
        _RANKING_BASE_CACHE.clear()
        _CAPA_BASE_CACHE.clear()


def _consultar_conteos_entorno(
    db: Session, ids: Optional[List[int]] = None
) -> Dict[int, Tuple[int, int]]:
    query = db.query(
        PuntoCritico.id_punto,
        func.count(ElementoUrbano.id_elemento)
        .filter(ElementoUrbano.categoria == "colegio")
        .label("colegios"),
        func.count(ElementoUrbano.id_elemento)
        .filter(ElementoUrbano.categoria == "paradero")
        .label("paraderos"),
    ).join(
        ElementoUrbano,
        ST_DWithin(
            ElementoUrbano.geometry,
            PuntoCritico.geometry,
            _BUFFER_ENTORNO_GRADOS_BBOX,
        )
        & ST_DWithin(
            cast(ElementoUrbano.geometry, Geography),
            cast(PuntoCritico.geometry, Geography),
            _BUFFER_ENTORNO_METROS,
        ),
    )
    if ids is not None:
        query = query.filter(PuntoCritico.id_punto.in_(ids))
    rows = query.group_by(PuntoCritico.id_punto).all()
    return {r.id_punto: (int(r.colegios), int(r.paraderos)) for r in rows}


def _conteos_entorno(
    db: Session, ids: Optional[List[int]] = None
) -> Dict[int, Tuple[int, int]]:
    """Un solo agregado espacial cacheado en memoria para compartir entre capa y ranking.

    Como `punto_critico` y `elemento_urbano` son catálogos estáticos de solo lectura
    para la API, el mapa completo `{id_punto: (colegios, paraderos)}` se calcula una
    sola vez y se reutiliza en memoria sin repetir el JOIN espacial por petición.
    """
    global _ENTORNO_CACHE

    if Session is object or not isinstance(db, Session):
        if ids is not None and not ids:
            return {}
        return _consultar_conteos_entorno(db, ids)

    if _ENTORNO_CACHE is not None:
        return _ENTORNO_CACHE

    with _ENTORNO_CACHE_LOCK:
        if _ENTORNO_CACHE is None:
            _ENTORNO_CACHE = _consultar_conteos_entorno(db)
        return _ENTORNO_CACHE


@persistent
def obtener_capa_riesgo_publico(
    db: Session,
    comuna: Optional[str] = None,
    bbox: Optional[str] = None,
    limit: Optional[int] = None,
) -> GeoJsonFeatureCollection:
    """Retorna la capa GeoJSON pública con coordenadas WGS84 y estadísticas agregadas."""
    try:
        filtro_comuna = _normalizar_comuna_filtro(comuna)

        query = (
            db.query(
                PuntoCritico.id_punto,
                ST_X(PuntoCritico.geometry).label("lon"),
                ST_Y(PuntoCritico.geometry).label("lat"),
                Comuna.nombre.label("comuna_nombre"),
                func.coalesce(func.sum(Registro.cantidad_siniestros), 0).label(
                    "total_siniestros"
                ),
                func.coalesce(func.sum(Registro.fallecidos), 0).label(
                    "total_fallecidos"
                ),
                func.coalesce(func.sum(Registro.graves), 0).label("total_graves"),
                func.coalesce(func.sum(Registro.menos_graves), 0).label(
                    "total_menos_graves"
                ),
                func.coalesce(func.sum(Registro.leves), 0).label("total_leves"),
                *[
                    func.sum(Registro.cantidad_siniestros)
                    .filter(Registro.anio == anio_hist)
                    .label(f"sin_{anio_hist}")
                    for anio_hist in _ANIOS_HISTORICOS
                ],
            )
            .join(Comuna, ST_Contains(Comuna.geometry, PuntoCritico.geometry))
            .outerjoin(Registro, Registro.id_punto == PuntoCritico.id_punto)
            .filter(Comuna.nombre.ilike(f"%{filtro_comuna}%"))
            .group_by(PuntoCritico.id_punto, PuntoCritico.geometry, Comuna.nombre)
        )

        if bbox:
            try:
                min_x, min_y, max_x, max_y = [float(c.strip()) for c in bbox.split(",")]
                if not all(
                    math.isfinite(v) for v in (min_x, min_y, max_x, max_y)
                ) or not (
                    -180 <= min_x <= max_x <= 180 and -90 <= min_y <= max_y <= 90
                ):
                    raise ValueError("Límites fuera de rango")
                envelope = ST_SetSRID(ST_MakeEnvelope(min_x, min_y, max_x, max_y), 4326)
                query = query.filter(ST_Intersects(PuntoCritico.geometry, envelope))
            except ValueError as exc:
                raise HTTPException(
                    400, "El bbox debe contener minLon,minLat,maxLon,maxLat válidos."
                ) from exc

        # El contrato devuelve la capa comunal, no un Top N parcial del ranking.
        use_cache = Session is not object and isinstance(db, Session) and not bbox
        capa_key = (filtro_comuna.lower(), limit)

        if use_cache and capa_key in _CAPA_BASE_CACHE:
            base_rows = _CAPA_BASE_CACHE[capa_key]
        else:

            def _fetch_capa_rows():
                q = query.order_by(
                    desc("total_siniestros"), PuntoCritico.id_punto
                ).limit(limit)
                raw = q.all()
                parsed = []
                for r in raw:
                    c_disp = (
                        "Concepción"
                        if "concepc" in (r.comuna_nombre or "").lower()
                        else r.comuna_nombre
                    )
                    parsed.append(
                        (
                            r.id_punto,
                            round(float(r.lon), 6),
                            round(float(r.lat), 6),
                            c_disp,
                            int(r.total_siniestros),
                            int(r.total_fallecidos),
                            int(r.total_graves),
                            int(r.total_menos_graves),
                            int(r.total_leves),
                            _extraer_serie_fila(r),
                        )
                    )
                return tuple(parsed)

            if use_cache:
                with _SALIDA_QUERY_LOCK:
                    if capa_key not in _CAPA_BASE_CACHE:
                        _CAPA_BASE_CACHE[capa_key] = _fetch_capa_rows()
                    base_rows = _CAPA_BASE_CACHE[capa_key]
            else:
                base_rows = _fetch_capa_rows()

        if not base_rows:
            return GeoJsonFeatureCollection(type="FeatureCollection", features=[])

        entorno = _conteos_entorno(db, [r[0] for r in base_rows])
        ponderaciones = crud_service.obtener_ponderaciones()
        features: List[GeoJsonFeature] = []
        for (
            id_punto,
            lon_r,
            lat_r,
            nombre_comuna_disp,
            tot_sin,
            tot_fall,
            tot_grav,
            tot_mgrav,
            tot_lev,
            serie_anual,
        ) in base_rows:
            colegios, paraderos = entorno.get(id_punto, (0, 0))
            ip, nivel, _, _, t_val, _ = _calcular_scoring(
                total_siniestros=tot_sin,
                fallecidos=tot_fall,
                graves=tot_grav,
                menos_graves=tot_mgrav,
                leves=tot_lev,
                colegios_count=colegios,
                paraderos_count=paraderos,
                ponderaciones=ponderaciones,
                serie_anual=serie_anual,
            )

            nombre_punto = f"Punto Crítico #{id_punto} ({nombre_comuna_disp})"

            features.append(
                GeoJsonFeature(
                    type="Feature",
                    id=id_punto,
                    geometry=GeoJsonPoint(
                        type="Point",
                        coordinates=[lon_r, lat_r],
                    ),
                    properties=PuntoCriticoProperties(
                        id_punto=id_punto,
                        nombre_interseccion=nombre_punto,
                        comuna=nombre_comuna_disp,
                        nivel_riesgo=nivel,
                        indice_prioridad=ip,
                        total_siniestros=tot_sin,
                        total_fallecidos=tot_fall,
                        total_graves=tot_grav,
                        tendencia=_clasificar_tendencia(t_val, tot_sin),
                        resumen_publico=f"Sector con {tot_sin} siniestros registrados y prioridad relativa {nivel}.",
                    ),
                )
            )

        return GeoJsonFeatureCollection(type="FeatureCollection", features=features)
    except Exception:
        raise


@persistent
def obtener_ranking(
    db: Session,
    comuna: Optional[str] = "Concepción",
    anio: Optional[int] = None,
    periodo_inicio: Optional[int] = 2020,
    periodo_fin: Optional[int] = 2025,
    limit: int = 10,
    offset: int = 0,
) -> RankingResponse:
    """Genera el ranking jerarquizado de puntos críticos según el índice de prioridad (RF-3, RB-5, RB-7)."""
    comuna_nombre_resp = comuna or "Concepción"
    if anio is not None:
        p_ini = anio
        p_fin = anio
        periodo_resp = str(anio)
    else:
        p_ini = periodo_inicio or 2020
        p_fin = periodo_fin or 2025
        periodo_resp = str(p_ini) if p_ini == p_fin else f"{p_ini}-{p_fin}"

    try:
        filtro_comuna = _normalizar_comuna_filtro(comuna)

        query = (
            db.query(
                PuntoCritico.id_punto,
                ST_X(PuntoCritico.geometry).label("lon"),
                ST_Y(PuntoCritico.geometry).label("lat"),
                Comuna.nombre.label("comuna_nombre"),
                func.coalesce(func.sum(Registro.cantidad_siniestros), 0).label(
                    "total_siniestros"
                ),
                func.coalesce(func.sum(Registro.fallecidos), 0).label(
                    "total_fallecidos"
                ),
                func.coalesce(func.sum(Registro.graves), 0).label("total_graves"),
                func.coalesce(func.sum(Registro.menos_graves), 0).label(
                    "total_menos_graves"
                ),
                func.coalesce(func.sum(Registro.leves), 0).label("total_leves"),
                *[
                    func.sum(Registro.cantidad_siniestros)
                    .filter(Registro.anio == anio_hist)
                    .label(f"sin_{anio_hist}")
                    for anio_hist in _ANIOS_HISTORICOS
                ],
            )
            .join(Comuna, ST_Contains(Comuna.geometry, PuntoCritico.geometry))
            .outerjoin(
                Registro,
                (Registro.id_punto == PuntoCritico.id_punto)
                & (Registro.anio >= p_ini)
                & (Registro.anio <= p_fin),
            )
            .filter(Comuna.nombre.ilike(f"%{filtro_comuna}%"))
            .group_by(PuntoCritico.id_punto, PuntoCritico.geometry, Comuna.nombre)
        )

        use_cache = Session is not object and isinstance(db, Session)
        rank_key = (filtro_comuna.lower(), p_ini, p_fin)

        if use_cache and rank_key in _RANKING_BASE_CACHE:
            base_rows = _RANKING_BASE_CACHE[rank_key]
        else:

            def _fetch_ranking_rows():
                raw = query.all()
                parsed = []
                for r in raw:
                    c_disp = (
                        "Concepción"
                        if "concepc" in (r.comuna_nombre or "").lower()
                        else (r.comuna_nombre or comuna_nombre_resp)
                    )
                    parsed.append(
                        (
                            r.id_punto,
                            round(float(r.lat), 6) if r.lat is not None else 0.0,
                            round(float(r.lon), 6) if r.lon is not None else 0.0,
                            c_disp,
                            int(r.total_siniestros or 0),
                            int(r.total_fallecidos or 0),
                            int(r.total_graves or 0),
                            int(r.total_menos_graves or 0),
                            int(r.total_leves or 0),
                            _extraer_serie_fila(r),
                        )
                    )
                return tuple(parsed)

            if use_cache:
                with _SALIDA_QUERY_LOCK:
                    if rank_key not in _RANKING_BASE_CACHE:
                        _RANKING_BASE_CACHE[rank_key] = _fetch_ranking_rows()
                    base_rows = _RANKING_BASE_CACHE[rank_key]
            else:
                base_rows = _fetch_ranking_rows()

        ponderaciones = crud_service.obtener_ponderaciones()
        if not base_rows:
            logger.info(
                "Consulta de ranking sin registros para comuna '%s' (%s). Retornando resultado vacío legítimo.",
                comuna_nombre_resp,
                periodo_resp,
            )
            return RankingResponse(
                total_puntos=0,
                configuracion_version=ponderaciones.version,
                fecha_calculo=datetime.now(timezone.utc).isoformat(),
                comuna=comuna_nombre_resp,
                periodo=periodo_resp,
                puntos=[],
                puntos_sin_indice=[],
            )

        entorno = _conteos_entorno(db, [r[0] for r in base_rows])
        candidatos = []
        sin_indice_raw = []

        for (
            id_punto,
            lat_r,
            lon_r,
            nombre_comuna_disp,
            tot_sin,
            tot_fall,
            tot_grav,
            tot_mgrav,
            tot_lev,
            serie_anual,
        ) in base_rows:
            if tot_sin > 0:
                colegios, paraderos = entorno.get(id_punto, (0, 0))
                ip, nivel, s, f, t, c = _calcular_scoring(
                    total_siniestros=tot_sin,
                    fallecidos=tot_fall,
                    graves=tot_grav,
                    menos_graves=tot_mgrav,
                    leves=tot_lev,
                    colegios_count=colegios,
                    paraderos_count=paraderos,
                    ponderaciones=ponderaciones,
                    serie_anual=serie_anual,
                )
                candidatos.append(
                    (
                        ip,
                        tot_fall,
                        tot_grav,
                        tot_sin,
                        id_punto,
                        nivel,
                        s,
                        f,
                        t,
                        c,
                        lat_r,
                        lon_r,
                        nombre_comuna_disp,
                    )
                )
            else:
                sin_indice_raw.append((id_punto, lat_r, lon_r, nombre_comuna_disp))

        # RB-7: Criterio estricto de ordenación del contrato OpenAPI:
        # 1. IP descendente
        # 2. Fallecidos descendente
        # 3. Graves descendente
        # 4. Total siniestros descendente
        # 5. id_punto ascendente
        candidatos.sort(
            key=lambda x: (
                -x[0],
                -x[1],
                -x[2],
                -x[3],
                x[4],
            )
        )

        total_puntos = len(candidatos)
        puntos_pagina = (
            candidatos[offset : offset + limit] if offset < total_puntos else []
        )

        items: List[PuntoRankingItem] = []
        for idx, item in enumerate(puntos_pagina):
            items.append(
                PuntoRankingItem(
                    id_punto=item[4],
                    posicion_ranking=offset + idx + 1,
                    nombre_interseccion=f"Intersección #{item[4]} ({item[12]})",
                    comuna=item[12],
                    latitud=item[10],
                    longitud=item[11],
                    nivel_riesgo=item[5],
                    indice_prioridad=item[0],
                    severidad_s=item[6],
                    frecuencia_f=item[7],
                    tendencia_t=item[8],
                    contexto_c=item[9],
                    total_siniestros=item[3],
                    total_fallecidos=item[1],
                    total_graves=item[2],
                    estado_indice="CALCULADO",
                )
            )

        puntos_sin_indice = (
            [
                PuntoSinIndiceItem(
                    id_punto=p_id,
                    nombre_interseccion=f"Intersección #{p_id} ({c_disp})",
                    comuna=c_disp,
                    latitud=p_lat,
                    longitud=p_lon,
                    motivo=f"Sin registros de siniestros en período {periodo_resp}",
                )
                for p_id, p_lat, p_lon, c_disp in sin_indice_raw[:limit]
            ]
            if not items
            else []
        )

        return RankingResponse(
            total_puntos=total_puntos,
            configuracion_version=ponderaciones.version,
            fecha_calculo=datetime.now(timezone.utc).isoformat(),
            comuna=comuna_nombre_resp,
            periodo=periodo_resp,
            puntos=items,
            puntos_sin_indice=puntos_sin_indice,
        )
    except Exception:
        raise


@persistent
def obtener_detalle_punto(
    db: Session,
    id_punto: int,
    anio: Optional[int] = None,
    periodo_inicio: Optional[int] = None,
    periodo_fin: Optional[int] = None,
) -> Optional[PuntoCriticoTecnicoDetail]:
    """Obtiene el detalle analítico completo de un punto crítico con entorno urbano y filtro temporal opcional."""
    try:
        punto_row = (
            db.query(
                PuntoCritico.id_punto,
                PuntoCritico.geometry,
                ST_X(PuntoCritico.geometry).label("lon"),
                ST_Y(PuntoCritico.geometry).label("lat"),
                Comuna.nombre.label("comuna_nombre"),
            )
            .outerjoin(Comuna, ST_Contains(Comuna.geometry, PuntoCritico.geometry))
            .filter(PuntoCritico.id_punto == id_punto)
            .first()
        )

        if not punto_row:
            return None

        if anio is not None:
            p_ini: Optional[int] = anio
            p_fin: Optional[int] = anio
        else:
            p_ini = periodo_inicio
            p_fin = periodo_fin

        reg_query = db.query(Registro).filter(Registro.id_punto == id_punto)
        if p_ini is not None:
            reg_query = reg_query.filter(Registro.anio >= p_ini)
        if p_fin is not None:
            reg_query = reg_query.filter(Registro.anio <= p_fin)

        registros = reg_query.order_by(desc(Registro.anio)).all()

        historico_anual = [
            HistoricoSiniestrosAnual(
                anio=r.anio,
                cantidad_siniestros=r.cantidad_siniestros,
                fallecidos=r.fallecidos,
                graves=r.graves,
                menos_graves=r.menos_graves,
                leves=r.leves,
            )
            for r in registros
        ]

        total_sin = sum(r.cantidad_siniestros for r in registros)
        total_fall = sum(r.fallecidos for r in registros)
        total_grav = sum(r.graves for r in registros)
        total_mg = sum(r.menos_graves for r in registros)
        total_lev = sum(r.leves for r in registros)

        punto_geog = cast(
            ST_SetSRID(ST_MakePoint(float(punto_row.lon), float(punto_row.lat)), 4326),
            Geography,
        )
        elem_geog = cast(ElementoUrbano.geometry, Geography)

        elementos_cercanos = (
            db.query(
                ElementoUrbano.id_elemento,
                ElementoUrbano.nombre,
                ElementoUrbano.categoria,
                ST_Distance(elem_geog, punto_geog).label("dist_m"),
            )
            .filter(ST_DWithin(elem_geog, punto_geog, 150.0))
            .order_by("dist_m")
            .all()
        )

        colegios = [e for e in elementos_cercanos if e.categoria == "colegio"]
        paraderos = [e for e in elementos_cercanos if e.categoria == "paradero"]

        colegio_top = (
            ElementoUrbanoCercano(
                id_elemento=colegios[0].id_elemento,
                nombre=colegios[0].nombre or "Colegio cercano",
                categoria="colegio",
                distancia_m=int(colegios[0].dist_m),
            )
            if colegios
            else None
        )

        paradero_top = (
            ElementoUrbanoCercano(
                id_elemento=paraderos[0].id_elemento,
                nombre=paraderos[0].nombre or "Paradero cercano",
                categoria="paradero",
                distancia_m=int(paraderos[0].dist_m),
            )
            if paraderos
            else None
        )

        total_fichas = (
            db.query(func.count(FichaInspeccion.id_ficha))
            .filter(FichaInspeccion.id_punto == id_punto)
            .scalar()
            or 0
        )

        serie_anual = [
            (r.anio, r.cantidad_siniestros)
            for r in registros
            if r.cantidad_siniestros and r.cantidad_siniestros > 0
        ]
        ponderaciones = crud_service.obtener_ponderaciones()
        ip, nivel, s, f, t, c = _calcular_scoring(
            total_siniestros=total_sin,
            fallecidos=total_fall,
            graves=total_grav,
            menos_graves=total_mg,
            leves=total_lev,
            colegios_count=len(colegios),
            paraderos_count=len(paraderos),
            ponderaciones=ponderaciones,
            serie_anual=serie_anual,
        )

        nombre_comuna_disp = "Concepción"
        if punto_row.comuna_nombre and "concepc" in punto_row.comuna_nombre.lower():
            nombre_comuna_disp = "Concepción"

        ref_urbana = (
            paradero_top.nombre
            if paradero_top
            else (colegio_top.nombre if colegio_top else f"Sector #{id_punto}")
        )
        nombre_interseccion = f"Punto #{id_punto} ({ref_urbana})"

        if p_ini is not None and p_fin is not None:
            periodo_desc = str(p_ini) if p_ini == p_fin else f"{p_ini}-{p_fin}"
            sufijo_periodo = f"en período {periodo_desc}"
        elif p_ini is not None:
            sufijo_periodo = f"desde {p_ini}"
        elif p_fin is not None:
            sufijo_periodo = f"hasta {p_fin}"
        else:
            sufijo_periodo = "en serie histórica"

        return PuntoCriticoTecnicoDetail(
            id_punto=id_punto,
            nombre_interseccion=nombre_interseccion,
            comuna=nombre_comuna_disp,
            latitud=round(float(punto_row.lat), 6),
            longitud=round(float(punto_row.lon), 6),
            nivel_riesgo=nivel,
            indice_prioridad=ip,
            estado_indice="CALCULADO" if registros else "SIN_INDICE_DISPONIBLE",
            configuracion_pesos_version=ponderaciones.version,
            desglose_scoring=DesgloseFactoresScoring(
                formula="IP = w1*S + w2*F + w3*T + w4*C",
                w_severidad=ponderaciones.w_severidad,
                severidad_s=s,
                aporte_severidad=round(ponderaciones.w_severidad * s, 2),
                w_frecuencia=ponderaciones.w_frecuencia,
                frecuencia_f=f,
                aporte_frecuencia=round(ponderaciones.w_frecuencia * f, 2),
                w_tendencia=ponderaciones.w_tendencia,
                tendencia_t=t,
                aporte_tendencia=round(ponderaciones.w_tendencia * t, 2),
                w_contexto=ponderaciones.w_contexto,
                contexto_c=c,
                aporte_contexto=round(ponderaciones.w_contexto * c, 2),
            ),
            historico_anual=historico_anual,
            entorno_urbano=EntornoUrbanoContexto(
                buffer_metros=150,
                total_colegios_buffer=len(colegios),
                total_paraderos_buffer=len(paraderos),
                colegio_mas_cercano=colegio_top,
                paradero_mas_cercano=paradero_top,
            ),
            total_fichas_inspeccion=total_fichas,
            explicacion_tecnica=f"Intersección evaluada con {total_sin} siniestros y {total_fall} fallecidos {sufijo_periodo}.",
            advertencia_legal="El índice expresa prioridad relativa dentro de Concepción (RB-6).",
        )
    except Exception:
        raise


def _distancia_haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distancia geodésica aproximada en metros sobre esfera WGS84 media."""
    r_m = 6371008.8
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = phi2 - phi1
    dlambda = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi * 0.5) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda * 0.5) ** 2
    )
    return 2.0 * r_m * math.asin(min(1.0, math.sqrt(a)))


def _obtener_puntos_alertas_cacheados(
    db: Session,
) -> Tuple[Tuple[int, float, float, int, int], ...]:
    global _ALERTS_PUNTOS_CACHE
    if _ALERTS_PUNTOS_CACHE is not None:
        return _ALERTS_PUNTOS_CACHE

    with _SALIDA_QUERY_LOCK:
        if _ALERTS_PUNTOS_CACHE is None:
            rows = (
                db.query(
                    PuntoCritico.id_punto,
                    ST_Y(PuntoCritico.geometry).label("lat"),
                    ST_X(PuntoCritico.geometry).label("lon"),
                    func.coalesce(func.sum(Registro.fallecidos), 0).label("fallecidos"),
                    func.coalesce(func.sum(Registro.cantidad_siniestros), 0).label(
                        "total_siniestros"
                    ),
                )
                .outerjoin(Registro, Registro.id_punto == PuntoCritico.id_punto)
                .group_by(PuntoCritico.id_punto, PuntoCritico.geometry)
                .all()
            )
            _ALERTS_PUNTOS_CACHE = tuple(
                (
                    int(r.id_punto),
                    float(r.lat),
                    float(r.lon),
                    int(r.fallecidos or 0),
                    int(r.total_siniestros or 0),
                )
                for r in rows
            )
        return _ALERTS_PUNTOS_CACHE


_ALERT_MAX_ANTIGUEDAD_S = 5.0
_ALERT_MAX_ACCURACY_M = 30.0
_ALERT_MIN_SPEED_MPS = 1.38
_ALERT_MAX_TTC_S = 12.0


def _parse_timestamp_utc(raw_ts: Optional[str]) -> Optional[datetime]:
    """Parsea una marca de tiempo ISO 8601 y la normaliza a UTC."""
    if not raw_ts or not isinstance(raw_ts, str):
        return None
    ts_str = raw_ts.strip()
    if not ts_str:
        return None
    if ts_str.endswith("Z"):
        ts_str = ts_str[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(ts_str)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@persistent
def evaluar_alerta_proximidad(
    db: Session,
    payload: AlertCheckRequest,
    ahora: Optional[datetime] = None,
) -> AlertCheckResponse:
    """Evalúa la posición instantánea del vehículo con PostGIS para emitir alerta sonora/visual (RF-8, RB-13, RB-14)."""
    try:
        # RB-13: Antigüedad de ubicación <= 5 s
        ahora_utc = (
            ahora.astimezone(timezone.utc)
            if ahora is not None
            else datetime.now(timezone.utc)
        )
        ts_utc = _parse_timestamp_utc(getattr(payload, "timestamp", None))
        if (
            ts_utc is None
            or (ahora_utc - ts_utc).total_seconds() > _ALERT_MAX_ANTIGUEDAD_S
        ):
            return AlertCheckResponse(
                alerta_activa=False,
                telemetria_status="TELEMETRIA_OBSOLETA",
                alerta=None,
            )

        # RB-13: Precisión GPS <= 30 m
        accuracy_m = getattr(payload, "accuracy_m", None)
        if accuracy_m is not None and accuracy_m > _ALERT_MAX_ACCURACY_M:
            return AlertCheckResponse(
                alerta_activa=False,
                telemetria_status="BAJA_PRECISION_GPS",
                alerta=None,
            )

        lat = getattr(payload, "latitude", getattr(payload, "latitud", -36.8271))
        lon = getattr(payload, "longitude", getattr(payload, "longitud", -73.0543))

        # RB-13: Velocidad instantánea >= 1,38 m/s (≈ 5 km/h)
        vel_mps = getattr(payload, "speed_mps", None)
        if vel_mps is None:
            vel_kmh = getattr(payload, "velocidad_kmh", 0.0) or 0.0
            vel_mps = vel_kmh * (1000.0 / 3600.0)

        if vel_mps < _ALERT_MIN_SPEED_MPS:
            return AlertCheckResponse(
                alerta_activa=False,
                telemetria_status="SUPRIMIDO_VELOCIDAD_BAJA",
                alerta=None,
            )

        if Session is not object and isinstance(db, Session):
            puntos = _obtener_puntos_alertas_cacheados(db)
            candidatos = []
            for p_id, p_lat, p_lon, fall, tot_sin in puntos:
                if abs(p_lat - lat) > 0.0022 or abs(p_lon - lon) > 0.003:
                    continue
                dist_m = _distancia_haversine_m(lat, lon, p_lat, p_lon)
                if dist_m <= 200.0:
                    candidatos.append(
                        SimpleNamespace(
                            id_punto=p_id,
                            lat=p_lat,
                            lon=p_lon,
                            distancia_m=dist_m,
                            fallecidos=fall,
                            total_siniestros=tot_sin,
                        )
                    )
            candidatos.sort(key=lambda item: item.distancia_m)
        else:
            user_pt = ST_SetSRID(ST_MakePoint(lon, lat), 4326)
            user_geog = cast(user_pt, Geography)
            punto_geog = cast(PuntoCritico.geometry, Geography)

            query_candidatos = (
                db.query(
                    PuntoCritico.id_punto,
                    ST_Distance(punto_geog, user_geog).label("distancia_m"),
                    ST_X(PuntoCritico.geometry).label("lon"),
                    ST_Y(PuntoCritico.geometry).label("lat"),
                    func.coalesce(func.sum(Registro.fallecidos), 0).label("fallecidos"),
                    func.coalesce(func.sum(Registro.cantidad_siniestros), 0).label(
                        "total_siniestros"
                    ),
                )
                .outerjoin(Registro, Registro.id_punto == PuntoCritico.id_punto)
                .filter(
                    ST_DWithin(PuntoCritico.geometry, user_pt, 0.004)
                    & ST_DWithin(punto_geog, user_geog, 200.0)
                )
                .group_by(PuntoCritico.id_punto, PuntoCritico.geometry)
                .order_by("distancia_m")
            )

            candidatos = []
            if hasattr(query_candidatos, "all"):
                res = query_candidatos.all()
                if res:
                    candidatos = res if isinstance(res, list) else [res]
            if not candidatos and hasattr(query_candidatos, "first"):
                first_row = query_candidatos.first()
                if first_row:
                    candidatos = [first_row]

        if not candidatos:
            return AlertCheckResponse(
                alerta_activa=False,
                telemetria_status="SIN_PUNTOS_EN_RANGO",
                alerta=None,
            )

        rumbo = getattr(payload, "heading_degrees", None)
        if rumbo is None:
            rumbo = getattr(payload, "rumbo_grados", None)

        if rumbo is None:
            return AlertCheckResponse(
                alerta_activa=False,
                telemetria_status="SUPRIMIDO_TRAYECTORIA_DIVERGENTE",
                alerta=None,
            )

        rumbo_rad = math.radians(rumbo)
        vx = vel_mps * math.sin(rumbo_rad)
        vy = vel_mps * math.cos(rumbo_rad)

        meters_per_deg_lat = 111132.95
        meters_per_deg_lon = 111132.95 * math.cos(math.radians(lat))

        ya_advertidos = set(getattr(payload, "puntos_ya_advertidos_sesion", None) or ())

        en_direccion_acercamiento = 0
        suprimidos_ya_advertidos = 0
        convergentes = []

        for p in candidatos:
            p_lon = getattr(p, "lon", lon)
            p_lat = getattr(p, "lat", lat)
            rel_x = (p_lon - lon) * meters_per_deg_lon
            rel_y = (p_lat - lat) * meters_per_deg_lat

            # Producto escalar velocidad * desplazamiento relativo
            producto_escalar = vx * rel_x + vy * rel_y
            if producto_escalar <= vel_mps * 1e-3:
                continue

            en_direccion_acercamiento += 1

            dist_m = getattr(p, "distancia_m", None)
            if dist_m is None:
                dist_m = math.hypot(rel_x, rel_y)
            else:
                dist_m = float(dist_m)

            ttc_seg = dist_m / vel_mps if vel_mps > 0 else 999.0
            if ttc_seg > _ALERT_MAX_TTC_S:
                continue

            p_id = getattr(p, "id_punto", 0)
            if p_id in ya_advertidos:
                suprimidos_ya_advertidos += 1
                continue

            convergentes.append((ttc_seg, p_id, dist_m, p))

        if not convergentes:
            if suprimidos_ya_advertidos > 0:
                motivo = "SUPRIMIDO_PUNTO_YA_ADVERTIDO"
            elif en_direccion_acercamiento > 0:
                motivo = "SUPRIMIDO_TTC_MAYOR_12S"
            else:
                motivo = "SUPRIMIDO_TRAYECTORIA_DIVERGENTE"
            return AlertCheckResponse(
                alerta_activa=False,
                telemetria_status=motivo,
                alerta=None,
            )

        # RB-14: seleccionar menor TTC; ante empate, menor id_punto
        convergentes.sort(key=lambda item: (item[0], item[1]))
        elegido_ttc, elegido_id, elegido_dist, cercano = convergentes[0]

        dist_m = round(float(elegido_dist), 1)
        ttc_seg = round(float(elegido_ttc), 1)

        fallecidos = getattr(cercano, "fallecidos", 0) or 0
        total_siniestros = getattr(cercano, "total_siniestros", 0) or 0
        es_critico = fallecidos > 0 or total_siniestros >= 50
        nivel = "CRITICO" if es_critico else "ALTO"
        patron = "BEEP_URGENTE" if es_critico else "BEEP_PRECAUCION"

        return AlertCheckResponse(
            alerta_activa=True,
            telemetria_status="EVALUADO_CON_ALERTA",
            alerta=AlertDetail(
                id_punto=cercano.id_punto,
                nombre_interseccion=f"Punto Crítico #{cercano.id_punto} (Concepción)",
                nivel_riesgo=nivel,
                distancia_m=dist_m,
                ttc_segundos=ttc_seg,
                mensaje_visual=f"⚠️ Zona de Riesgo a {int(dist_m)} m: Punto #{cercano.id_punto}",
                patron_sonoro=patron,
                instruccion_seguridad="Reduzca velocidad y preste atención al cruce",
            ),
        )
    except Exception:
        raise
