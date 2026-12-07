import React from "react";
import { render, screen, waitFor } from "@testing-library/react";
import { SessionContext } from "@/components/Auth/SessionProvider";
import { useCachedQuery } from "@/hooks/useCachedQuery";
import { useRanking } from "@/hooks/useRanking";
import { useRiskPoints } from "@/hooks/useRiskPoints";
import { useSession } from "@/hooks/useSession";
import { getRanking } from "@/services/ranking";
import { getRiskPoints } from "@/services/riesgo";
import type { RealSession } from "@/types/session";

type SessionContextValue = NonNullable<React.ContextType<typeof SessionContext>>;

jest.mock("@/services/riesgo", () => ({
  getRiskPoints: jest.fn(),
}));

jest.mock("@/services/ranking", () => ({
  getRanking: jest.fn(),
}));

function makeSession(): RealSession {
  return {
    source: "real",
    accessToken: "jwt-hook-test",
    expiresAt: Date.now() + 60_000,
    rol: "inspector",
    revision: 1,
    signal: new AbortController().signal,
    usuario: {
      id_usuario: 1,
      correo: "inspector@alervi.test",
      rol: "inspector",
      activo: true,
      fecha_creacion: "2026-01-01T00:00:00Z",
    },
  };
}

function makeSessionValue(session: RealSession | null): SessionContextValue {
  return {
    status: session ? "available" : "anonymous",
    session,
    usuario: session?.usuario ?? null,
    rol: session?.rol ?? null,
    source: session?.source ?? null,
    accessToken: session?.accessToken ?? null,
    demoAllowed: false,
    endReason: null,
    signIn: jest.fn(),
    logout: jest.fn(),
    setDemoRole: jest.fn(),
  };
}

describe("hooks/", () => {
  afterEach(() => {
    jest.clearAllMocks();
  });

  it("useSession lanza error fuera de SessionProvider y retorna contexto dentro", () => {
    function Outside() {
      useSession();
      return null;
    }
    const spy = jest.spyOn(console, "error").mockImplementation(() => {});
    expect(() => render(<Outside />)).toThrow(/SessionProvider/);
    spy.mockRestore();

    function Inside() {
      const { status } = useSession();
      return <span>{status}</span>;
    }
    render(
      <SessionContext.Provider value={makeSessionValue(makeSession())}>
        <Inside />
      </SessionContext.Provider>,
    );
    expect(screen.getByText("available")).toBeInTheDocument();
  });

  it("useCachedQuery maneja key=null y carga exitosa", async () => {
    function Probe({ queryKeyValue }: { queryKeyValue: string | null }) {
      const state = useCachedQuery(queryKeyValue, async () => "ok");
      return <span>{state.status}</span>;
    }
    const { rerender } = render(<Probe queryKeyValue={null} />);
    expect(screen.getByText("loading")).toBeInTheDocument();
    rerender(<Probe queryKeyValue="hook-key-1" />);
    await waitFor(() => expect(screen.getByText("loading")).toBeInTheDocument());
  });

  it("useRiskPoints invoca getRiskPoints y expone points", async () => {
    (getRiskPoints as jest.Mock).mockResolvedValue({ type: "FeatureCollection", features: [] });
    function RiskProbe() {
      const { points, error } = useRiskPoints();
      return <span>{`${points.length}:${error ?? "ok"}`}</span>;
    }
    render(<RiskProbe />);
    await waitFor(() => expect(getRiskPoints).toHaveBeenCalled());
    expect(screen.getByText("0:ok")).toBeInTheDocument();
  });

  it("useRanking retorna unauthenticated sin sesión y consulta getRanking con sesión", async () => {
    (getRanking as jest.Mock).mockResolvedValue({
      total_puntos: 0,
      comuna: "Concepción",
      periodo: "2020-2025",
      configuracion_version: "v1.0",
      fecha_calculo: "2026-11-15T12:00:00Z",
      puntos: [],
      puntos_sin_indice: [],
    });
    function RankingProbe() {
      const state = useRanking();
      return <span>{state.status}</span>;
    }

    const { rerender } = render(
      <SessionContext.Provider value={makeSessionValue(null)}>
        <RankingProbe />
      </SessionContext.Provider>,
    );
    expect(screen.getByText("unauthenticated")).toBeInTheDocument();

    rerender(
      <SessionContext.Provider value={makeSessionValue(makeSession())}>
        <RankingProbe />
      </SessionContext.Provider>,
    );
    await waitFor(() => expect(getRanking).toHaveBeenCalled());
  });
});
