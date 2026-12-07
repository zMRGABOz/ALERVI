import Link from "next/link";
import type { ReactNode } from "react";
import { routes } from "../../config/routes";
import { Icon, type IconName } from "../UI/Icon";
import { BrandLockup } from "../Layout/BrandMark";

const modules: { icon: IconName; title: string; description: string }[] = [
  { icon: "ranking", title: "Ranking de puntos críticos", description: "Prioridad por índice, período y desglose de factores." },
  { icon: "inspection", title: "Fichas de inspección", description: "Registro en terreno con fotografías y su historial." },
  { icon: "settings", title: "Administración", description: "Ponderaciones del índice y cuentas de inspectores." },
];

type AccessShellProps = {
  title: string;
  titleId: string;
  description?: string;
  children: ReactNode;
};

export function AccessShell({ title, titleId, description, children }: AccessShellProps) {
  return (
    <div className="access-shell">
      <a href="#contenido-principal" className="skip-link">Saltar al contenido</a>
      <header className="access-panel">
        <Link href={routes.map} className="municipal-brand access-panel__brand" aria-label="ALERVI · Mapa público">
          <BrandLockup description="Plataforma municipal · Concepción" />
        </Link>
        <div className="access-panel__body">
          <p className="access-panel__eyebrow">Comuna de Concepción · Gestión vial</p>
          <p className="access-panel__title">Priorización de intervenciones en la red vial comunal</p>
          <ul className="access-panel__modules">
            {modules.map((module) => (
              <li key={module.title}>
                <span className="access-panel__module-icon"><Icon name={module.icon} size={18} /></span>
                <span>
                  <span className="access-panel__module-title">{module.title}</span>
                  <span className="access-panel__module-description">{module.description}</span>
                </span>
              </li>
            ))}
          </ul>
        </div>
        <p className="access-panel__note">
          El índice expresa prioridad relativa entre intersecciones; no representa la probabilidad individual de un siniestro.
        </p>
      </header>
      <main id="contenido-principal" tabIndex={-1} className="access-main">
        <nav className="access-main__top" aria-label="Consulta pública">
          <Link href={routes.map} className="access-link"><Icon name="map" size={16} />Mapa público</Link>
        </nav>
        <section className="access-form" aria-labelledby={titleId}>
          <div className="access-form__heading">
            <h1 id={titleId}>{title}</h1>
            {description && <p>{description}</p>}
          </div>
          {children}
          <div className="access-form__help">
            <Icon name="lock" size={16} />
            <p>Acceso exclusivo para personal municipal autorizado. Las cuentas de inspector las crea el Administrador de la plataforma.</p>
          </div>
        </section>
        <p className="access-main__footer" translate="no">ALERVI · Concepción, Chile</p>
      </main>
    </div>
  );
}
