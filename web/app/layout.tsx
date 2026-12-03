import type { Metadata, Viewport } from "next";
import { Barlow, Barlow_Semi_Condensed, IBM_Plex_Mono } from "next/font/google";

import { TopBar } from "@/components/layout/top-bar";

import "./globals.css";

// Barlow: sans técnica para la interfaz. Semi Condensed: placas de línea/área.
// IBM Plex Mono: códigos, SQL, cifras y el recorrido del agente.
const barlow = Barlow({ variable: "--font-barlow", subsets: ["latin"], weight: ["400", "500", "600"] });
const barlowCondensed = Barlow_Semi_Condensed({
  variable: "--font-barlow-condensed",
  subsets: ["latin"],
  weight: ["500"],
});
const plexMono = IBM_Plex_Mono({ variable: "--font-plex-mono", subsets: ["latin"], weight: ["400", "500"] });

export const metadata: Metadata = {
  title: { default: "Copiloto de mantenimiento", template: "%s | Copiloto de mantenimiento" },
  description: "Asistente para técnicos de planta: manuales con cita, historial en solo lectura y órdenes con aprobación.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#191E24" },
    { media: "(prefers-color-scheme: light)", color: "#EDF0F3" },
  ],
};

// Corre antes de pintar: aplica el tema guardado para que no parpadee el oscuro al cargar en claro.
const THEME_SCRIPT = `try{var t=localStorage.getItem("tema");if(t==="light"||t==="dark")document.documentElement.dataset.theme=t}catch(e){}`;

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // suppressHydrationWarning: el script de arriba puede cambiar data-theme antes de hidratar.
    <html
      lang="es-MX"
      data-theme="dark"
      suppressHydrationWarning
      className={`${barlow.variable} ${barlowCondensed.variable} ${plexMono.variable} h-full antialiased`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_SCRIPT }} />
      </head>
      <body className="flex min-h-full flex-col">
        <a
          href="#contenido"
          className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-amber focus:px-3 focus:py-2 focus:text-on-amber"
        >
          Saltar al contenido
        </a>
        <TopBar />
        <main id="contenido" className="flex min-h-0 flex-1 flex-col">
          {children}
        </main>
      </body>
    </html>
  );
}
