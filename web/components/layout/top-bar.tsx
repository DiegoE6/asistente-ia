import Link from "next/link";
import { Suspense } from "react";

import { HealthIndicator } from "./health-indicator";
import { NavLinks, NavLinksActive } from "./nav-links";
import { ThemeToggle } from "./theme-toggle";

// La barra se prerenderiza; solo los enlaces leen la ruta actual (usePathname), y con Cache
// Components eso va dentro de <Suspense>. Mientras tanto se muestran sin marcar el activo.
export function TopBar() {
  return (
    <header className="sticky top-0 z-30 border-b border-line bg-panel/95 backdrop-blur supports-[backdrop-filter]:bg-panel/85">
      <div className="flex h-14 items-center gap-2 px-3 sm:gap-4 sm:px-5">
        <Link href="/" className="flex shrink-0 items-center gap-2 rounded" aria-label="Copiloto de mantenimiento, inicio">
          <span aria-hidden className="grid size-7 place-items-center rounded border border-line bg-inset font-mono text-xs font-medium text-amber">
            CM
          </span>
          <span className="hidden font-semibold leading-tight lg:block">
            Copiloto <span className="font-normal text-text-2">de mantenimiento</span>
          </span>
        </Link>

        <Suspense fallback={<NavLinks pathname={null} />}>
          <NavLinksActive />
        </Suspense>

        <div className="flex shrink-0 items-center gap-1">
          <HealthIndicator />
          <ThemeToggle />
        </div>
      </div>
    </header>
  );
}
