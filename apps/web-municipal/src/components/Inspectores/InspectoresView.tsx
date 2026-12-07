"use client";

import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { routes } from "../../config/routes";
import { useCachedQuery } from "../../hooks/useCachedQuery";
import { useSession, useSessionFlow } from "../../hooks/useSession";
import { refreshInspectorHistory } from "../../services/inspections";
import { inspectorPageKey, listInspectors, refreshInspectorDirectory, type InspectorAccount } from "../../services/usuarios";
import type { RealSession } from "../../types/session";
import { QueryState } from "../UI/QueryState";
import { AltaInspector } from "./AltaInspector";
import { BajaInspector } from "./BajaInspector";
import { FichasInspector } from "./FichasInspector";
import styles from "./inspectores.module.css";

const PAGE_SIZE = 20;
const countFormat = new Intl.NumberFormat("es-CL");
const TABS = [{ id: "active", label: "Activos" }, { id: "inactive", label: "Dados de baja" }] as const;
type Tab = (typeof TABS)[number]["id"];

function countLabel(total: number) {
  return `${countFormat.format(total)} ${total === 1 ? "cuenta" : "cuentas"}`;
}

function useInspectorPage(session: RealSession, activo: boolean, offset: number) {
  const load = useCallback(() => listInspectors({ activo, limit: PAGE_SIZE, offset }, { session }), [activo, offset, session]);
  return useCachedQuery(inspectorPageKey({ activo, limit: PAGE_SIZE, offset }), load, session);
}

function AccountStatus({ account }: { account: InspectorAccount }) {
  const tone = !account.activo ? "inactive" : account.requiere_cambio_clave ? "pending" : "changed";
  return <div className={styles.accountStatus}>
    <span className={styles.statusBadge} data-tone={tone}>{tone === "inactive" ? "Cuenta dada de baja" :
      tone === "pending" ? "Pendiente de primer ingreso" : "Contraseña cambiada"}</span>
    {tone === "changed" && <span className={styles.mask} aria-hidden="true">••••••••</span>}
  </div>;
}

