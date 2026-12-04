"""
Observabilidad, correlación y métricas del backend (RNF-M-3, RNF-R-1, RNF-S-8).
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Implementa:
1. Propagación y generación segura de ``X-Correlation-ID`` mediante ``contextvars``.
2. Registro estructurado JSON en ``alervi.observability`` con los campos exigidos
   por RNF-M-3: ``timestamp``, ``component``, ``operation``, ``resultado`` y
   ``correlation_id`` (más ``method``, ``path``, ``status_code`` y ``duration_ms``).
3. Recolección acotada en memoria de métricas de cantidad, latencia (min, max,
   promedio, p50, p95, p99) y errores (4xx y 5xx) globales y por operación.
4. Privacidad por diseño (RNF-S-8): nunca lee ni registra cuerpos de petición,
   query strings, encabezados ``Authorization``/tokens, contraseñas ni coordenadas
   GPS, incluso ante rutas no registradas o cabeceras malformadas.
"""

from __future__ import annotations

import json
import logging
import math
import re
import sys
import threading
import time
import uuid
from collections import deque
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, Deque, Dict, Iterable, List, Optional, Set, Tuple

CORRELATION_HEADER = "X-Correlation-ID"
CORRELATION_HEADER_BYTES = b"x-correlation-id"
COMPONENT_NAME = "alervi-backend-api"

# Solo se aceptan IDs alfanuméricos con guion, guion bajo o dos puntos (1..64 chars).
# Excluye puntos ('.'), espacios, '@', saltos de línea, JWTs y coordenadas decimales.
_VALID_CORRELATION_ID_RE = re.compile(r"^[A-Za-z0-9_:-]{1,64}$")
_PURE_NUMERIC_RE = re.compile(r"^-?\d+$")

# Patrones defensivos de redacción para mensajes internos libres.
_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]+=*")
_SENSITIVE_KV_RE = re.compile(
    r"(?i)\b(password|clave|clave_nueva|token|access_token|codigo_mfa|"
    r"latitude|longitude|latitud|longitud)\s*[=:]\s*([^\s,;\"'&]+)"
)
_COORD_FLOAT_RE = re.compile(r"-?\d{1,3}\.\d{3,}")

_LATENCY_WINDOW_GLOBAL = 2000
_LATENCY_WINDOW_PER_OP = 1000

_correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="")

logger = logging.getLogger("alervi.observability")


