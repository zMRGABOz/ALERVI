import type { Metadata, Viewport } from "next";
import { Geist } from "next/font/google";
import type { ReactNode } from "react";
import { SessionProvider } from "../components/Auth/SessionProvider";
import { DemoBanner } from "../components/UI/DemoBanner";
import "./globals.css";

// next/font autoaloja los archivos en la compilación: el navegador no consulta a Google.
const geist = Geist({
  subsets: ["latin", "latin-ext"],
  display: "swap",
  variable: "--font-geist",
});

export const metadata: Metadata = {
  title: "ALERVI · Plataforma municipal",
  description:
    "Plataforma municipal de apoyo a la priorización vial en Concepción, Chile.",
};

export const viewport: Viewport = {
  themeColor: "#f6f7f9",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="es-CL" className={geist.variable}>
      <body className="antialiased">
        <SessionProvider>
          <DemoBanner />
          {children}
        </SessionProvider>
      </body>
    </html>
  );
}