function DirectoryPage({ tab, query, offset, session, selectedInspector, onView, onRefresh, onPage, onDeactivate }: {
  tab: Tab;
  query: ReturnType<typeof useInspectorPage>;
  offset: number;
  session: RealSession;
  selectedInspector: number | null;
  onView: (idInspector: number) => void;
  onRefresh: (notice?: string) => void;
  onPage: (offset: number) => void;
  onDeactivate: (account: InspectorAccount, trigger: HTMLButtonElement) => void;
}) {
  const id = useId();
  if (query.status === "loading") return <QueryState state="loading" title="Consultando inspectores" description="Obteniendo la página y el total del servicio." />;
  if (query.status === "error") {
    const forbidden = query.error.status === 403;
    return <QueryState state="error" title={forbidden ? "Acceso restringido" : "No se pudo consultar el directorio"}
      description={forbidden ? "Se requiere una sesión de Administración para consultar las cuentas." :
        query.error.status === 0 ? "Revisa la conexión con el servicio e intenta nuevamente." : "El servicio no entregó el listado solicitado."}
      onRetry={forbidden ? undefined : query.refetch} />;
  }
  const { total, usuarios } = query.data;
  return <>
    {usuarios.length === 0 ? (
      <QueryState state="empty" icon="user" title={offset ? "No quedan cuentas en esta página" :
        tab === "active" ? "No hay inspectores activos" : "No hay inspectores dados de baja"}
        description={offset ? "Vuelve a una página anterior para consultar el directorio actualizado." :
          tab === "active" ? "Las cuentas habilitadas aparecerán aquí." : "Aquí aparecerán las cuentas cuyo acceso se haya revocado."} />
    ) : (
      <ul className={styles.accountList} role="list" aria-label="Cuentas de inspector">
        {usuarios.map((account) => {
          const expanded = selectedInspector === account.id_usuario;
          const historyId = `${id}-history-${account.id_usuario}`;
          return <li key={account.id_usuario}>
            <div className={styles.account}>
              <div>
                <h3 className={styles.email} translate="no">{account.correo}</h3>
                <p>Cuenta #{account.id_usuario}</p>
                <p>Fichas registradas: <strong>{countFormat.format(account.total_fichas)}</strong></p>
              </div>
              <AccountStatus account={account} />
              <div className={styles.accountActions}>
                <button type="button" className="button-secondary" aria-expanded={expanded} aria-controls={historyId}
                  aria-label={`${expanded ? "Ocultar fichas" : "Ver fichas"} de ${account.correo}`}
                  onClick={() => onView(account.id_usuario)}>{expanded ? "Ocultar fichas" : "Ver fichas"}</button>
                {account.activo && <button type="button" className={`button-secondary ${styles.remove}`}
                  aria-label={`Eliminar cuenta de ${account.correo}`} onClick={(event) => onDeactivate(account, event.currentTarget)}>Eliminar cuenta</button>}
              </div>
            </div>
            <div id={historyId} hidden={!expanded}>
              {expanded && <FichasInspector account={account} session={session} onRefresh={onRefresh} />}
            </div>
          </li>;
        })}
      </ul>
    )}
    {(total > 0 || offset > 0) && <div className={styles.pagination}>
      <p role="status">{query.refreshing ? "Actualizando directorio…" : usuarios.length
        ? `${countFormat.format(offset + 1)}–${countFormat.format(offset + usuarios.length)} de ${countLabel(total)}`
        : `Total: ${countLabel(total)}`}</p>
      <div className={styles.actions}>
        <button type="button" className="button-secondary" disabled={offset === 0 || query.refreshing}
          onClick={() => onPage(Math.max(0, offset - PAGE_SIZE))}>Anterior</button>
        <button type="button" className="button-secondary" disabled={offset + PAGE_SIZE >= total || query.refreshing}
          onClick={() => onPage(offset + PAGE_SIZE)}>Siguiente</button>
      </div>
    </div>}
  </>;
}