def configure_observability_logging() -> None:
    """Garantiza JSON puro en stdout bajo Uvicorn/Docker sin romper pytest caplog."""
    logger.setLevel(logging.INFO)
    in_pytest = "pytest" in sys.modules
    logger.propagate = in_pytest
    has_stream = any(getattr(h, "_alervi_obs_handler", False) for h in logger.handlers)
    if not has_stream and (not in_pytest or not logging.getLogger().handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setLevel(logging.INFO)
        handler.setFormatter(logging.Formatter("%(message)s"))
        setattr(handler, "_alervi_obs_handler", True)
        logger.addHandler(handler)


configure_observability_logging()


def get_correlation_id() -> str:
    """Obtiene el identificador de correlación vigente del contexto asíncrono/hilo."""
    return _correlation_id_ctx.get()


def sanitize_correlation_id(raw_value: Optional[str]) -> str:
    """Valida ``X-Correlation-ID`` entrante o genera un UUIDv4 nuevo si no es seguro."""
    if raw_value is not None:
        candidate = raw_value.strip()
        if (
            candidate
            and _VALID_CORRELATION_ID_RE.fullmatch(candidate)
            and not _PURE_NUMERIC_RE.fullmatch(candidate)
        ):
            return candidate
    return str(uuid.uuid4())


def redact_sensitive_text(text: str) -> str:
    """Redacta tokens Bearer, claves sensibles y decimales con formato de coordenada."""
    if not text:
        return text
    cleaned = _BEARER_RE.sub("Bearer [REDACTED]", text)
    cleaned = _SENSITIVE_KV_RE.sub(r"\1=[REDACTED]", cleaned)
    cleaned = _COORD_FLOAT_RE.sub("[REDACTED_NUM]", cleaned)
    return cleaned


def classify_outcome(status_code: int) -> str:
    """Clasifica el código HTTP en el resultado canónico exigido por RNF-M-3."""
    if status_code >= 500:
        return "SERVER_ERROR"
    if status_code >= 400:
        return "CLIENT_ERROR"
    return "SUCCESS"


def _percentile(sorted_samples: List[float], pct: float) -> float:
    """Calcula el percentil lineal ``pct`` (0..100) sobre una lista ya ordenada."""
    if not sorted_samples:
        return 0.0
    if len(sorted_samples) == 1:
        return round(sorted_samples[0], 3)
    rank = (pct / 100.0) * (len(sorted_samples) - 1)
    low = int(math.floor(rank))
    high = int(math.ceil(rank))
    if low == high:
        return round(sorted_samples[low], 3)
    weight = rank - low
    val = sorted_samples[low] * (1.0 - weight) + sorted_samples[high] * weight
    return round(val, 3)


class _LatencyBucket:
    """Acumulador acotado en memoria O(1) para estadísticas de latencia."""

    __slots__ = ("count", "sum_ms", "min_ms", "max_ms", "samples")

    def __init__(self, maxlen: int) -> None:
        self.count: int = 0
        self.sum_ms: float = 0.0
        self.min_ms: float = math.inf
        self.max_ms: float = 0.0
        self.samples: Deque[float] = deque(maxlen=maxlen)

    def add(self, duration_ms: float) -> None:
        val = max(0.0, float(duration_ms))
        self.count += 1
        self.sum_ms += val
        if val < self.min_ms:
            self.min_ms = val
        if val > self.max_ms:
            self.max_ms = val
        self.samples.append(val)

    def summary(self) -> Dict[str, Any]:
        if self.count == 0:
            return {
                "count": 0,
                "min_ms": 0.0,
                "max_ms": 0.0,
                "avg_ms": 0.0,
                "p50_ms": 0.0,
                "p95_ms": 0.0,
                "p99_ms": 0.0,
            }
        ordered = sorted(self.samples)
        return {
            "count": self.count,
            "min_ms": round(self.min_ms, 3),
            "max_ms": round(self.max_ms, 3),
            "avg_ms": round(self.sum_ms / self.count, 3),
            "p50_ms": _percentile(ordered, 50.0),
            "p95_ms": _percentile(ordered, 95.0),
            "p99_ms": _percentile(ordered, 99.0),
        }


class _OperationCounter:
    """Contadores y latencias agregadas por operación canónica."""

    __slots__ = (
        "requests_total",
        "client_errors_4xx",
        "server_errors_5xx",
        "latency",
    )

    def __init__(self) -> None:
        self.requests_total: int = 0
        self.client_errors_4xx: int = 0
        self.server_errors_5xx: int = 0
        self.latency = _LatencyBucket(_LATENCY_WINDOW_PER_OP)

    def record(self, status_code: int, duration_ms: float) -> None:
        self.requests_total += 1
        if status_code >= 500:
            self.server_errors_5xx += 1
        elif status_code >= 400:
            self.client_errors_4xx += 1
        self.latency.add(duration_ms)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "requests_total": self.requests_total,
            "errors_total": self.client_errors_4xx + self.server_errors_5xx,
            "client_errors_4xx": self.client_errors_4xx,
            "server_errors_5xx": self.server_errors_5xx,
            "latency_ms": self.latency.summary(),
        }


