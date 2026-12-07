import type { Metadata } from "next";
import { RequireSession } from "../../../components/Auth/RequireSession";
import { WeightsForm } from "../../../components/Weights/WeightsForm";

export const metadata: Metadata = {
  title: "Ponderaciones · ALERVI",
  description: "Configuración municipal de los pesos del índice de prioridad vial.",
};

export default function WeightsPage() {
  return <RequireSession roles={["administrador"]}><WeightsForm /></RequireSession>;
}
