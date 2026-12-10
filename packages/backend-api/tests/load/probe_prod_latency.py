"""Sonda liviana de latencia en produccion (Render + Supabase) sin saturar cuotas."""

import argparse
import json
import math
import time
import urllib.error
import urllib.request


def fetch(base_url: str, path: str, timeout: float = 90.0) -> tuple[int, float, int]:
    """Ejecuta una solicitud GET y devuelve (status, latencia_ms, bytes)."""
    url = f"{base_url.rstrip('/')}{path}"
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            dt_ms = (time.perf_counter() - t0) * 1000.0
            return resp.status, dt_ms, len(body)
    except urllib.error.HTTPError as err:
        dt_ms = (time.perf_counter() - t0) * 1000.0
        return err.code, dt_ms, 0


def summarize(samples: list[float]) -> dict[str, float | int]:
    """Calcula estadisticos basicos (min, p50, p95, max, mean) en ms."""
    ordered = sorted(samples)
    n = len(ordered)
    p50 = ordered[math.ceil(0.50 * n) - 1]
    p95 = ordered[math.ceil(0.95 * n) - 1]
    return {
        "n": n,
        "min_ms": round(ordered[0], 1),
        "p50_ms": round(p50, 1),
        "p95_ms": round(p95, 1),
        "max_ms": round(ordered[-1], 1),
        "mean_ms": round(sum(ordered) / n, 1),
    }


def run_probe(base_url: str, count: int, delay: float) -> dict[str, object]:
    """Ejecuta wake-up en /health y luego N peticiones secuenciales por endpoint."""
    print("=== Probe 0 (wake-up / posible cold start) /health ===")
    st0, dt0, sz0 = fetch(base_url, "/health", timeout=120.0)
    print(f"status={st0} latency_ms={dt0:.1f} bytes={sz0}")
    time.sleep(max(delay, 0.5))

    health_times: list[float] = []
    print(f"\n=== {count} peticiones secuenciales /health ===")
    for i in range(1, count + 1):
        st, dt, sz = fetch(base_url, "/health", timeout=30.0)
        health_times.append(dt)
        print(f"#{i:02d} status={st} latency_ms={dt:.1f} bytes={sz}")
        time.sleep(delay)

    riesgo_times: list[float] = []
    riesgo_statuses: list[int] = []
    riesgo_sizes: list[int] = []
    print(f"\n=== {count} peticiones secuenciales /api/v1/publico/riesgo ===")
    for i in range(1, count + 1):
        st, dt, sz = fetch(base_url, "/api/v1/publico/riesgo", timeout=45.0)
        riesgo_times.append(dt)
        riesgo_statuses.append(st)
        riesgo_sizes.append(sz)
        print(f"#{i:02d} status={st} latency_ms={dt:.1f} bytes={sz}")
        time.sleep(delay)

    return {
        "base_url": base_url.rstrip("/"),
        "warmup_health": {"status": st0, "latency_ms": round(dt0, 1), "bytes": sz0},
        "health_seq": summarize(health_times),
        "publico_riesgo_seq": {
            **summarize(riesgo_times),
            "statuses": riesgo_statuses,
            "payload_bytes": riesgo_sizes[0] if riesgo_sizes else 0,
        },
    }


def main() -> None:
    """Punto de entrada CLI para ejecutar la sonda de latencia en produccion."""
    parser = argparse.ArgumentParser(
        description="Sonda secuencial de latencia para ALERVI en produccion."
    )
    parser.add_argument(
        "--base-url",
        default="https://alervi.onrender.com",
        help="URL base del backend desplegado.",
    )
    parser.add_argument(
        "--requests",
        type=int,
        default=10,
        help="Cantidad de peticiones secuenciales por endpoint.",
    )
    parser.add_argument(
        "--delay",
        type=float,
        default=0.5,
        help="Pausa en segundos entre solicitudes.",
    )
    args = parser.parse_args()

    report = run_probe(args.base_url, args.requests, args.delay)
    print("\n=== RESUMEN JSON ===")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
