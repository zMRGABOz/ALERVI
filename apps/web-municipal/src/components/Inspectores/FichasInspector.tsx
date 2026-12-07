"use client";

import { useCallback, useId, useRef, useState } from "react";
import { useCachedQuery } from "../../hooks/useCachedQuery";
import type { ApiError } from "../../services/api";
import { getInspectorFicha, inspectorFichaKey, inspectorHistoryKey, listInspectorFichas, type InspectorFicha } from "../../services/inspections";
import { getCachedQuery, invalidateInspectionQueries } from "../../services/query-cache";
import type { InspectorAccount } from "../../services/usuarios";
import type { RealSession } from "../../types/session";
import { EliminarFicha } from "./EliminarFicha";
import styles from "./inspectores.module.css";

const PAGE_SIZES = [1, 10, 20];
const countFormat = new Intl.NumberFormat("es-CL");
// La fecha de visita es un día calendario, no un instante que deba desplazarse de zona.
const dateFormat = new Intl.DateTimeFormat("es-CL", { dateStyle: "medium", timeZone: "UTC" });

function FichasError({ error, detail = false, onRetry }: { error: ApiError; detail?: boolean; onRetry: () => void }) {
  const denied = error.status === 401 || error.status === 403;
  const gone = detail && error.status === 404;
  return <div className={styles.historyError}>
    <p role="alert">{denied ? "Tu sesión no tiene permiso para consultar estas fichas." : gone ? "Esta ficha ya no está disponible." :
      `${detail ? "No se pudo consultar el detalle." : "No se pudo consultar el historial."} ${error.status === 0
        ? "Revisa la conexión con el servicio." : "El servicio no entregó los datos esperados."}`}</p>
    {!denied && !gone && <button type="button" className="button-secondary" onClick={onRetry}>Reintentar</button>}
  </div>;
}

function Visita({ date }: { date: string }) {
  return <time dateTime={date}>{dateFormat.format(new Date(date))}</time>;
}

function Punto({ ficha }: { ficha: InspectorFicha }) {
  return <>{ficha.nombre_interseccion ? `${ficha.nombre_interseccion} · ` : ""}Punto #{ficha.id_punto}</>;
}