function InspectorDirectory({ session }: { session: RealSession }) {
  const id = useId();
  const { verification } = useSessionFlow();
  const [tab, setTab] = useState<Tab>("active");
  const [offsets, setOffsets] = useState({ active: 0, inactive: 0 });
  const [notice, setNotice] = useState("");
  const [selectedInspector, setSelectedInspector] = useState<number | null>(null);
  const [target, setTarget] = useState<InspectorAccount | null>(null);
  const tabButtons = useRef<Partial<Record<Tab, HTMLButtonElement>>>({});
  const removalTrigger = useRef<HTMLButtonElement | null>(null);
  const active = useInspectorPage(session, true, offsets.active);
  const inactive = useInspectorPage(session, false, offsets.inactive);
  const pages = { active, inactive };

  const refreshQueries = useCallback(() => {
    refreshInspectorDirectory(session);
    refreshInspectorHistory(session);
  }, [session]);

  useEffect(() => {
    // C17c publica una verificación nueva tras recuperar el foco, además de al entrar a la ruta.
    if (verification.status === "verified" && verification.pathname === routes.inspectors) refreshQueries();
  }, [refreshQueries, verification]);

  function refresh(message?: string) {
    if (message) setNotice(message);
    refreshQueries();
  }

  function selectTab(nextTab: Tab) {
    if (nextTab !== tab) setSelectedInspector(null);
    setTab(nextTab);
  }

  function toggleHistory(idInspector: number) {
    if (idInspector === selectedInspector) setSelectedInspector(null);
    else {
      refreshInspectorHistory(session, idInspector);
      setSelectedInspector(idInspector);
    }
  }

  function moveTab(event: KeyboardEvent<HTMLButtonElement>) {
    let nextTab: Tab;
    switch (event.key) {
      case "ArrowLeft": case "ArrowRight": nextTab = tab === "active" ? "inactive" : "active"; break;
      case "Home": nextTab = "active"; break;
      case "End": nextTab = "inactive"; break;
      default: return;
    }
    event.preventDefault();
    selectTab(nextTab);
    tabButtons.current[nextTab]?.focus();
  }

  function closeRemoval(removed = false) {
    const trigger = removalTrigger.current;
    setTarget(null);
    removalTrigger.current = null;
    requestAnimationFrame(() => {
      if (!removed && trigger?.isConnected) trigger.focus();
      else tabButtons.current.active?.focus();
    });
  }

  return <>
    <div className="summary-heading">
      <div>
        <p className="eyebrow">Configuración municipal · Concepción</p>
        <h1>Inspectores</h1>
        <p className="summary-heading__description">Administra el acceso de los inspectores y consulta las fichas registradas por cada uno.</p>
      </div>
      <AltaInspector session={session} onDirectoryChange={refresh} />
    </div>
    <p role="status" className={notice ? styles.notice : "sr-only"}>{notice}</p>
    <div className="surface-card">
      <div className={styles.toolbar}>
        <div className={styles.tabs} role="tablist" aria-label="Estado de la cuenta">
          {TABS.map(({ id: key, label }) => <button key={key} ref={(element) => { if (element) tabButtons.current[key] = element; }}
            type="button" role="tab" id={`${id}-tab-${key}`} aria-controls={`${id}-panel-${key}`} aria-selected={key === tab}
            aria-label={`${label}: ${pages[key].data ? countLabel(pages[key].data.total) : "total no disponible"}`}
            tabIndex={key === tab ? 0 : -1} onClick={() => selectTab(key)} onKeyDown={moveTab}>
            {label}<span className={styles.total}>{pages[key].data ? countFormat.format(pages[key].data.total) : "—"}</span>
          </button>)}
        </div>
        <button type="button" className="button-secondary" onClick={() => refresh()}>Actualizar directorio</button>
      </div>
      {TABS.map(({ id: key }) => <div key={key} id={`${id}-panel-${key}`} aria-labelledby={`${id}-tab-${key}`}
        role="tabpanel" tabIndex={0} hidden={key !== tab}>
        <h2 className="sr-only">{key === "active" ? "Inspectores activos" : "Inspectores dados de baja"}</h2>
        {key === tab && <DirectoryPage tab={tab} query={pages[key]} offset={offsets[key]}
          session={session} selectedInspector={selectedInspector} onView={toggleHistory} onRefresh={refresh}
          onPage={(offset) => {
            document.getElementById(`${id}-panel-${key}`)?.focus();
            setSelectedInspector(null);
            setOffsets((previous) => ({ ...previous, [key]: offset }));
          }}
          onDeactivate={(account, trigger) => { removalTrigger.current = trigger; setTarget(account); }} />}
      </div>)}
    </div>
    {target && <BajaInspector account={target} session={session} onDismiss={() => closeRemoval()} onInactive={() => {
      closeRemoval(true);
      if (selectedInspector === target.id_usuario) setSelectedInspector(null);
      if (offsets.active > 0 && active.data?.usuarios.length === 1) setOffsets((previous) => ({ ...previous, active: previous.active - PAGE_SIZE }));
      refresh(`Cuenta dada de baja: ${target.correo}. Puedes consultarla en «Dados de baja».`);
    }} />}
  </>;
}

export function InspectoresView() {
  const { session } = useSession();
  if (session?.source === "demo") return (
    <div className="summary-heading">
      <div><h1>Inspectores</h1><QueryState state="empty" icon="user" title="Directorio no disponible en modo mock"
        description="Conéctate a la API con una sesión de Administración para gestionar cuentas." /></div>
    </div>
  );
  return session?.source === "real" ? <InspectorDirectory session={session} /> : null;
}
