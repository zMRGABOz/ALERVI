"use client";

import { useSession } from "../../hooks/useSession";
import { getConfirmedWeights, weightKeys, type WeightKey } from "../../services/ponderaciones";

export function RecalculationNotice({ version, weights, onRetry, refreshing }: {
  version: string | null;
  weights?: Record<WeightKey, number | null> | null;
  onRetry: () => void;
  refreshing: boolean;
}) {
  const { session } = useSession();
  const confirmed = getConfirmedWeights(session);
  if (!confirmed) return null;
  const versionChanged = version !== null && version !== confirmed.version;
  // Un peso ausente deja el detalle parcial; por sí solo no acredita un desfase.
  const weightsChanged = weights && weightKeys.some((key) => weights[key] !== null && weights[key] !== confirmed[key]);
  if (!versionChanged && !weightsChanged) return null;

  return (
    <div className="detail-notice">
      <div role="status">
        <strong>Recálculo pendiente</strong>
        <p>{session?.source === "demo"
          ? "La demostración guarda los pesos temporalmente y no recalcula los datos de ejemplo."
          : "Esta respuesta aún no coincide con la calibración confirmada en esta sesión. Se muestran los datos informados por el servicio."}</p>
      </div>
      <button type="button" className="button-secondary mt-2" onClick={onRetry} disabled={refreshing}>{refreshing ? "Consultando…" : "Volver a consultar"}</button>
    </div>
  );
}
