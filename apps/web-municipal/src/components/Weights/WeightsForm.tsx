"use client";

import { useCallback, useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useSession } from "../../hooks/useSession";
import { ApiError } from "../../services/api";
import { getWeights, sameScoringWeights, updateWeights, weightKeys, type WeightKey, type Weights, type WeightsUpdate } from "../../services/ponderaciones";
import type { Session } from "../../types/session";
import { QueryState } from "../UI/QueryState";

const labels: Record<WeightKey, string> = {
  w_severidad: "Severidad",
  w_frecuencia: "Frecuencia",
  w_tendencia: "Tendencia",
  w_contexto: "Contexto",
};
const EMPTY_DRAFT = { w_severidad: "", w_frecuencia: "", w_tendencia: "", w_contexto: "" };
const MAX_SUM_DIFFERENCE = 1e-6;
const percent = new Intl.NumberFormat("es-CL", { useGrouping: false, maximumFractionDigits: 10 });
const dateFormat = new Intl.DateTimeFormat("es-CL", { dateStyle: "medium", timeStyle: "short", timeZone: "America/Santiago" });

type Draft = Record<WeightKey, string>;
type ReadState = { status: "loading" | "ready" } | { status: "error"; error: ApiError };

function asDraft(weights: Weights): Draft {
  return {
    w_severidad: percent.format(weights.w_severidad * 100),
    w_frecuencia: percent.format(weights.w_frecuencia * 100),
    w_tendencia: percent.format(weights.w_tendencia * 100),
    w_contexto: percent.format(weights.w_contexto * 100),
  };
}

function validate(draft: Draft) {
  const errors: Partial<Record<WeightKey, string>> = {};
  const values: WeightsUpdate = { w_severidad: 0, w_frecuencia: 0, w_tendencia: 0, w_contexto: 0 };
  for (const key of weightKeys) {
    const text = draft[key].trim();
    const value = Number(text.replace(",", "."));
    if (!text) errors[key] = "Ingresa un porcentaje.";
    else if (!/^[+-]?(?:\d+(?:[,.]\d+)?|[,.]\d+)$/.test(text) || !Number.isFinite(value)) errors[key] = "Ingresa un número válido, por ejemplo, 25 o 25,5.";
    else if (value < 0 || value > 100) errors[key] = "El porcentaje debe estar entre 0 y 100.";
    else values[key] = value / 100;
  }
  const invalidField = weightKeys.find((key) => errors[key]);
  const total = invalidField ? null : weightKeys.reduce((sum, key) => sum + values[key], 0);
  const validSum = total !== null && Math.abs(total - 1) <= MAX_SUM_DIFFERENCE + Number.EPSILON;
  return { errors, invalidField, total, validSum, values };
}

function asApiError(error: unknown) {
  return error instanceof ApiError ? error : new ApiError("No se pudo completar la solicitud de ponderaciones.", { status: 0, code: "ERROR_PONDERACIONES" });
}

function errorTitle(error: ApiError, action: "leer" | "guardar") {
  if (error.status === 401) return "La sesión expiró";
  if (error.status === 403) return "Sin permiso para consultar o modificar las ponderaciones";
  if (error.status === 400 || error.status === 422) return "El servicio rechazó los porcentajes";
  if (error.code === "ERROR_RED") return "No se pudo conectar con el servicio";
  return action === "leer" ? "No se pudieron consultar las ponderaciones" : "No se pudo confirmar el guardado";
}

