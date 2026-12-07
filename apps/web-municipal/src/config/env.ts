export type ApiMode = "mock" | "api-stub" | "api";

export type PublicEnv = Readonly<{
  apiMode: ApiMode;
  apiBaseUrl: string;
  cartoBasemapKey: string | null;
}>;

type PublicEnvInput = {
  NEXT_PUBLIC_API_MODE?: string;
  NEXT_PUBLIC_API_BASE_URL?: string;
  NEXT_PUBLIC_CARTO_BASEMAP_KEY?: string;
};

export function parsePublicEnv(values: PublicEnvInput): PublicEnv {
  const apiMode = values.NEXT_PUBLIC_API_MODE ?? "mock";

  if (apiMode !== "mock" && apiMode !== "api-stub" && apiMode !== "api") {
    throw new Error(
      'Configuración inválida: NEXT_PUBLIC_API_MODE debe ser "mock", "api-stub" o "api".',
    );
  }

  let apiBaseUrl: URL;

  try {
    apiBaseUrl = new URL(
      values.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000",
    );
  } catch {
    throw new Error(
      "Configuración inválida: NEXT_PUBLIC_API_BASE_URL debe ser una URL absoluta válida.",
    );
  }

  if (apiBaseUrl.protocol !== "http:" && apiBaseUrl.protocol !== "https:") {
    throw new Error(
      "Configuración inválida: NEXT_PUBLIC_API_BASE_URL debe usar HTTP o HTTPS.",
    );
  }

  if (apiBaseUrl.username || apiBaseUrl.password) {
    throw new Error(
      "Configuración inválida: NEXT_PUBLIC_API_BASE_URL no puede incluir usuario ni contraseña.",
    );
  }

  if (
    process.env.NODE_ENV === "production" && apiBaseUrl.protocol === "http:" &&
    !["localhost", "127.0.0.1", "[::1]"].includes(apiBaseUrl.hostname)
  ) {
    throw new Error(
      "Configuración inválida: NEXT_PUBLIC_API_BASE_URL debe usar HTTPS para una API remota en producción.",
    );
  }

  const cartoBasemapKey = values.NEXT_PUBLIC_CARTO_BASEMAP_KEY?.trim() || null;
  if (cartoBasemapKey && /\s/.test(cartoBasemapKey)) {
    throw new Error(
      "Configuración inválida: NEXT_PUBLIC_CARTO_BASEMAP_KEY debe ser una clave pública de mapas sin espacios.",
    );
  }

  return Object.freeze({ apiMode, apiBaseUrl: apiBaseUrl.href, cartoBasemapKey });
}

export const env = parsePublicEnv({
  NEXT_PUBLIC_API_MODE: process.env.NEXT_PUBLIC_API_MODE,
  NEXT_PUBLIC_API_BASE_URL: process.env.NEXT_PUBLIC_API_BASE_URL,
  NEXT_PUBLIC_CARTO_BASEMAP_KEY: process.env.NEXT_PUBLIC_CARTO_BASEMAP_KEY,
});
