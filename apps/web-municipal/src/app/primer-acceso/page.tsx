import type { Metadata } from "next";
import { FirstAccessForm } from "../../components/Auth/FirstAccessForm";
import { safeLoginReturnTo } from "../../config/routes";

export const metadata: Metadata = { title: "Primer acceso · ALERVI" };

export default async function FirstAccessPage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const search = await searchParams;
  return <FirstAccessForm returnTo={safeLoginReturnTo(typeof search.returnTo === "string" ? search.returnTo : undefined)} />;
}
