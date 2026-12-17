"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button, Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { cx } from "@/lib/format";
import { ROLE_SHORT_LABELS, landingPathForRole } from "@/lib/labels";
import type { UserRole } from "@/lib/types";

const NAV_ITEMS: Array<{
  href: string;
  label: string;
  roles: UserRole[];
}> = [
  {
    href: "/chat",
    label: "Consultas",
    roles: ["support_agent", "cs_manager", "knowledge_admin", "admin"],
  },
  {
    href: "/documents",
    label: "Documentos",
    roles: ["knowledge_admin", "admin"],
  },
  { href: "/admin", label: "Administración", roles: ["cs_manager", "admin"] },
  { href: "/audit", label: "Auditoría", roles: ["auditor", "admin"] },
];

export default function AppLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const { user, status, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const [signingOut, setSigningOut] = useState(false);

  useEffect(() => {
    if (status === "anonymous") router.replace("/login");
  }, [status, router]);

  useEffect(() => {
    if (status !== "authenticated" || !user) return;
    const allowed = NAV_ITEMS.some(
      (item) =>
        item.roles.includes(user.role) &&
        (pathname === item.href || pathname.startsWith(`${item.href}/`)),
    );
    if (!allowed) router.replace(landingPathForRole(user.role));
  }, [status, user, pathname, router]);

  if (status !== "authenticated" || !user) {
    return (
      <main className="flex min-h-screen items-center justify-center gap-3 text-sm text-slate-500">
        <Spinner className="text-slate-400" />
        Cargando sesión…
      </main>
    );
  }

  const navItems = NAV_ITEMS.filter((item) => item.roles.includes(user.role));
  const hasAccess = navItems.some(
    (item) =>
      pathname === item.href || pathname.startsWith(`${item.href}/`),
  );

  if (!hasAccess) {
    return (
      <main className="flex min-h-screen items-center justify-center gap-3 text-sm text-slate-500">
        <Spinner className="text-slate-400" />
        Redirigiendo…
      </main>
    );
  }

  async function onLogout() {
    setSigningOut(true);
    try {
      await logout();
      router.replace("/login");
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 w-full max-w-7xl items-center gap-6 px-4">
          <Link href="/chat" className="flex items-center gap-2">
            <span className="grid h-8 w-8 place-items-center rounded-lg bg-slate-900 text-sm font-semibold text-white">
              P1
            </span>
            <span className="hidden text-sm font-semibold text-slate-900 sm:block">
              Asistente documental
            </span>
          </Link>

          <nav className="flex flex-1 items-center gap-1 overflow-x-auto">
            {navItems.map((item) => {
              const active =
                pathname === item.href || pathname.startsWith(`${item.href}/`);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cx(
                    "rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                    active
                      ? "bg-slate-100 text-slate-900"
                      : "text-slate-600 hover:bg-slate-50 hover:text-slate-900",
                  )}
                >
                  {item.label}
                </Link>
              );
            })}
          </nav>

          <div className="flex items-center gap-3">
            <div className="hidden text-right sm:block">
              <p className="text-sm font-medium text-slate-900">
                {user.username}
              </p>
              <p className="text-xs text-slate-500">
                {ROLE_SHORT_LABELS[user.role]}
              </p>
            </div>
            <Button
              variant="ghost"
              size="sm"
              onClick={onLogout}
              disabled={signingOut}
            >
              {signingOut ? "Saliendo…" : "Salir"}
            </Button>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6">
        {children}
      </main>
    </div>
  );
}
