import type { components, operations } from "../types/api.generated";
import type { Session } from "../types/session";
import { ApiError, apiRequest, type AuthenticatedRequestOptions } from "./api";
import { invalidateQueryGroup, queryKey, readCachedQuery } from "./query-cache";

type Schema = components["schemas"];
type ListFilters = NonNullable<operations["listUsuarios"]["parameters"]["query"]>;
export type InspectorPageQuery = Required<Pick<ListFilters, "activo" | "offset" | "limit">>;
export type InspectorAccount = Pick<Schema["UsuarioResponse"],
  "id_usuario" | "correo" | "activo" | "requiere_cambio_clave" | "total_fichas"> & { rol: "inspector" };
export type InspectorPage = { total: number; usuarios: InspectorAccount[] };
export type ProvisionedInspector = { account: InspectorAccount; temporaryPassword: string | null };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}

function invalidResponse(): never {
  throw new ApiError("El servicio devolvió datos de cuenta no válidos.", { status: 200, code: "DIRECTORIO_INVALIDO" });
}

function inspectorAccount(value: unknown): InspectorAccount {
  if (!isRecord(value)) return invalidResponse();
  const { id_usuario, correo, rol, activo, requiere_cambio_clave, total_fichas } = value;
  if (!isCount(id_usuario) || id_usuario === 0 || typeof correo !== "string" || !correo.trim() ||
      rol !== "inspector" || typeof activo !== "boolean" || typeof requiere_cambio_clave !== "boolean" || !isCount(total_fichas)) {
    return invalidResponse();
  }
  // Las lecturas y la caché reciben solo metadatos, aun si la respuesta incluye otros campos.
  return { id_usuario, correo, rol, activo, requiere_cambio_clave, total_fichas };
}

const DIRECTORY = "inspectors-directory";

export function inspectorPageKey(query: InspectorPageQuery) {
  return queryKey(DIRECTORY, query);
}

export function refreshInspectorDirectory(session: Session) {
  invalidateQueryGroup(DIRECTORY, session);
}

async function readInspectorPage(query: InspectorPageQuery, options: AuthenticatedRequestOptions): Promise<InspectorPage> {
  const response = await apiRequest<unknown>("/api/v1/usuarios", {
    ...options, auth: "required", query: { rol: "inspector", ...query },
  });
  if (!isRecord(response) || !isCount(response.total) || !Array.isArray(response.usuarios)) return invalidResponse();
  const usuarios = response.usuarios.map(inspectorAccount);
  if (usuarios.some((account) => account.activo !== query.activo)) return invalidResponse();
  return { total: response.total, usuarios };
}

export function listInspectors(query: InspectorPageQuery, options: AuthenticatedRequestOptions) {
  return readCachedQuery(inspectorPageKey(query), options, (signal) => readInspectorPage(query, { ...options, signal }));
}

export async function getInspector(id: number, options: AuthenticatedRequestOptions): Promise<InspectorAccount> {
  const account = inspectorAccount(await apiRequest<unknown>(`/api/v1/usuarios/${id}`, { ...options, auth: "required" }));
  return account.id_usuario === id ? account : invalidResponse();
}

export async function findInspectorByEmail(correo: string, options: AuthenticatedRequestOptions) {
  // El contrato no permite buscar por correo. Reconciliamos con lecturas frescas en ambos estados.
  const limit = 100;
  for (const activo of [true, false]) {
    for (let offset = 0; ; offset += limit) {
      const page = await readInspectorPage({ activo, limit, offset }, options);
      const account = page.usuarios.find((user) => user.correo === correo);
      if (account) return account;
      if (offset + limit >= page.total) break;
    }
  }
  return null;
}

export async function createInspector(correo: string, options: AuthenticatedRequestOptions): Promise<ProvisionedInspector> {
  const body = { correo, rol: "inspector" } satisfies Pick<Schema["UsuarioCreateRequest"], "correo" | "rol">;
  const response = await apiRequest<unknown>("/api/v1/usuarios", { ...options, method: "POST", auth: "required", body });
  const account = inspectorAccount(response);
  if (account.correo !== correo || !account.activo) return invalidResponse();
  const temporaryPassword = isRecord(response) && account.requiere_cambio_clave &&
    typeof response.clave_temporal === "string" && response.clave_temporal.trim() ? response.clave_temporal : null;
  return { account, temporaryPassword };
}

export async function deactivateInspector(id: number, options: AuthenticatedRequestOptions): Promise<InspectorAccount> {
  const body = { activo: false } satisfies Pick<Schema["UsuarioUpdateRequest"], "activo">;
  const account = inspectorAccount(await apiRequest<unknown>(`/api/v1/usuarios/${id}`, { ...options, method: "PATCH", auth: "required", body }));
  return account.id_usuario === id && !account.activo ? account : invalidResponse();
}
