"use client";

import { usePathname } from "next/navigation";
import { useSession, useSessionFlow } from "../../hooks/useSession";
import { QueryState } from "../UI/QueryState";

export function SessionVerificationNotice() {
  const pathname = usePathname();
  const { logout } = useSession();
  const { verification, verify } = useSessionFlow();

  if (verification.pathname === pathname && verification.status === "error") {
    return (
      <div className="login-session">
        <QueryState state="error" title="No se pudo verificar la sesión" description={verification.message} onRetry={() => verify(pathname)} />
        <button type="button" className="button-secondary" onClick={logout}>Cerrar sesión</button>
      </div>
    );
  }

  return <QueryState state="loading" title="Verificando sesión" description="Comprobando el acceso municipal." />;
}
