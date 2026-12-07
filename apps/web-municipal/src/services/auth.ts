import { env } from "../config/env";
import type { components } from "../types/api.generated";
import { isSessionUser, type SessionUser } from "../types/session";
import { ApiError, apiRequest, type AuthenticatedRequestOptions, type RequestOptions } from "./api";
import { DEMO_TOKEN_PREFIX } from "./transport";

export type LoginRequest = components["schemas"]["LoginRequest"];
export type LoginResponse = components["schemas"]["LoginResponse"];
type FirstAccessRequest = components["schemas"]["PrimerAccesoRequest"];

export type LoginErrorKind = "credentials" | "locked" | "mfa-required" | "mfa-invalid" | "validation" | "unavailable" | "invalid-response";

export class LoginError extends ApiError {
  constructor(readonly kind: LoginErrorKind, message: string, options: { status: number; code: string }) {
    super(message, options);
    this.name = "LoginError";
  }
}

export type AuthenticatedLogin = {
  kind: "ordinary";
  accessToken: string;
  expiresIn: number;
  usuario: SessionUser;
};

export type FirstAccessLogin = {
  kind: "first-access";
  accessToken: null;
  ticket: string;
  expiresAt: number;
  usuario: SessionUser;
};

type LoginResult = AuthenticatedLogin | FirstAccessLogin;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function invalidResponse(): never {
  throw new LoginError("invalid-response", "El servicio no entregó una autenticación completa y válida. Intenta nuevamente.", {
    status: 200,
    code: "RESPUESTA_AUTH_INVALIDA",
  });
}

function sessionUser(value: unknown): SessionUser | null {
  if (!isRecord(value)) return null;
  const { id_usuario, correo, rol, activo, fecha_creacion = null } = value;
  const user = { id_usuario, correo, rol, activo, fecha_creacion };
  return isSessionUser(user) ? user : null;
}

function ticketExpiration(ticket: string): number {
  // Solo para el plazo de esta pantalla; la API valida el ticket y su firma.
  try {
    const [, encoded] = ticket.split(".");
    const claims: unknown = JSON.parse(atob(encoded.replaceAll("-", "+").replaceAll("_", "/")));
    if (isRecord(claims) && claims.tipo === "primer_acceso" && typeof claims.exp === "number" &&
        Number.isSafeInteger(claims.exp) && Number.isSafeInteger(claims.exp * 1000) && claims.exp > 0) return claims.exp * 1000;
  } catch {
    // El ticket no se muestra ni se incluye en el error.
  }
  return invalidResponse();
}

function parseLogin(value: unknown): LoginResult {
  if (!isRecord(value)) return invalidResponse();
  if (value.mfa_requerido === true) {
    throw new LoginError("mfa-required", "Se requiere un segundo factor. Ingresa tu código de verificación de seis dígitos para continuar.", {
      status: 401,
      code: "MFA_REQUERIDO",
    });
  }
  const usuario = sessionUser(value.usuario);
  if (
    (value.mfa_requerido !== undefined && value.mfa_requerido !== false) ||
    typeof value.token_type !== "string" || value.token_type.toLowerCase() !== "bearer" ||
    !usuario?.activo
  ) return invalidResponse();

  if (value.requiere_cambio_clave === true) {
    const ticket = value.ticket_primer_acceso;
    if (value.access_token != null || value.expires_in != null ||
        typeof ticket !== "string" || !/^[\w-]+\.[\w-]+\.[\w-]+$/.test(ticket)) return invalidResponse();
    return { kind: "first-access", accessToken: null, ticket, expiresAt: ticketExpiration(ticket), usuario };
  }

  if (
    (value.requiere_cambio_clave !== undefined && value.requiere_cambio_clave !== false) || value.ticket_primer_acceso != null ||
    (isRecord(value.usuario) && value.usuario.requiere_cambio_clave === true) ||
    typeof value.access_token !== "string" || !value.access_token || /[^\u0021-\u007e]/.test(value.access_token) ||
    value.access_token.startsWith(DEMO_TOKEN_PREFIX) ||
    !Number.isSafeInteger(value.expires_in) || typeof value.expires_in !== "number" || value.expires_in <= 0 ||
    !Number.isSafeInteger(Date.now() + value.expires_in * 1000)
  ) return invalidResponse();

  return {
    kind: "ordinary",
    accessToken: value.access_token,
    expiresIn: value.expires_in,
    usuario,
  };
}

function loginError(error: ApiError): LoginError {
  const text = `${error.code} ${error.message}`.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  if (error.status === 401 && /mfa|segundo factor/.test(text)) {
    if (/requerid|required|necesari/.test(text)) {
      return new LoginError("mfa-required", "Se requiere un segundo factor. Ingresa tu código de verificación de seis dígitos para continuar.", error);
    }
    if (/invalid|incorrect|expirad|vencid/.test(text)) {
      return new LoginError("mfa-invalid", "El código de verificación es incorrecto o expiró. Ingresa un código vigente.", error);
    }
  }
  if ([403, 423, 429].includes(error.status)) {
    return new LoginError("locked", "La cuenta está bloqueada temporalmente por los intentos de acceso. Intenta más tarde.", error);
  }
  if (error.status === 401) {
    return new LoginError("credentials", "El correo o la contraseña son incorrectos.", error);
  }
  if (error.status === 422 && error.validationIssues.some((issue) => issue.path.includes("codigo_mfa"))) {
    return new LoginError("mfa-invalid", "El código de verificación debe contener seis dígitos.", error);
  }
  if (error.status === 400 || error.status === 422) {
    return new LoginError("validation", "Revisa el correo, la contraseña y el código de verificación si fue solicitado.", error);
  }
  return new LoginError("unavailable", error.message, error);
}

export async function login(
  credentials: LoginRequest,
  options: RequestOptions = {},
): Promise<LoginResult> {
  if (env.apiMode === "mock") {
    throw new LoginError("unavailable", "El inicio de sesión con credenciales requiere una conexión API.", { status: 0, code: "LOGIN_NO_DISPONIBLE_EN_MOCK" });
  }
  try {
    return parseLogin(await apiRequest<unknown>("/api/v1/auth/login", {
      method: "POST",
      body: credentials,
      signal: options.signal,
      timeoutMs: options.timeoutMs,
    }));
  } catch (error) {
    if (error instanceof LoginError) throw error;
    if (error instanceof ApiError) throw loginError(error);
    throw new LoginError("unavailable", "No fue posible iniciar sesión. Intenta nuevamente.", { status: 0, code: "ERROR_LOGIN" });
  }
}

export async function changeFirstAccessPassword(body: FirstAccessRequest, options: RequestOptions): Promise<AuthenticatedLogin> {
  const result = parseLogin(await apiRequest<unknown>("/api/v1/auth/primer-acceso", { ...options, method: "POST", body }));
  if (result.kind !== "ordinary") return invalidResponse();
  return result;
}

export async function getCurrentUser(options: AuthenticatedRequestOptions) {
  const profile = await apiRequest<unknown>("/api/v1/auth/me", { ...options, auth: "required" });
  const usuario = sessionUser(profile);
  if (!usuario || !isRecord(profile) || typeof profile.requiere_cambio_clave !== "boolean" ||
      typeof profile.total_fichas !== "number" || !Number.isSafeInteger(profile.total_fichas) || profile.total_fichas < 0) {
    throw new ApiError("El servicio no entregó un perfil municipal válido.", { status: 200, code: "PERFIL_INVALIDO" });
  }
  return { usuario, requiereCambioClave: profile.requiere_cambio_clave };
}
