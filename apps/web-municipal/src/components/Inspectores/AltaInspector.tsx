"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { flushSync } from "react-dom";
import { ApiError } from "../../services/api";
import { createInspector, findInspectorByEmail, type ProvisionedInspector } from "../../services/usuarios";
import type { RealSession } from "../../types/session";
import { InspectorDialog } from "./InspectorDialog";
import styles from "./inspectores.module.css";

type Attempt = { correo: string; conflict: boolean };
type Flow =
  | { kind: "draft"; error?: string; notice?: string }
  | { kind: "saving" | "checking" }
  | { kind: "unverified"; attempt: Attempt; error: string }
  | { kind: "created"; result: ProvisionedInspector }
  | { kind: "resolved"; notice: string };

type CreateProps = {
  session: RealSession;
  onDirectoryChange: (notice?: string) => void;
};

function CreateDialog({ session, onDirectoryChange, pendingCheck, onPendingCheck, onDismiss }: CreateProps & {
  pendingCheck: Attempt | null;
  onPendingCheck: (attempt: Attempt | null) => void;
  onDismiss: () => void;
}) {
  const id = useId();
  const [correo, setCorreo] = useState(pendingCheck?.correo ?? "");
  const [flow, setFlow] = useState<Flow>(pendingCheck
    ? { kind: "unverified", attempt: pendingCheck, error: "Comprueba el estado de esta cuenta antes de volver a enviar el alta." }
    : { kind: "draft" });
  const [clipboard, setClipboard] = useState<"idle" | "copied" | "failed">("idle");
  const request = useRef<AbortController | null>(null);
  const email = useRef<HTMLInputElement>(null);
  const checking = useRef<HTMLButtonElement>(null);
  const resultAction = useRef<HTMLButtonElement>(null);
  const busy = flow.kind === "saving" || flow.kind === "checking";

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (flow.kind === "draft" && (flow.error || flow.notice)) email.current?.focus();
    if (flow.kind === "checking") checking.current?.focus();
    if (flow.kind === "created" || flow.kind === "resolved" || flow.kind === "unverified") resultAction.current?.focus();
  }, [flow]);

  async function run(action: (signal: AbortSignal) => Promise<void>) {
    if (request.current || session.signal.aborted) return;
    const next = new AbortController();
    request.current = next;
    try {
      await action(AbortSignal.any([next.signal, session.signal]));
    } finally {
      request.current = null;
    }
  }

  async function reconcile(attempt: Attempt, signal: AbortSignal) {
    setFlow({ kind: "checking" });
    try {
      const account = await findInspectorByEmail(attempt.correo, { session, signal });
      if (signal.aborted) return;
      onPendingCheck(null);
      if (account) {
        const status = account.activo ? "Activos" : "Dados de baja";
        setFlow({ kind: "resolved", notice: attempt.conflict
          ? `Ya existe una cuenta con ese correo en «${status}». No se generó otra contraseña temporal.`
          : `Encontramos la cuenta en «${status}». La contraseña temporal solo se entrega en la respuesta del alta y no puede recuperarse desde el directorio.` });
        onDirectoryChange();
      } else if (attempt.conflict) {
        setFlow({ kind: "resolved", notice: "El servicio rechazó el alta por un conflicto. No se encontró el correo entre los inspectores ni se emitió una contraseña temporal. Revisa el correo antes de continuar." });
      } else {
        setFlow({ kind: "draft", notice: "No encontramos una cuenta con ese correo. Revisa el dato antes de decidir si vuelves a enviar el alta." });
      }
    } catch (error) {
      if (signal.aborted) return;
      const reason = error instanceof ApiError && error.status === 403
        ? "Tu sesión no tiene permiso para consultar el directorio."
        : "No se pudo consultar el directorio.";
      setFlow({ kind: "unverified", attempt, error: attempt.conflict
        ? `El servicio rechazó el alta por un conflicto. ${reason}`
        : `${reason} Comprueba la cuenta antes de volver a enviar el alta.` });
    }
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (flow.kind !== "draft" || request.current) return;
    const normalized = correo.trim().toLowerCase();
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(normalized)) {
      setFlow({ kind: "draft", error: "Ingresa un correo institucional válido." });
      return;
    }
    setCorreo(normalized);
    void run(async (signal) => {
      onPendingCheck({ correo: normalized, conflict: false });
      setFlow({ kind: "saving" });
      try {
        const result = await createInspector(normalized, { session, signal });
        if (signal.aborted) return;
        onPendingCheck(null);
        setFlow({ kind: "created", result });
        onDirectoryChange(result.temporaryPassword ? `Cuenta creada: ${result.account.correo}.` :
          `Cuenta creada: ${result.account.correo}. No se recibió la contraseña temporal.`);
      } catch (error) {
        if (signal.aborted) return;
        const status = error instanceof ApiError ? error.status : 0;
        if (status === 400 || status === 422 || status === 403) {
          onPendingCheck(null);
          setFlow({ kind: "draft", error: status === 403 ? "Tu sesión no tiene permiso para dar de alta inspectores." :
            "El servicio rechazó el alta. Revisa el correo institucional." });
          return;
        }
        const attempt = { correo: normalized, conflict: status === 409 };
        onPendingCheck(attempt);
        await reconcile(attempt, signal);
      }
    });
  }

  async function copy(password: string) {
    try {
      await navigator.clipboard.writeText(password);
      setClipboard("copied");
    } catch {
      setClipboard("failed");
    }
  }

  return <InspectorDialog title={flow.kind === "created" ? "Cuenta de inspector creada" : "Dar de alta a un inspector"}
    busy={busy} onDismiss={onDismiss}>
    {(flow.kind === "draft" || flow.kind === "saving") && (
      <form className="login-form" method="post" noValidate onSubmit={submit}>
        <p>El sistema generará una contraseña temporal para el primer ingreso del titular.</p>
        {flow.kind === "draft" && flow.notice && <p role="status" className={styles.notice}>{flow.notice}</p>}
        <div className="login-field">
          <label htmlFor={`${id}-email`}>Correo institucional</label>
          <input id={`${id}-email`} name="correo" ref={email} type="email" autoComplete="off" autoCapitalize="none" spellCheck={false} required
            data-initial-focus readOnly={busy} value={correo} aria-invalid={flow.kind === "draft" && !!flow.error}
            aria-describedby={flow.kind === "draft" && flow.error ? `${id}-error` : undefined}
            onChange={(event) => { setCorreo(event.target.value); setFlow({ kind: "draft" }); }} />
          {flow.kind === "draft" && flow.error && <p role="alert" className="login-message" id={`${id}-error`}>{flow.error}</p>}
        </div>
        <div className={styles.actions}>
          <button type="button" className="button-secondary" aria-disabled={busy} onClick={() => { if (!busy) onDismiss(); }}>Cancelar</button>
          <button type="submit" className="button-primary" aria-disabled={busy}>{busy ? "Creando cuenta…" : "Crear cuenta"}</button>
        </div>
      </form>
    )}
    {flow.kind === "checking" && <div className={styles.actions}>
      <button ref={checking} type="button" className="button-secondary" aria-disabled="true">Comprobando cuenta…</button>
    </div>}
    {flow.kind === "unverified" && <>
      <p>Correo: <strong className={styles.email} translate="no">{flow.attempt.correo}</strong></p>
      <p className="login-message" role="alert">{flow.error}</p>
      <div className={styles.actions}>
        <button type="button" className="button-secondary" onClick={onDismiss}>Cerrar</button>
        <button type="button" data-initial-focus ref={resultAction} className="button-primary" onClick={() => void run((signal) => reconcile(flow.attempt, signal))}>Comprobar cuenta</button>
      </div>
    </>}
    {flow.kind === "resolved" && <>
      <p role="status">{flow.notice}</p>
      <div className={styles.actions}><button ref={resultAction} type="button" className="button-secondary" onClick={onDismiss}>Cerrar</button></div>
    </>}
    {flow.kind === "created" && <>
      <p role="status">El servicio confirmó el alta.</p>
      <dl className={styles.credentials}>
        <div><dt>Correo institucional</dt><dd className={styles.email} translate="no">{flow.result.account.correo}</dd></div>
        <div><dt>Rol</dt><dd>Inspector municipal</dd></div>
        {flow.result.temporaryPassword && <div><dt>Contraseña temporal</dt><dd><code className={styles.temporary} translate="no">{flow.result.temporaryPassword}</code></dd></div>}
      </dl>
      {flow.result.temporaryPassword
        ? <p>Comparte la contraseña con el titular por un canal seguro. Al cerrar este aviso no podrás volver a verla.</p>
        : <p className="login-message" role="alert">La contraseña temporal no llegó en la respuesta y no puede recuperarse desde el directorio.</p>}
      {clipboard === "copied" && <p role="status">Contraseña temporal copiada.</p>}
      {clipboard === "failed" && <p className="login-message" role="alert">No se pudo copiar. Puedes seleccionar la contraseña y copiarla manualmente antes de cerrar.</p>}
      <div className={styles.actions}>
        {flow.result.temporaryPassword && <button ref={resultAction} type="button" className="button-primary"
          onClick={() => { if (flow.result.temporaryPassword) void copy(flow.result.temporaryPassword); }}>Copiar</button>}
        <button ref={flow.result.temporaryPassword ? undefined : resultAction} type="button" className="button-secondary" onClick={onDismiss}>Cerrar</button>
      </div>
    </>}
  </InspectorDialog>;
}

export function AltaInspector(props: CreateProps) {
  const [open, setOpen] = useState(false);
  const [pendingCheck, setPendingCheck] = useState<Attempt | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    // Evita que la vuelta desde la caché de navegación restaure la credencial del modal.
    const pageHide = () => flushSync(() => setOpen(false));
    window.addEventListener("pagehide", pageHide);
    return () => window.removeEventListener("pagehide", pageHide);
  }, [open]);

  return <>
    <button ref={trigger} type="button" className="button-primary" onClick={() => setOpen(true)}>Dar de alta a un inspector</button>
    {open && <CreateDialog {...props} pendingCheck={pendingCheck} onPendingCheck={setPendingCheck} onDismiss={() => {
      setOpen(false);
      requestAnimationFrame(() => trigger.current?.focus());
    }} />}
  </>;
}