function DetalleFicha({ account, idFicha, session, onDelete }: {
  account: InspectorAccount;
  idFicha: number;
  session: RealSession;
  onDelete: (ficha: InspectorFicha, trigger: HTMLButtonElement) => void;
}) {
  const idInspector = account.id_usuario;
  const load = useCallback(() => getInspectorFicha(idInspector, idFicha, { session }), [idInspector, idFicha, session]);
  const query = useCachedQuery(inspectorFichaKey(idInspector, idFicha), load, session);
  if (query.status === "loading") return <p className={styles.historyMessage} role="status">Consultando detalle de la ficha…</p>;
  if (query.status === "error") return <FichasError detail error={query.error} onRetry={query.refetch} />;
  const ficha = query.data;
  return <div className={styles.fichaDetail}>
    {query.refreshing && <p role="status">Actualizando detalle…</p>}
    <dl className={styles.fichaMeta}>
      <div><dt>Punto inspeccionado</dt><dd><Punto ficha={ficha} /></dd></div>
      <div><dt>Fecha de visita</dt><dd><Visita date={ficha.fecha_visita} /></dd></div>
      <div><dt>Autor</dt><dd><span translate="no">{account.correo}</span> · Cuenta #{ficha.id_inspector}</dd></div>
    </dl>
    <div>
      <h6>Observaciones</h6>
      <p className={styles.note}>{ficha.notas?.trim() ? ficha.notas : "Sin observaciones registradas."}</p>
    </div>
    <div>
      <h6>Factores de riesgo</h6>
      {ficha.factores_riesgo.length ? <ul className={styles.factors} role="list">
        {ficha.factores_riesgo.map((factor) => <li key={factor.id_factor}>{factor.nombre}</li>)}
      </ul> : <p>No se registraron factores de riesgo.</p>}
    </div>
    <div>
      <h6>Evidencia fotográfica ({countFormat.format(ficha.fotografias.length)})</h6>
      {ficha.fotografias.length ? <ul className={styles.photoLinks} role="list">
        {ficha.fotografias.map((foto) => <li key={foto.id_foto}>
          {foto.url ? <a className="button-secondary" href={foto.url} target="_blank" rel="noopener noreferrer">
            Fotografía #{foto.id_foto} (nueva pestaña)
          </a> : <span>Fotografía #{foto.id_foto}: enlace no disponible</span>}
        </li>)}
      </ul> : <p>No se adjuntaron fotografías.</p>}
    </div>
    {session.rol === "administrador" && <div className={styles.fichaActions}>
      <button type="button" className={`button-secondary ${styles.remove}`}
        onClick={(event) => onDelete(ficha, event.currentTarget)}>Eliminar ficha</button>
    </div>}
  </div>;
}

export function FichasInspector({ account, session, onRefresh }: {
  account: InspectorAccount;
  session: RealSession;
  onRefresh: (notice?: string) => void;
}) {
  const id = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const deleteTrigger = useRef<HTMLButtonElement | null>(null);
  const [{ limit, offset }, setPage] = useState({ limit: 10, offset: 0 });
  const [idFicha, setIdFicha] = useState<number | null>(null);
  const [deletion, setDeletion] = useState<InspectorFicha | null>(null);
  const [pendingChecks, setPendingChecks] = useState<ReadonlySet<number>>(() => new Set());
  const idInspector = account.id_usuario;
  const load = useCallback(() => listInspectorFichas({ id_inspector: idInspector, limit, offset }, { session }), [idInspector, limit, offset, session]);
  const query = useCachedQuery(inspectorHistoryKey({ id_inspector: idInspector, limit, offset }), load, session);
  const page = query.data;

  function changePage(next: { limit: number; offset: number }) {
    setIdFicha(null);
    setPage(next);
  }

  function goTo(nextOffset: number) {
    heading.current?.focus();
    changePage({ limit, offset: nextOffset });
  }

  // Ajustar la página solo con el total que acaba de responder el servidor.
  if (page && !query.refreshing && offset > 0 && offset >= page.total) {
    changePage({ limit, offset: Math.floor(Math.max(0, page.total - 1) / limit) * limit });
  }

  function closeDeletion(restoreTrigger = true) {
    const trigger = deleteTrigger.current;
    deleteTrigger.current = null;
    setDeletion(null);
    requestAnimationFrame(() => {
      if (restoreTrigger && trigger?.isConnected) trigger.focus();
      else heading.current?.focus();
    });
  }

  function afterRemoval(ficha: InspectorFicha, outcome: "deleted" | "missing") {
    closeDeletion(false);
    setIdFicha(null);
    getCachedQuery(inspectorFichaKey(ficha.id_inspector, ficha.id_ficha), session).invalidate(true);
    invalidateInspectionQueries(session, ficha.id_punto);
    onRefresh(outcome === "deleted" ? `Ficha #${ficha.id_ficha} eliminada.` : `La ficha #${ficha.id_ficha} ya no está disponible.`);
  }

  return <>
  <section className={styles.history} aria-labelledby={`${id}-title`}>
    <div className={styles.historyHeader}>
      <h4 id={`${id}-title`} ref={heading} tabIndex={-1}>Fichas de <span translate="no">{account.correo}</span></h4>
      <button type="button" className="button-secondary" onClick={() => onRefresh()}>Actualizar historial</button>
    </div>
    <div className={styles.historyControls}>
      <div role="status">
        {page && <>Total de fichas: <strong>{countFormat.format(page.total)}</strong></>}
        {(query.status === "loading" || query.refreshing) && <p>{query.refreshing ? "Actualizando historial…" : "Consultando historial…"}</p>}
      </div>
      <label className={styles.historyLimit}>Fichas por página
        <select name="fichas-por-pagina" value={limit} onChange={(event) => changePage({ limit: Number(event.target.value), offset: 0 })}>
          {PAGE_SIZES.map((size) => <option key={size} value={size}>{size}</option>)}
        </select>
      </label>
    </div>
    {query.status === "error" && <FichasError error={query.error} onRetry={query.refetch} />}
    {page && (page.fichas.length ? <ul className={styles.fichaList} role="list" aria-label="Fichas del inspector">
      {page.fichas.map((ficha) => {
        const expanded = idFicha === ficha.id_ficha;
        const detailId = `${id}-ficha-${ficha.id_ficha}`;
        return <li key={ficha.id_ficha}>
          <div className={styles.fichaRow}>
            <div>
              <h5>Ficha #{ficha.id_ficha}</h5>
              <p><Punto ficha={ficha} /></p>
              <p>Visita: <Visita date={ficha.fecha_visita} /></p>
            </div>
            <button type="button" className="button-secondary" aria-expanded={expanded} aria-controls={detailId}
              aria-label={`${expanded ? "Ocultar detalle" : "Ver detalle"} de ficha #${ficha.id_ficha}`}
              onClick={() => setIdFicha(expanded ? null : ficha.id_ficha)}>{expanded ? "Ocultar detalle" : "Ver detalle"}</button>
          </div>
          <div id={detailId} hidden={!expanded}>
            {expanded && <DetalleFicha account={account} idFicha={ficha.id_ficha} session={session} onDelete={(detail, trigger) => {
              deleteTrigger.current = trigger;
              setDeletion(detail);
            }} />}
          </div>
        </li>;
      })}
    </ul> : !query.refreshing && <p className={styles.historyMessage} role="status">{page.total === 0
      ? "Este inspector no tiene fichas registradas." : "No hay fichas en esta página. Vuelve a una página anterior."}</p>)}
    {page && (offset > 0 || page.total > limit) && <div className={styles.pagination}>
      <p>{page.fichas.length > 0 && `Mostrando ${countFormat.format(offset + 1)}–${countFormat.format(offset + page.fichas.length)} de ${countFormat.format(page.total)}`}</p>
      <div className={styles.actions}>
        <button type="button" className="button-secondary" disabled={offset === 0 || query.refreshing}
          onClick={() => goTo(Math.max(0, offset - limit))}>Anterior</button>
        <button type="button" className="button-secondary" disabled={offset + limit >= page.total || query.refreshing}
          onClick={() => goTo(offset + limit)}>Siguiente</button>
      </div>
    </div>}
  </section>
    {deletion && <EliminarFicha ficha={deletion} correo={account.correo} session={session}
      pending={pendingChecks.has(deletion.id_ficha)} onPendingChange={(pending) => setPendingChecks((previous) => {
        const next = new Set(previous);
        if (pending) next.add(deletion.id_ficha);
        else next.delete(deletion.id_ficha);
        return next;
      })}
      onDismiss={() => closeDeletion()} onRemoved={(outcome) => afterRemoval(deletion, outcome)} onRefresh={onRefresh} />}
  </>;
}
