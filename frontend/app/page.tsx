"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { landingPathForRole } from "@/lib/labels";

export default function HomePage() {
  const { status, user } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (status === "authenticated" && user) {
      router.replace(landingPathForRole(user.role));
    }
    if (status === "anonymous") router.replace("/login");
  }, [status, user, router]);

  return (
    <main className="flex min-h-screen items-center justify-center gap-3 text-sm text-slate-500">
      <Spinner className="text-slate-400" />
      Preparando la sesión…
    </main>
  );
}
