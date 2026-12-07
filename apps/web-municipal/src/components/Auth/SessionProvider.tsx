"use client";

import {
  createContext,
  useEffect,
  useMemo,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { usePathname } from "next/navigation";
import { canUseDemoSession, DEMO_PROFILE_STORAGE_KEY } from "../../config/demo-session";
import { env } from "../../config/env";
import { demoUsers } from "../../mocks/fixtures";
import { ApiError, type RequestOptions } from "../../services/api";
import {
  changeFirstAccessPassword,
  getCurrentUser,
  login,
  type AuthenticatedLogin,
  type FirstAccessLogin,
  type LoginRequest,
} from "../../services/auth";
import { subscribeSessionInvalidation } from "../../services/session-invalidation";
import { registerQuerySession } from "../../services/query-cache";
import { DEMO_TOKEN_PREFIX } from "../../services/transport";
import {
  isSessionRole,
  isSessionUser,
  type Session,
  type SessionRole,
  type SessionStatus,
  type SessionUser,
  type RealSession,
} from "../../types/session";

type SessionEndReason = "expired" | "logout" | "first-access-expired" | "first-access-uncertain" | "first-access-denied" | null;
type RealIdentity = Pick<RealSession, "source" | "usuario" | "accessToken" | "expiresAt">;
type Identity = { source: "demo"; usuario: SessionUser; accessToken: null } | RealIdentity;
type RestoredSession = { identity: RealIdentity | null; endReason: SessionEndReason };

const REAL_SESSION_STORAGE_KEY = "alervi.real-session";

type Verification = { pathname: string | null; verifiedBefore: boolean } & (
  { status: "checking" | "verified" } | { status: "error"; message: string }
);

const UNVERIFIED: Verification = { status: "checking", pathname: null, verifiedBefore: false };

type SessionSnapshot = {
  status: SessionStatus;
  session: Session | null;
  demoAllowed: boolean;
  configuration: string | null;
  endReason: SessionEndReason;
  verification: Verification;
};

type SessionContextValue = {
  status: SessionStatus;
  session: Session | null;
  usuario: SessionUser | null;
  rol: SessionRole | null;
  source: Session["source"] | null;
  accessToken: string | null;
  demoAllowed: boolean;
  endReason: SessionEndReason;
  signIn: (credentials: LoginRequest, options?: RequestOptions) => Promise<"ordinary" | "first-access">;
  logout: () => void;
  setDemoRole: (role: SessionRole) => void;
};

type SessionFlow = {
  verification: Verification;
  verify: (pathname: string) => void;
  completeFirstAccess: (password: string, options?: RequestOptions) => Promise<void>;
};

const INITIAL_SNAPSHOT: SessionSnapshot = {
  status: "initializing",
  session: null,
  demoAllowed: false,
  configuration: null,
  endReason: null,
  verification: UNVERIFIED,
};

export const SessionContext = createContext<SessionContextValue | null>(null);
export const SessionFlowContext = createContext<SessionFlow | null>(null);

function readDemoRole(): SessionRole {
  try {
    const preference = window.sessionStorage.getItem(DEMO_PROFILE_STORAGE_KEY);
    if (isSessionRole(preference)) return preference;
    if (preference !== null) window.sessionStorage.removeItem(DEMO_PROFILE_STORAGE_KEY);
  } catch {
    // La sesión local funciona también con almacenamiento bloqueado.
  }
  return "inspector";
}

function persistRealSession(session: Session | null, configuration: string | null) {
  try {
    if (session?.source === "real" && env.apiMode !== "mock" && configuration) {
      window.sessionStorage.setItem(REAL_SESSION_STORAGE_KEY, JSON.stringify({
        version: 1,
        configuration,
        accessToken: session.accessToken,
        expiresAt: session.expiresAt,
        usuario: session.usuario,
      }));
    } else {
      window.sessionStorage.removeItem(REAL_SESSION_STORAGE_KEY);
    }
  } catch {
    // Con almacenamiento bloqueado, la sesión actual sigue funcionando en memoria.
  }
}

function restoreRealSession(configuration: string): RestoredSession {
  const empty: RestoredSession = { identity: null, endReason: null };
  if (env.apiMode === "mock") return empty;
  try {
    const raw = window.sessionStorage.getItem(REAL_SESSION_STORAGE_KEY);
    if (raw === null) return empty;
    const value: unknown = JSON.parse(raw);
    if (typeof value !== "object" || value === null || Array.isArray(value)) throw new Error("Sesión almacenada inválida");
    const stored = value as Record<string, unknown>;
    if (
      stored.version !== 1 || stored.configuration !== configuration ||
      typeof stored.accessToken !== "string" || !stored.accessToken || /[^\u0021-\u007e]/.test(stored.accessToken) || stored.accessToken.startsWith(DEMO_TOKEN_PREFIX) ||
      typeof stored.expiresAt !== "number" || !Number.isSafeInteger(stored.expiresAt) ||
      !isSessionUser(stored.usuario) || !stored.usuario.activo
    ) throw new Error("Sesión almacenada inválida");
    if (stored.expiresAt <= Date.now()) {
      persistRealSession(null, null);
      return { identity: null, endReason: "expired" };
    }
    const user = stored.usuario;
    return {
      identity: {
        source: "real",
        accessToken: stored.accessToken,
        expiresAt: stored.expiresAt,
        usuario: { id_usuario: user.id_usuario, correo: user.correo, rol: user.rol, activo: user.activo, fecha_creacion: user.fecha_creacion },
      },
      endReason: null,
    };
  } catch {
    persistRealSession(null, null);
    return empty;
  }
}

function createSessionStore() {
  let snapshot = INITIAL_SNAPSHOT;
  let controller: AbortController | null = null;
  let authRequest: AbortController | null = null;
  let verificationRequest: { controller: AbortController; pathname: string } | null = null;
  // No se publica en el contexto ni se escribe en el almacenamiento.
  let firstAccess: FirstAccessLogin | null = null;
  let expirationTimer: ReturnType<typeof setTimeout> | null = null;
  let revision = 0;
  const listeners = new Set<() => void>();

  function publish(next: SessionSnapshot) {
    snapshot = next;
    listeners.forEach((listener) => listener());
  }

  function replaceSession(
    identity: Identity | null,
    demoAllowed: boolean,
    configuration: string | null,
    options: { endReason?: SessionEndReason; pending?: FirstAccessLogin; restored?: boolean; verifiedPath?: string } = {},
  ) {
    if (expirationTimer !== null) clearTimeout(expirationTimer);
    expirationTimer = null;
    verificationRequest?.controller.abort();
    verificationRequest = null;
    firstAccess = options.pending ?? null;
    controller?.abort();
    controller = identity === null ? null : new AbortController();
    revision += 1;
    const session: Session | null = identity && controller ? {
      ...identity,
      rol: identity.usuario.rol,
      revision,
      signal: controller.signal,
    } : null;
    if (session) registerQuerySession(session);

    persistRealSession(session, configuration);
    publish({
      configuration,
      demoAllowed,
      endReason: options.endReason ?? null,
      status: firstAccess ? "first-access" : session ? (options.restored ? "initializing" : "available") : "anonymous",
      session,
      verification: options.verifiedPath ? { status: "verified", pathname: options.verifiedPath, verifiedBefore: true } : UNVERIFIED,
    });
    checkExpiration();
  }

  function checkExpiration() {
    if (expirationTimer !== null) clearTimeout(expirationTimer);
    expirationTimer = null;
    const expiresAt = firstAccess?.expiresAt ?? (snapshot.session?.source === "real" ? snapshot.session.expiresAt : null);
    if (expiresAt === null) return;
    const remaining = expiresAt - Date.now();
    if (remaining <= 0) {
      cancelAuthRequest();
      replaceSession(null, snapshot.demoAllowed, snapshot.configuration, { endReason: firstAccess ? "first-access-expired" : "expired" });
    } else {
      expirationTimer = setTimeout(checkExpiration, Math.min(remaining, 2_147_483_647));
    }
  }

  function cancelAuthRequest() {
    authRequest?.abort();
    authRequest = null;
  }

  async function withAuthRequest<T>(options: RequestOptions, perform: (options: RequestOptions & { signal: AbortSignal }) => Promise<T>): Promise<T> {
    const request = new AbortController();
    authRequest = request;
    const cancel = () => request.abort();
    if (options.signal?.aborted) cancel();
    else options.signal?.addEventListener("abort", cancel, { once: true });
    try {
      return await perform({ ...options, signal: request.signal });
    } finally {
      options.signal?.removeEventListener("abort", cancel);
      if (authRequest === request) authRequest = null;
    }
  }

  function activate(result: AuthenticatedLogin) {
    replaceSession({
      source: "real",
      usuario: result.usuario,
      accessToken: result.accessToken,
      expiresAt: Date.now() + result.expiresIn * 1000,
    }, false, snapshot.configuration);
  }

  function invalidate(session: RealSession) {
    if (snapshot.session === session) replaceSession(null, snapshot.demoAllowed, snapshot.configuration, { endReason: "expired" });
  }

  function verify(pathname: string) {
    checkExpiration();
    const session = snapshot.session;
    if (session?.source !== "real" || session.signal.aborted || verificationRequest?.pathname === pathname) return;
    verificationRequest?.controller.abort();
    const request = { controller: new AbortController(), pathname };
    verificationRequest = request;
    const verifiedBefore = snapshot.verification.pathname === pathname && snapshot.verification.status === "verified";
    publish({ ...snapshot, verification: { status: "checking", pathname, verifiedBefore } });
    void getCurrentUser({ session, signal: request.controller.signal }).then(({ usuario, requiereCambioClave }) => {
      if (verificationRequest !== request || snapshot.session !== session) return;
      if (!usuario.activo || requiereCambioClave || usuario.id_usuario !== session.usuario.id_usuario) {
        invalidate(session);
      } else if (usuario.rol !== session.rol || usuario.correo !== session.usuario.correo || usuario.fecha_creacion !== session.usuario.fecha_creacion) {
        replaceSession({ source: "real", usuario, accessToken: session.accessToken, expiresAt: session.expiresAt }, false, snapshot.configuration, { verifiedPath: pathname });
      } else {
        publish({ ...snapshot, status: "available", verification: { status: "verified", pathname, verifiedBefore: true } });
      }
    }).catch((error: unknown) => {
      if (verificationRequest !== request || snapshot.session !== session) return;
      if (error instanceof ApiError && error.status === 401) {
        invalidate(session);
        return;
      }
      const status = error instanceof ApiError ? error.status : 0;
      const message = status === 403 ? "El servicio no autorizó la verificación de tu sesión."
        : status === 0 ? "No fue posible conectar con el servicio. Revisa la conexión e intenta nuevamente."
          : "El servicio no entregó un perfil válido. Intenta nuevamente.";
      publish({ ...snapshot, verification: { status: "error", pathname, verifiedBefore: false, message } });
    }).finally(() => {
      if (verificationRequest === request) verificationRequest = null;
    });
  }

  function demoIdentity(role: SessionRole): Identity {
    return { source: "demo", usuario: { ...demoUsers[role] }, accessToken: null };
  }

  return {
    getSnapshot: () => snapshot,
    getServerSnapshot: () => INITIAL_SNAPSHOT,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
    initialize(configuration: string) {
      cancelAuthRequest();
      const allowed = canUseDemoSession();
      const restored = restoreRealSession(configuration);
      const identity = allowed ? demoIdentity(readDemoRole()) : restored.identity;
      // Si el efecto se repite, la sesión vencida ya se retiró del almacenamiento.
      const endReason = identity ? null : restored.endReason ?? (snapshot.configuration === configuration ? snapshot.endReason : null);
      replaceSession(identity, allowed, configuration, { endReason, restored: identity?.source === "real" });
    },
    signIn(credentials: LoginRequest, options: RequestOptions = {}) {
      cancelAuthRequest();
      return withAuthRequest(options, async (request) => {
        const result = await login(credentials, request);
        request.signal.throwIfAborted();
        if (result.kind === "first-access") {
          replaceSession(null, false, snapshot.configuration, { pending: result });
        } else {
          activate(result);
        }
        return result.kind;
      });
    },
    async completeFirstAccess(password: string, options: RequestOptions = {}) {
      checkExpiration();
      const pending = firstAccess;
      if (!pending || authRequest) throw new ApiError("El primer acceso no está disponible para iniciar otro cambio.", { status: 409, code: "PRIMER_ACCESO_NO_DISPONIBLE" });
      return withAuthRequest(options, async (request) => {
        try {
          const result = await changeFirstAccessPassword({ ticket_primer_acceso: pending.ticket, clave_nueva: password }, request);
          request.signal.throwIfAborted();
          if (result.usuario.id_usuario !== pending.usuario.id_usuario || result.usuario.rol !== pending.usuario.rol) {
            throw new ApiError("No se pudo confirmar la sesión de primer acceso.", { status: 200, code: "RESPUESTA_AUTH_INVALIDA" });
          }
          activate(result);
        } catch (error) {
          if (firstAccess === pending) {
            const status = error instanceof ApiError ? error.status : 0;
            if (status !== 400 && status !== 422) {
              const endReason = status === 401 ? "first-access-expired" : status === 403 ? "first-access-denied" : "first-access-uncertain";
              replaceSession(null, false, snapshot.configuration, { endReason });
            }
          }
          throw error;
        }
      });
    },
    logout() {
      cancelAuthRequest();
      replaceSession(null, snapshot.demoAllowed, snapshot.configuration, { endReason: "logout" });
    },
    invalidate,
    verify,
    setDemoRole(role: SessionRole) {
      if (
        !isSessionRole(role) || !canUseDemoSession() ||
        snapshot.session?.source !== "demo" || snapshot.session.rol === role
      ) return;

      try {
        window.sessionStorage.setItem(DEMO_PROFILE_STORAGE_KEY, role);
      } catch {
        // La selección actual sigue siendo válida, aunque no pueda recordarse.
      }
      replaceSession(demoIdentity(role), true, snapshot.configuration);
    },
    dispose() {
      cancelAuthRequest();
      firstAccess = null;
      verificationRequest?.controller.abort();
      verificationRequest = null;
      if (expirationTimer !== null) clearTimeout(expirationTimer);
      controller?.abort();
    },
  };
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const [store] = useState(createSessionStore);
  const state = useSyncExternalStore(store.subscribe, store.getSnapshot, store.getServerSnapshot);
  const configuration = `${env.apiMode}:${env.apiBaseUrl}`;
  const snapshot = state.configuration === configuration ? state : INITIAL_SNAPSHOT;

  useEffect(() => {
    store.initialize(configuration);
    const unsubscribe = subscribeSessionInvalidation(store.invalidate);
    const verifyVisibleSession = () => {
      if (document.visibilityState !== "hidden") store.verify(window.location.pathname);
    };
    const verifyRestoredPage = (event: PageTransitionEvent) => {
      if (event.persisted) verifyVisibleSession();
    };
    window.addEventListener("focus", verifyVisibleSession);
    window.addEventListener("pageshow", verifyRestoredPage);
    document.addEventListener("visibilitychange", verifyVisibleSession);
    return () => {
      unsubscribe();
      window.removeEventListener("focus", verifyVisibleSession);
      window.removeEventListener("pageshow", verifyRestoredPage);
      document.removeEventListener("visibilitychange", verifyVisibleSession);
      store.dispose();
    };
  }, [configuration, store]);

  useEffect(() => { store.verify(pathname); }, [configuration, pathname, store]);

  const { status, demoAllowed, endReason, verification } = snapshot;
  const session = status === "available" ? snapshot.session : null;
  const value = useMemo<SessionContextValue>(() => ({
    status,
    session,
    usuario: session?.usuario ?? null,
    rol: session?.rol ?? null,
    source: session?.source ?? null,
    accessToken: session?.accessToken ?? null,
    demoAllowed,
    endReason,
    signIn: store.signIn,
    logout: store.logout,
    setDemoRole: store.setDemoRole,
  }), [session, status, demoAllowed, endReason, store]);

  const flow = useMemo<SessionFlow>(() => ({ verification, verify: store.verify, completeFirstAccess: store.completeFirstAccess }), [verification, store]);

  return (
    <SessionContext.Provider value={value}>
      <SessionFlowContext.Provider value={flow}>{children}</SessionFlowContext.Provider>
    </SessionContext.Provider>
  );
}
