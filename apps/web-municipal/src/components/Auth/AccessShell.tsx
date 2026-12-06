import Link from "next/link";
import type { ReactNode } from "react";
import { routes } from "../../config/routes";
import { Icon } from "../UI/Icon";

export function AccessShell({ title, titleId, children }: { title: string; titleId: string; children: ReactNode }) {
  return (
    <div className="login-shell">
      <a href="#contenido-principal" className="skip-link">Saltar al contenido</a>
      <header className="municipal-header login-header">
        <Link href={routes.map} className="municipal-brand" aria-label="ALERVI · Mapa público">
          <span className="municipal-brand__symbol"><Icon name="brand" size={24} /></span>
          <span><span className="municipal-brand__name">ALERVI</span><span className="municipal-brand__description">Plataforma municipal · Concepción</span></span>
        </Link>
        <Link href={routes.map} className="button-secondary"><Icon name="map" size={18} />Mapa público</Link>
      </header>
      <main id="contenido-principal" tabIndex={-1} className="login-main">
        <section className="surface-card login-card" aria-labelledby={titleId}>
          <div className="login-heading">
            <span className="login-symbol"><Icon name="user" size={28} /></span>
            <h1 id={titleId}>{title}</h1>
          </div>
          {children}
        </section>
      </main>
    </div>
  );
}
