"use client";

import { useContext } from "react";
import { SessionContext, SessionFlowContext } from "../components/Auth/SessionProvider";

export function useSession() {
  const context = useContext(SessionContext);
  if (!context) throw new Error("useSession debe usarse dentro de SessionProvider.");
  return context;
}

export function useSessionFlow() {
  const context = useContext(SessionFlowContext);
  if (!context) throw new Error("useSessionFlow debe usarse dentro de SessionProvider.");
  return context;
}
