"use client";

import { useEffect, useRef, useState } from "react";
import { ApiError } from "../../services/api";
import { checkFichaRemoval, deleteFicha, type InspectorFicha } from "../../services/inspections";
import type { RealSession } from "../../types/session";
import { InspectorDialog } from "./InspectorDialog";
import styles from "./inspectores.module.css";

type Phase = "confirm" | "deleting" | "checking" | "uncertain" | "present" | "denied";
type State = { phase: Phase; message?: string };
const countFormat = new Intl.NumberFormat("es-CL");

export function EliminarFicha({ ficha, correo, session, pending, onPendingChange, onDismiss, onRemoved, onRefresh }: {
  ficha: InspectorFicha;
  correo: string;
  session: RealSession;
  pending: boolean;
  onPendingChange: (pending: boolean) => void;
  onDismiss: () => void;
  onRemoved: (outcome: "deleted" | "missing") => void;
  onRefresh: () => void;
}) {
  const [state, setState] = useState<State>(pending ? { phase: "uncertain" } : { phase: "confirm" });
  const controller = useRef<AbortController | null>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const { phase } = state;
  const busy = phase === "deleting" || phase === "checking";
  const done = phase === "present" || phase === "denied";
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => { if (done) cancel.current?.focus(); }, [done]);

  async function submit() {
    if (controller.current || done || session.signal.aborted) return;
    const request = new AbortController();
    controller.current = request;
    const signal = AbortSignal.any([request.signal, session.signal]);
    const options = { session, signal };
    try {
      if (phase === "confirm") {
        onPendingChange(true);
        setState({ phase: "deleting" });
        try {
          await deleteFicha(ficha.id_ficha, options);
        } catch (error) {
          if (signal.aborted) return;
          if (error instanceof ApiError && error.status === 403) {
            onPendingChange(false);
            setState({ phase: "denied", message: "Tu sesión no tiene permiso para eliminar esta ficha." });
            return;
          }
          await reconcile();
          return;
        }
        if (!signal.aborted) {
          onPendingChange(false);
          onRemoved("deleted");
        }
      } else if (phase === "uncertain") await reconcile();
    } finally {
      controller.current = null;
      request.abort();
    }

    async function reconcile() {
      setState({ phase: "checking" });
      try {
        const result = await checkFichaRemoval(ficha, options);
        if (signal.aborted) return;
        onPendingChange(false);
        if (!result.present) onRemoved("missing");
        else {
          setState({ phase: "present", message: `La ficha sigue disponible. Total consultado del autor: ${countFormat.format(result.total)}. No se confirmó el borrado.` });
          onRefresh();
        }
      } catch (error) {
        if (signal.aborted) return;
        if (error instanceof ApiError && error.status === 403) {
          setState({ phase: "denied", message: "Tu sesión no tiene permiso para comprobar el estado de esta ficha." });
        } else setState({ phase: "uncertain" });
      }
    }
  }

  return <InspectorDialog title="Eliminar ficha" description="Se eliminarán esta ficha y sus fotografías asociadas. Esta acción no se puede deshacer."
    busy={busy} onDismiss={onDismiss}>
    <dl className={styles.credentials}>
      <div><dt>Ficha</dt><dd>Ficha #{ficha.id_ficha}</dd></div>
      <div><dt>Punto inspeccionado</dt><dd>Punto #{ficha.id_punto}{ficha.nombre_interseccion && ` · ${ficha.nombre_interseccion}`}</dd></div>
      <div><dt>Autor</dt><dd><span translate="no">{correo}</span> · Cuenta #{ficha.id_inspector}</dd></div>
    </dl>
    {busy && <p role="status">{phase === "deleting" ? "Eliminando ficha…" : "Comprobando la ficha y el total del autor…"}</p>}
    {phase === "uncertain" && <p className="login-message" role="alert">No se pudo confirmar el resultado. Comprueba el estado de la ficha antes de volver a intentar eliminarla.</p>}
    {state.message && <p className={phase === "denied" ? "login-message" : undefined} role={phase === "denied" ? "alert" : "status"}>{state.message}</p>}
    <div className={styles.actions}>
      <button ref={cancel} type="button" className="button-secondary" data-initial-focus aria-disabled={busy}
        onClick={() => { if (!controller.current) onDismiss(); }}>{done || phase === "uncertain" ? "Cerrar" : "Cancelar"}</button>
      {!done && <button type="button" className={phase === "uncertain" ? "button-primary" : `button-primary ${styles.danger}`} aria-disabled={busy}
        onClick={() => void submit()}>{phase === "uncertain" || phase === "checking" ? "Comprobar estado" : "Eliminar ficha"}</button>}
    </div>
  </InspectorDialog>;
}