class MetricsRegistry:
    """Registro thread-safe de métricas operacionales del backend (RNF-M-3)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.reset()

    def reset(self) -> None:
        with self._lock:
            self._requests_total: int = 0
            self._client_errors_4xx: int = 0
            self._server_errors_5xx: int = 0
            self._status_codes: Dict[str, int] = {}
            self._global_latency = _LatencyBucket(_LATENCY_WINDOW_GLOBAL)
            self._operations: Dict[str, _OperationCounter] = {}

    def record(
        self,
        *,
        method: str,
        route: str,
        status_code: int,
        duration_ms: float,
    ) -> None:
        op_key = f"{method.upper()} {route}"
        code_key = str(int(status_code))
        with self._lock:
            self._requests_total += 1
            if status_code >= 500:
                self._server_errors_5xx += 1
            elif status_code >= 400:
                self._client_errors_4xx += 1
            self._status_codes[code_key] = self._status_codes.get(code_key, 0) + 1
            self._global_latency.add(duration_ms)
            op_counter = self._operations.get(op_key)
            if op_counter is None:
                op_counter = _OperationCounter()
                self._operations[op_key] = op_counter
            op_counter.record(status_code, duration_ms)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "component": COMPONENT_NAME,
                "generated_at": datetime.now(timezone.utc)
                .isoformat()
                .replace("+00:00", "Z"),
                "requests_total": self._requests_total,
                "errors_total": self._client_errors_4xx + self._server_errors_5xx,
                "client_errors_4xx": self._client_errors_4xx,
                "server_errors_5xx": self._server_errors_5xx,
                "status_codes": dict(sorted(self._status_codes.items())),
                "latency_ms": self._global_latency.summary(),
                "operations": {
                    op: counter.to_dict()
                    for op, counter in sorted(self._operations.items())
                },
            }


metrics_registry = MetricsRegistry()


def reset_metrics() -> None:
    """Reinicia todos los contadores en memoria (útil en aislamiento de pruebas)."""
    metrics_registry.reset()


def emit_structured_log(
    *,
    operation: str,
    resultado: str,
    component: str = COMPONENT_NAME,
    correlation_id: Optional[str] = None,
    method: Optional[str] = None,
    path: Optional[str] = None,
    status_code: Optional[int] = None,
    duration_ms: Optional[float] = None,
    error_type: Optional[str] = None,
    message: Optional[str] = None,
) -> Dict[str, Any]:
    """Emite una línea JSON estructurada cumpliendo RNF-M-3 y RNF-S-8."""
    cid = correlation_id or get_correlation_id() or str(uuid.uuid4())
    record_data: Dict[str, Any] = {
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "component": component,
        "operation": operation,
        "resultado": resultado,
        "correlation_id": cid,
    }
    if method is not None:
        record_data["method"] = method
    if path is not None:
        record_data["path"] = path
    if status_code is not None:
        record_data["status_code"] = status_code
    if duration_ms is not None:
        record_data["duration_ms"] = round(float(duration_ms), 3)
    if error_type is not None:
        record_data["error_type"] = error_type
    if message is not None:
        record_data["message"] = redact_sensitive_text(message)

    serialized = json.dumps(record_data, ensure_ascii=False)
    if resultado == "SERVER_ERROR" or (status_code is not None and status_code >= 500):
        logger.error(serialized)
    elif resultado == "CLIENT_ERROR" or (
        status_code is not None and status_code >= 400
    ):
        logger.warning(serialized)
    else:
        logger.info(serialized)
    return record_data


def _extract_header_value(
    headers: Iterable[Tuple[bytes, bytes]], target_lower: bytes
) -> Optional[str]:
    for raw_name, raw_val in headers:
        if raw_name.lower() == target_lower:
            try:
                return raw_val.decode("latin-1")
            except UnicodeDecodeError:
                return None
    return None


def _collect_known_static_paths(app: Any) -> Set[str]:
    """Obtiene rutas estáticas declaradas en FastAPI para resolver preflights CORS."""
    paths: Set[str] = set()
    current = app
    for _ in range(8):
        routes = getattr(current, "routes", None)
        if routes is not None:
            for route in routes:
                r_path = getattr(route, "path", None)
                if isinstance(r_path, str) and "{" not in r_path:
                    paths.add(r_path)
            break
        current = getattr(current, "app", None)
        if current is None:
            break
    return paths


def _resolve_safe_route_path(scope: Dict[str, Any], known_static: Set[str]) -> str:
    """Retorna siempre una plantilla canónica sin datos de usuario ni coordenadas."""
    route = scope.get("route")
    route_path = getattr(route, "path", None)
    if isinstance(route_path, str) and route_path:
        return route_path
    raw_path = scope.get("path", "")
    if isinstance(raw_path, str) and raw_path in known_static:
        return raw_path
    return "UNMATCHED_ROUTE"


class ObservabilityMiddleware:
    """Middleware ASGI puro de correlación, trazas JSON y métricas (RNF-M-3, RNF-S-8).

    No consume ni almacena el stream ``receive`` (cero acceso al body JSON/GPS) y
    descarta query strings y cabeceras sensibles.
    """

    def __init__(self, app: Any, registry: Optional[MetricsRegistry] = None) -> None:
        self.app = app
        self.registry = registry if registry is not None else metrics_registry
        self._known_static_paths: Optional[Set[str]] = None

    def _get_known_paths(self) -> Set[str]:
        if self._known_static_paths is None:
            found = _collect_known_static_paths(self.app)
            if found:
                self._known_static_paths = found
                return found
            return set()
        return self._known_static_paths

    async def __call__(self, scope: Dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        raw_cid = _extract_header_value(
            scope.get("headers", ()), CORRELATION_HEADER_BYTES
        )
        correlation_id = sanitize_correlation_id(raw_cid)
        cid_bytes = correlation_id.encode("latin-1")

        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state["correlation_id"] = correlation_id

        ctx_token = _correlation_id_ctx.set(correlation_id)
        start_perf = time.perf_counter()
        status_code = 500
        response_started = False
        error_type: Optional[str] = None

        async def send_with_correlation(message: Dict[str, Any]) -> None:
            nonlocal status_code, response_started
            if message.get("type") == "http.response.start":
                response_started = True
                status_code = int(message.get("status", 200))
                raw_headers = [
                    (k, v)
                    for (k, v) in message.get("headers", ())
                    if k.lower() != CORRELATION_HEADER_BYTES
                ]
                raw_headers.append((CORRELATION_HEADER_BYTES, cid_bytes))
                message = {**message, "headers": raw_headers}
            await send(message)

        try:
            await self.app(scope, receive, send_with_correlation)
        except Exception as exc:
            status_code = 500
            error_type = type(exc).__name__
            if not response_started:
                body = json.dumps(
                    {
                        "codigo": "ERROR_INTERNO",
                        "mensaje": "Error interno del servidor.",
                        "detail": "Error interno del servidor.",
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                await send(
                    {
                        "type": "http.response.start",
                        "status": 500,
                        "headers": [
                            (b"content-type", b"application/json"),
                            (b"content-length", str(len(body)).encode("latin-1")),
                            (CORRELATION_HEADER_BYTES, cid_bytes),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
        finally:
            duration_ms = (time.perf_counter() - start_perf) * 1000.0
            method = str(scope.get("method", "UNKNOWN")).upper()
            safe_path = _resolve_safe_route_path(scope, self._get_known_paths())
            resultado = classify_outcome(status_code)

            self.registry.record(
                method=method,
                route=safe_path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
            emit_structured_log(
                operation=f"{method} {safe_path}",
                resultado=resultado,
                component=COMPONENT_NAME,
                correlation_id=correlation_id,
                method=method,
                path=safe_path,
                status_code=status_code,
                duration_ms=duration_ms,
                error_type=error_type,
            )
            _correlation_id_ctx.reset(ctx_token)
