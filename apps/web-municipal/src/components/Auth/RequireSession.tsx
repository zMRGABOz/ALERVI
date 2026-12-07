"use client";

import { Fragment, useEffect, useRef, type ReactNode } from "react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { canUseDemoSession } from "../../config/demo-session";
import { firstAccessHref, loginHref } from "../../config/routes";
import { useSession, useSessionFlow } from "../../hooks/useSession";
import type { SessionRole } from "../../types/session";
import { QueryState } from "../UI/QueryState";
import { SessionVerificationNotice } from "./SessionVerificationNotice";

const MUNICIPAL_ROLES: readonly SessionRole[] = ["inspector", "administrador"];

export function RequireSession({
  children,
  roles = MUNICIPAL_ROLES,
}: {
  children: ReactNode;
  roles?: readonly SessionRole[];
}) {
  const { status, session, demoAllowed } = useSession();
  const { verification } = useSessionFlow();
  const router = useRouter();
  const pathname = usePathname();
  const search = useSearchParams();
  const returnTo = `${pathname}${search.size ? `?${search}` : ""}`;
  const destination = status === "first-access" ? firstAccessHref(returnTo) : loginHref(returnTo);
  const previousStatus = useRef(status);

  useEffect(() => {
    if (previousStatus.current === "available" && status === "anonymous") {
      document.getElementById("contenido-principal")?.focus();
    }
    previousStatus.current = status;
  }, [status]);

  useEffect(() => {
    if (status === "first-access" || (status === "anonymous" && !demoAllowed)) router.replace(destination);
  }, [status, demoAllowed, destination, router]);

  if (status === "initializing") return <SessionVerificationNotice />;

  if (status === "first-access") {
    return <QueryState state="loading" title="Primer acceso obligatorio" description="Cambia tu contraseña temporal para acceder al espacio municipal." />;
  }

  if (!session || (session.source === "demo" && !canUseDemoSession())) {
    return (
      <>
        <QueryState
          state="empty"
          icon="user"
          title={demoAllowed ? "Sesión local cerrada" : "Inicia sesión para continuar"}
          description={demoAllowed
            ? "Recarga esta página para restablecer la sesión de demostración local."
            : "Se requiere una sesión municipal válida para consultar esta pantalla."}
        />
        {!demoAllowed && <Link href={destination} className="button-primary">Iniciar sesión</Link>}
      </>
    );
  }

  // No se montan consultas privadas hasta verificar la sesión en la ruta nueva.
  // Durante un chequeo al foco se conserva la vista ya autorizada; un error la desmonta.
  if (session.source === "real" && (verification.pathname !== pathname ||
      verification.status === "error" || !verification.verifiedBefore)) return <SessionVerificationNotice />;

  if (!roles.includes(session.rol)) {
    return <QueryState state="error" title="Acceso restringido" description="Tu perfil no tiene permiso para acceder a esta vista." />;
  }

  // Un perfil u origen diferente desmonta los datos privados de la sesión anterior.
  return <Fragment key={`${session.source}:${session.revision}`}>{children}</Fragment>;
}