function WeightsEditor({ session }: { session: Session }) {
  const id = useId();
  const viewController = useRef<AbortController | null>(null);
  const submitting = useRef(false);
  const [reading, setReading] = useState<ReadState>({ status: "loading" });
  const [active, setActive] = useState<Weights | null>(null);
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [description, setDescription] = useState("");
  const [showErrors, setShowErrors] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<Weights | null>(null);
  const [saveError, setSaveError] = useState<ApiError | null>(null);
  const validation = validate(draft);

  const readActive = useCallback((signal: AbortSignal) => (
    getWeights({ session, signal }).then((fresh) => {
      if (signal.aborted || session.signal.aborted) return;
      setActive(fresh);
      setDraft(asDraft(fresh));
      setDescription("");
      setShowErrors(false);
      setReading({ status: "ready" });
    }, (error: unknown) => {
      if (!signal.aborted && !session.signal.aborted) setReading({ status: "error", error: asApiError(error) });
    })
  ), [session]);

  useEffect(() => {
    const controller = new AbortController();
    viewController.current = controller;
    void readActive(controller.signal);
    return () => controller.abort();
  }, [readActive]);

  function retryRead() {
    const signal = viewController.current?.signal;
    if (!signal || signal.aborted || reading.status === "loading") return;
    setReading({ status: "loading" });
    void readActive(signal);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const signal = viewController.current?.signal;
    if (submitting.current || reading.status !== "ready" || !signal || signal.aborted || session.signal.aborted) return;
    setShowErrors(true);
    setSaveError(null);
    setSaved(null);
    if (!validation.validSum) {
      const control = event.currentTarget.elements.namedItem(validation.invalidField ?? weightKeys[0]);
      if (control instanceof HTMLInputElement) control.focus();
      return;
    }

    const change = description.trim();
    submitting.current = true;
    setSaving(true);
    try {
      // Una navegación no debe anular la confirmación de una escritura ya enviada.
      const result = await updateWeights({ ...validation.values, ...(change ? { descripcion_cambio: change } : {}) }, { session });
      if (signal.aborted || session.signal.aborted) return;
      setSaved(result);
      setDraft(asDraft(result));
      setDescription("");
      setShowErrors(false);
      setSaving(false);
      setReading({ status: "loading" });
      await readActive(signal);
    } catch (error: unknown) {
      if (!signal.aborted && !session.signal.aborted) setSaveError(asApiError(error));
    } finally {
      submitting.current = false;
      if (!signal.aborted && !session.signal.aborted) setSaving(false);
    }
  }

  const display = reading.status === "ready" ? active : saved ?? active;
  const sumError = showErrors && validation.total !== null && !validation.validSum;
  const diverged = reading.status === "ready" && saved && active && (
    active.version !== saved.version || Date.parse(active.fecha_calibracion) !== Date.parse(saved.fecha_calibracion) || !sameScoringWeights(active, saved)
  );
  const busy = saving || reading.status === "loading";

  return (
    <div className="weights-page">
      <div className="summary-heading">
        <div>
          <p className="eyebrow">Configuración municipal · Concepción</p>
          <h1>Ponderaciones</h1>
          <p className="summary-heading__description">Define cuánto contribuye cada factor al índice de prioridad vial.</p>
        </div>
      </div>

      {saved && <p className="weights-success" role="status">Ponderaciones guardadas. El servicio confirmó la versión <strong>{saved.version}</strong>.</p>}
      {reading.status === "loading" && (
        <div className="surface-card ranking-state-panel"><QueryState state="loading" title="Consultando ponderaciones vigentes" description="Obteniendo los pesos y su fecha de calibración." /></div>
      )}
      {reading.status === "error" && (
        <div className="weights-error">
          <div role="alert">
            <h2>{saved ? "La escritura fue confirmada, pero no se pudo releer la configuración activa" : errorTitle(reading.error, "leer")}</h2>
            <p>{reading.error.message}</p>
          </div>
          {reading.error.status !== 401 && reading.error.status !== 403 && (
            <button type="button" className="button-secondary" onClick={retryRead}>Volver a consultar pesos</button>
          )}
        </div>
      )}
      {diverged && <p className="detail-notice" role="status">La configuración activa que se releyó difiere de la confirmada al guardar. El formulario muestra la última lectura del servicio.</p>}

      {display && <section className="surface-card weights-configuration" aria-labelledby={`${id}-active`}>
        <h2 id={`${id}-active`}>{reading.status === "ready" ? "Configuración activa" : saved ? "Configuración confirmada al guardar" : "Última configuración consultada"}</h2>
        <dl className="weights-metadata">
          <div><dt>Versión</dt><dd>{display.version}</dd></div>
          <div><dt>Fecha de calibración (Chile)</dt><dd><time dateTime={display.fecha_calibracion}>{dateFormat.format(new Date(display.fecha_calibracion))}</time></dd></div>
          <div><dt>Suma informada</dt><dd>{percent.format(display.suma_pesos * 100)} %</dd></div>
        </dl>
        {display.descripcion_cambio && <p>{display.descripcion_cambio}</p>}
      </section>}

      {display && <form className="surface-card weights-editor" onSubmit={submit} noValidate aria-busy={busy}>
        <fieldset disabled={reading.status !== "ready" || saving} aria-describedby={`${id}-help`}>
          <legend>Pesos del índice</legend>
          <p id={`${id}-help`}>Ingresa un porcentaje de 0 a 100 por factor. La suma debe ser 100 %.</p>
          <div className="weights-fields">
            {weightKeys.map((key) => {
              const fieldId = `${id}-${key}`;
              const error = showErrors ? validation.errors[key] : undefined;
              const help = error ? `${fieldId}-error` : sumError ? `${id}-sum-error` : undefined;
              return <div className="weights-field" key={key}>
                <label htmlFor={fieldId}>{labels[key]} (%)</label>
                <div className="weights-percent-control">
                  <input id={fieldId} name={key} type="text" inputMode="decimal" required value={draft[key]} aria-invalid={!!error} aria-describedby={help} onChange={(event) => {
                    const value = event.target.value;
                    setDraft((previous) => ({ ...previous, [key]: value }));
                  }} />
                  <span aria-hidden="true">%</span>
                </div>
                {error && <p className="weights-field-error" id={`${fieldId}-error`}>{error}</p>}
              </div>;
            })}
          </div>
          <output className="weights-sum" htmlFor={weightKeys.map((key) => `${id}-${key}`).join(" ")}>
            Suma: <strong>{validation.total === null ? "—" : `${percent.format(validation.total * 100)} %`}</strong>
          </output>
          {showErrors && validation.invalidField && <p className="weights-field-error" role="alert">Revisa los porcentajes indicados antes de guardar.</p>}
          {sumError && <p className="weights-field-error" id={`${id}-sum-error`} role="alert">Ajusta los porcentajes para que sumen 100 %.</p>}
          <div className="weights-field">
            <label htmlFor={`${id}-description`}>Descripción del cambio (opcional)</label>
            <textarea id={`${id}-description`} name="descripcion_cambio" rows={3} value={description} onChange={(event) => setDescription(event.target.value)} />
          </div>
        </fieldset>
        {saveError && <div className="weights-error" role="alert">
          <h2>{errorTitle(saveError, "guardar")}</h2>
          <p>{saveError.status === 400 || saveError.status === 422 ? "Revisa los porcentajes y la suma de 100 % antes de intentarlo otra vez." : saveError.message}</p>
        </div>}
        <div className="weights-actions">
          <button type="submit" className="button-primary" disabled={reading.status !== "ready" || saving}>{saving ? "Guardando ponderaciones…" : "Guardar ponderaciones"}</button>
          {saving && <span role="status">Enviando los pesos al servicio…</span>}
        </div>
      </form>}
    </div>
  );
}

export function WeightsForm() {
  const { session } = useSession();
  return session ? <WeightsEditor session={session} /> : null;
}
