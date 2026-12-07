"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { env } from "../../config/env";
import { firstAccessHref, routes } from "../../config/routes";
import { useSession } from "../../hooks/useSession";
import { LoginError } from "../../services/auth";
import { sessionRoleLabels } from "../../types/session";
import { AccessShell } from "./AccessShell";
import { SessionVerificationNotice } from "./SessionVerificationNotice";

const endReasonMessage = {
  expired: "Tu sesión expiró. Inicia sesión nuevamente para continuar.",
  logout: "Has cerrado la sesión municipal.",
  "first-access-expired": "Tu primer acceso expiró o dejó de ser válido. Vuelve a iniciar sesión para continuar.",
  "first-access-denied": "La cuenta ya no tiene permiso para completar el primer acceso.",
  "first-access-uncertain": "No pudimos confirmar el cambio de contraseña. Intenta iniciar sesión con la nueva. Si el cambio no se aplicó, vuelve a ingresar con la temporal.",
};

export function LoginForm({ returnTo }: { returnTo: string }) {
  const router = useRouter();
  const { status, session, signIn, endReason } = useSession();
  const id = useId();
  const [correo, setCorreo] = useState("");
  const [password, setPassword] = useState("");
  const [codigoMfa, setCodigoMfa] = useState("");
  const [mfaRequested, setMfaRequested] = useState(false);
  const [pending, setPending] = useState(false);
  const [issue, setIssue] = useState<LoginError | null>(null);
  const requestRef = useRef<AbortController | null>(null);
  const emailRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);
  const mfaRef = useRef<HTMLInputElement>(null);
  const issueRef = useRef<HTMLDivElement>(null);

  useEffect(() => () => requestRef.current?.abort(), []);
  useEffect(() => {
    if (status === "anonymous" && env.apiMode !== "mock") emailRef.current?.focus();
  }, [status]);
  useEffect(() => {
    if (status === "first-access") router.replace(firstAccessHref(returnTo));
  }, [status, returnTo, router]);
  useEffect(() => {
    if (!issue) return;
    if (issue.kind === "mfa-required" || issue.kind === "mfa-invalid") mfaRef.current?.focus();
    else if (issue.kind === "credentials") passwordRef.current?.focus();
    else issueRef.current?.focus();
  }, [issue]);

  function changeCredentials() {
    setIssue(null);
    setMfaRequested(false);
    setCodigoMfa("");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (requestRef.current) return;
    const controller = new AbortController();
    requestRef.current = controller;
    setPending(true);
    setIssue(null);
    try {
      const result = await signIn({ correo: correo.trim(), password, ...(mfaRequested ? { codigo_mfa: codigoMfa } : {}) }, { signal: controller.signal });
      if (controller.signal.aborted) return;
      setPassword("");
      setCodigoMfa("");
      if (result === "ordinary") router.replace(returnTo);
    } catch (error) {
      if (controller.signal.aborted) return;
      const problem = error instanceof LoginError ? error : new LoginError("unavailable", "No fue posible iniciar sesión. Intenta nuevamente.", { status: 0, code: "ERROR_LOGIN" });
      if (problem.kind === "mfa-required" || problem.kind === "mfa-invalid") {
        setMfaRequested(true);
        setCodigoMfa("");
      }
      if (problem.kind === "credentials") setPassword("");
      setIssue(problem);
    } finally {
      if (requestRef.current === controller) requestRef.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return (
    <AccessShell title="Acceso municipal" titleId={`${id}-title`} description="Ingresa con tu correo institucional y tu contraseña.">
      {status === "initializing" ? <SessionVerificationNotice />
        : status === "first-access" ? <p role="status">Abriendo el cambio obligatorio de contraseña…</p>
        : session ? <div className="login-session">
          <p role="status">Sesión {session.source === "demo" ? "local de demostración" : "iniciada"} · {sessionRoleLabels[session.rol]}</p>
          <Link href={returnTo} className="button-primary">Continuar al espacio municipal <span aria-hidden="true">→</span></Link>
        </div>
        : env.apiMode === "mock" ? <div className="login-session">
          <p role="status">Inicio de sesión no disponible en modo mock.</p>
          <Link href={routes.map} className="button-secondary">Ir al mapa público</Link>
        </div>
        : <>
          {endReason && <p className="login-session-notice" role="status">{endReasonMessage[endReason]}</p>}
          <form className="login-form" onSubmit={handleSubmit} aria-busy={pending}>
            {issue && <div ref={issueRef} id={`${id}-error`} role="alert" tabIndex={-1} className={`login-message${issue.kind === "mfa-required" ? " login-message--information" : ""}`}>{issue.message}</div>}
            <div className="login-field">
              <label htmlFor={`${id}-email`}>Correo institucional</label>
              <input ref={emailRef} id={`${id}-email`} name="correo" type="email" autoComplete="username" autoCapitalize="none" spellCheck={false} required disabled={pending} value={correo} aria-invalid={issue?.kind === "credentials"} aria-describedby={issue?.kind === "credentials" ? `${id}-error` : undefined} onChange={(event) => { setCorreo(event.target.value); changeCredentials(); }} />
            </div>
            <div className="login-field">
              <label htmlFor={`${id}-password`}>Contraseña</label>
              <input ref={passwordRef} id={`${id}-password`} name="password" type="password" autoComplete="current-password" required disabled={pending} value={password} aria-invalid={issue?.kind === "credentials"} aria-describedby={issue?.kind === "credentials" ? `${id}-error` : undefined} onChange={(event) => { setPassword(event.target.value); changeCredentials(); }} />
            </div>
            {mfaRequested && <div className="login-field">
              <label htmlFor={`${id}-mfa`}>Código de verificación MFA</label>
              <input ref={mfaRef} id={`${id}-mfa`} name="codigo_mfa" type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" minLength={6} maxLength={6} required disabled={pending} value={codigoMfa} aria-invalid={issue?.kind === "mfa-invalid"} aria-describedby={issue?.kind === "mfa-required" || issue?.kind === "mfa-invalid" ? `${id}-error` : undefined} onChange={(event) => setCodigoMfa(event.target.value)} />
            </div>}
            <button type="submit" className="button-primary" disabled={pending}>{pending ? "Verificando acceso…" : mfaRequested ? "Verificar código e ingresar" : "Iniciar sesión"}</button>
          </form>
        </>}
    </AccessShell>
  );
}
