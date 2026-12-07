"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { deactivateInspector, getInspector, type InspectorAccount } from "../../services/usuarios";
import type { RealSession } from "../../types/session";
import { InspectorDialog } from "./InspectorDialog";
import styles from "./inspectores.module.css";

export function BajaInspector({ account, session, onDismiss, onInactive }: {
  account: InspectorAccount;
  session: RealSession;
  onDismiss: () => void;
  onInactive: () => void;
}) {
  const request = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState<"patch" | "read" | null>(null);
  const [issue, setIssue] = useState<{ text: string; recheck?: boolean; denied?: boolean } | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function check(signal: AbortSignal) {
    setBusy("read");
    try {
      const reread = await getInspector(account.id_usuario, { session, signal });
      if (signal.aborted) return;
      if (!reread.activo) onInactive();
      else setIssue({ text: "La cuenta sigue activa. Revisa el estado antes de confirmar otra vez." });
    } catch (error) {
      if (signal.aborted) return;
      const denied = error instanceof ApiError && error.status === 403;
      setIssue({ text: denied ? "Tu sesión no tiene permiso para consultar esta cuenta." :
        "No se pudo comprobar si la cuenta quedó dada de baja. Vuelve a consultar su estado.", denied, recheck: !denied });
    }
  }

  async function submit() {
    if (request.current || issue?.denied || session.signal.aborted) return;
    const controller = new AbortController();
    request.current = controller;
    const signal = AbortSignal.any([controller.signal, session.signal]);
    const checkOnly = issue?.recheck;
    setIssue(null);
    try {
      if (checkOnly) return await check(signal);
      setBusy("patch");
      await deactivateInspector(account.id_usuario, { session, signal });
      if (!signal.aborted) onInactive();
    } catch (error) {
      if (signal.aborted) return;
      if (error instanceof ApiError && error.status === 403) {
        setIssue({ text: "Tu sesión no tiene permiso para eliminar esta cuenta.", denied: true });
      } else if (error instanceof ApiError && error.status === 404) {
        setIssue({ text: "La cuenta ya no está disponible en el servicio.", denied: true });
      } else {
        await check(signal);
      }
    } finally {
      request.current = null;
      if (!signal.aborted) setBusy(null);
    }
  }

  return <InspectorDialog title="Eliminar cuenta" description="Se revocará el acceso. Sus fichas y su autoría se conservarán."
    busy={busy !== null} onDismiss={onDismiss}>
    <p>Correo institucional: <strong className={styles.email} translate="no">{account.correo}</strong></p>
    {issue && <p className="login-message" role="alert">{issue.text}</p>}
    {busy && <p role="status">{busy === "patch" ? "Revocando el acceso…" : "Comprobando el estado de la cuenta…"}</p>}
    <div className={styles.actions}>
      <button type="button" data-initial-focus className="button-secondary" aria-disabled={busy !== null} onClick={() => { if (!busy) onDismiss(); }}>Cancelar</button>
      <button type="button" className={`button-primary ${styles.danger}`} aria-disabled={busy !== null || !!issue?.denied} onClick={() => void submit()}>
        {busy === "patch" ? "Eliminando cuenta…" : issue?.recheck || busy === "read" ? "Comprobar estado" : "Eliminar cuenta"}
      </button>
    </div>
  </InspectorDialog>;
}
