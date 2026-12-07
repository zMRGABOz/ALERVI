import { riskLevels, unscoredRisk, type RiskLevel } from "../../config/risk-levels";

export type RiskLevelCounts = Record<RiskLevel | "SIN_INDICE", number>;

const countFormatter = new Intl.NumberFormat("es-CL");

/**
 * Leyenda de niveles. Con `counts` se presenta como franja con la cantidad de puntos
 * por nivel recibida del servicio; sin ella conserva la leyenda simple del resumen.
 */
export function RiskLegend({ counts }: { counts?: RiskLevelCounts | null }) {
  const withCounts = counts !== undefined;
  const entries = [
    ...Object.entries(riskLevels).map(([key, level]) => ({
      key: key as RiskLevel,
      label: level.label,
      dot: { backgroundColor: level.markerColor, borderColor: level.markerColor },
    })),
    { key: "SIN_INDICE" as const, label: unscoredRisk.label, dot: { borderColor: unscoredRisk.color } },
  ];

  return (
    <section className={`risk-legend${withCounts ? " risk-legend--counts" : ""}`} aria-label="Leyenda de prioridad vial">
      <h2>Niveles de prioridad</h2>
      <ul>
        {entries.map((entry) => (
          <li key={entry.key}>
            {withCounts ? (
              <>
                <span className="risk-legend__label">{entry.label}</span>
                <span className="risk-legend__value">
                  <span className="risk-legend__dot" aria-hidden="true" style={entry.dot} />
                  <span className="risk-legend__count">
                    {counts ? countFormatter.format(counts[entry.key]) : "—"}
                    <span className="sr-only"> puntos</span>
                  </span>
                </span>
              </>
            ) : (
              <>
                <span className="risk-legend__dot" aria-hidden="true" style={entry.dot} />
                <span className="risk-legend__label">{entry.label}</span>
              </>
            )}
          </li>
        ))}
      </ul>
      <p>El color y la etiqueta representan el nivel informado por el servicio. IP 0 es un valor válido, distinto de «Sin índice».</p>
    </section>
  );
}
