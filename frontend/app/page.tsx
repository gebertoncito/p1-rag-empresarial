"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { Spinner } from "@/components/ui";
import { useAuth } from "@/lib/auth";

export default function HomePage() {
  const { status } = useAuth();
  const router = useRouter();

  useEffect(() => {
    if (status === "authenticated") router.replace("/chat");
    if (status === "anonymous") router.replace("/login");
  }, [status, router]);

  return (
    <main className="flex min-h-screen items-center justify-center gap-3 text-sm text-slate-500">
      <Spinner className="text-slate-400" />
      Preparando la sesión…
    </main>
  );
}
