"use client";

import { Activity, BookOpen, ClipboardList, Database, Gauge, MessageSquare, Siren } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

const LINKS = [
  { href: "/", label: "Chat", icon: MessageSquare },
  { href: "/ordenes", label: "Órdenes", icon: ClipboardList },
  { href: "/eventos", label: "Eventos", icon: Siren },
  { href: "/riesgo", label: "Riesgo", icon: Gauge },
  { href: "/manuales", label: "Manuales", icon: BookOpen },
  { href: "/fuentes", label: "Fuentes", icon: Database },
  { href: "/metricas", label: "Métricas", icon: Activity },
] as const;

function isActive(pathname: string | null, href: string): boolean {
  if (pathname === null) return false;
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

export function NavLinks({ pathname }: { pathname: string | null }) {
  return (
    <nav aria-label="Secciones" className="flex min-w-0 flex-1 items-center gap-0.5 sm:gap-1">
      {LINKS.map(({ href, label, icon: Icon }) => {
        const active = isActive(pathname, href);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={`relative flex h-14 items-center gap-1.5 px-2 text-sm font-medium transition-colors sm:px-3 ${
              active ? "text-text" : "text-text-2 hover:text-text"
            }`}
          >
            <Icon aria-hidden className={`size-4 ${active ? "text-amber" : ""}`} />
            <span className={active ? "" : "max-sm:sr-only"}>{label}</span>
            {active && <span aria-hidden className="absolute inset-x-2 bottom-0 h-0.5 rounded-full bg-amber" />}
          </Link>
        );
      })}
    </nav>
  );
}

export function NavLinksActive() {
  return <NavLinks pathname={usePathname()} />;
}
