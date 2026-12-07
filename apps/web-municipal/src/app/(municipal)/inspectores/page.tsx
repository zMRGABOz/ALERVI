import type { Metadata } from "next";
import { RequireSession } from "../../../components/Auth/RequireSession";
import { InspectoresView } from "../../../components/Inspectores/InspectoresView";

export const metadata: Metadata = {
  title: "Inspectores · ALERVI",
  description: "Directorio municipal de cuentas de inspector de Concepción.",
};

export default function InspectoresPage() {
  return <RequireSession roles={["administrador"]}><InspectoresView /></RequireSession>;
}
