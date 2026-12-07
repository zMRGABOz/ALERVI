"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { firstAccessDestination, loginHref } from "../../config/routes";
import { useSession, useSessionFlow } from "../../hooks/useSession";
import { ApiError } from "../../services/api";
import { AccessShell } from "./AccessShell";
import { SessionVerificationNotice } from "./SessionVerificationNotice";

const MIN_LENGTH = 8;
type FormIssue = { field: "password" | "confirmation"; message: string };

export function FirstAccessForm({ returnTo }: { returnTo: string }) {
  const router = useRouter();
  const { status, rol, logout } = useSession();
  const { completeFirstAccess } = useSessionFlow();
  const id = useId();
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [issue, setIssue] = useState<FormIssue | null>(null);
  const [pending, setPending] = useState(false);
  const requestRef = useRef<AbortController | null>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const confirmationRef = useRef<HTMLInputElement>(null);

  useEffect(() => () => requestRef.current?.abort(), []);
  useEffect(() => {
    if (status === "first-access") passwordRef.current?.focus();
    else if (status === "anonymous") router.replace(loginHref(returnTo));
    else if (rol) router.replace(firstAccessDestination(returnTo, rol));
  }, [status, rol, returnTo, router]);
  useEffect(() => {
    if (issue) (issue.field === "password" ? passwordRef : confirmationRef).current?.focus();
  }, [issue]);

  function clearFields() {
    setPassword("");
    setConfirmation("");
    setIssue(null);
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (requestRef.current || status !== "first-access") return;
    if ([...password].length < MIN_LENGTH) {
      setIssue({ field: "password", message: "Escribe una contraseña de al menos 8 caracteres." });
      return;
    }
    if (password !== confirmation) {
      setIssue({ field: "confirmation", message: "Las contraseñas no coinciden. Confirma la nueva contraseña." });
      return;
    }

    const request = new AbortController();
    requestRef.current = request;
    setPending(true);
    setIssue(null);
    try {
      await completeFirstAccess(password, { signal: request.signal });
      if (!request.signal.aborted) clearFields();
    } catch (error) {
      if (request.signal.aborted) return;
      clearFields();
      if (error instanceof ApiError && (error.status === 400 || error.status === 422)) {
        setIssue({ field: "password", message: "Usa una contraseña distinta de la temporal, de al menos 8 caracteres." });
      }
      // Los demás resultados cierran el ticket y se explican en el ingreso.
    } finally {
      requestRef.current = null;
      if (!request.signal.aborted) setPending(false);
    }
  }

  return (
    <AccessShell title="Cambia tu contraseña temporal" titleId={`${id}-title`}>
      {status === "first-access" ? (
        <div className="login-session">
          <p id={`${id}-help`}>Para entrar al espacio municipal, elige una contraseña distinta de la temporal, con al menos 8 caracteres.</p>
          <form className="login-form" onSubmit={handleSubmit} aria-busy={pending} noValidate>
            {issue && <p id={`${id}-error`} className="login-message" role="alert">{issue.message}</p>}
            <div className="login-field">
              <label htmlFor={`${id}-password`}>Nueva contraseña</label>
              <input ref={passwordRef} id={`${id}-password`} type="password" autoComplete="new-password" value={password}
                readOnly={pending} minLength={MIN_LENGTH} required aria-invalid={issue?.field === "password"}
                aria-describedby={`${id}-help${issue?.field === "password" ? ` ${id}-error` : ""}`}
                onChange={(event) => { setPassword(event.target.value); setIssue(null); }} />
            </div>
            <div className="login-field">
              <label htmlFor={`${id}-confirmation`}>Confirma la nueva contraseña</label>
              <input ref={confirmationRef} id={`${id}-confirmation`} type="password" autoComplete="new-password" value={confirmation}
                readOnly={pending} required aria-invalid={issue?.field === "confirmation"}
                aria-describedby={issue?.field === "confirmation" ? `${id}-error` : undefined}
                onChange={(event) => { setConfirmation(event.target.value); setIssue(null); }} />
            </div>
            <button type="submit" className="button-primary" disabled={pending}>{pending ? "Guardando contraseña…" : "Cambiar contraseña y continuar"}</button>
            <button type="button" className="button-secondary" disabled={pending} onClick={() => { clearFields(); logout(); }}>Salir del primer acceso</button>
          </form>
        </div>
      ) : status === "initializing" ? <SessionVerificationNotice /> : <p role="status">Continuando al acceso municipal…</p>}
    </AccessShell>
  );
}
