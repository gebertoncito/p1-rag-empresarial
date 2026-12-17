"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button, Card, ErrorBanner, Field, Input, Spinner } from "@/components/ui";
import { errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { landingPathForRole } from "@/lib/labels";

const DEMO_USERS = [
  ["ana.support", "Soporte"],
  ["carla.manager", "Responsable de CS"],
  ["karla.knowledge", "Conocimiento"],
  ["arturo.auditor", "Auditoría"],
  ["admin", "Administración"],
];

export default function LoginPage() {
  const { status, user, login } = useAuth();
  const router = useRouter();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (status === "authenticated" && user) {
      router.replace(landingPathForRole(user.role));
    }
  }, [status, user, router]);

  async function onSubmit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      const loggedUser = await login(username.trim(), password);
      router.replace(landingPathForRole(loggedUser.role));
    } catch (caught) {
      setError(errorMessage(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <section className="hidden flex-col justify-between bg-slate-900 p-12 text-slate-100 lg:flex">
        <div className="text-sm font-semibold tracking-wide text-slate-300">
          P1 · Asistente documental
        </div>
        <div className="max-w-md space-y-6">
          <h1 className="text-4xl font-semibold leading-tight">
            Respuestas internas con la evidencia a la vista.
          </h1>
          <p className="text-base leading-relaxed text-slate-300">
            Consulta políticas, procedimientos y documentación operativa. Cada
            respuesta cita el documento y la página de donde sale, y el acceso
            respeta los permisos de tu rol.
          </p>
          <ul className="space-y-3 text-sm text-slate-300">
            <li>· Recuperación híbrida sobre documentación indexada</li>
            <li>· Citas verificadas contra el texto original</li>
            <li>· Sin salida cuando no hay evidencia suficiente</li>
          </ul>
        </div>
        <p className="text-xs text-slate-400">
          Entorno local · Los documentos no salen de esta máquina.
        </p>
      </section>

      <section className="flex items-center justify-center px-6 py-16">
        <div className="w-full max-w-sm space-y-6">
          <div className="space-y-2">
            <h2 className="text-2xl font-semibold text-slate-900">
              Iniciar sesión
            </h2>
            <p className="text-sm text-slate-500">
              Usa tu cuenta interna para acceder al asistente.
            </p>
          </div>

          {error ? <ErrorBanner message={error} /> : null}

          <Card className="p-6">
            <form className="space-y-4" onSubmit={onSubmit}>
              <Field label="Usuario" htmlFor="username">
                <Input
                  id="username"
                  name="username"
                  autoComplete="username"
                  required
                  minLength={3}
                  maxLength={64}
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  placeholder="ana.support"
                />
              </Field>
              <Field label="Contraseña" htmlFor="password">
                <Input
                  id="password"
                  name="password"
                  type="password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  placeholder="••••••••••••"
                />
              </Field>
              <Button type="submit" className="w-full" disabled={busy}>
                {busy ? <Spinner /> : null}
                {busy ? "Entrando…" : "Entrar"}
              </Button>
            </form>
          </Card>

          <details className="rounded-lg border border-slate-200 bg-white px-4 py-3 text-sm text-slate-600">
            <summary className="cursor-pointer font-medium text-slate-700">
              Usuarios de desarrollo
            </summary>
            <p className="mt-2 text-xs text-slate-500">
              Contraseña común: <code className="font-mono">dev-password-12345</code>
            </p>
            <ul className="mt-2 space-y-1 text-xs">
              {DEMO_USERS.map(([user, role]) => (
                <li key={user} className="flex justify-between gap-3">
                  <code className="font-mono text-slate-700">{user}</code>
                  <span className="text-slate-500">{role}</span>
                </li>
              ))}
            </ul>
          </details>
        </div>
      </section>
    </main>
  );
}
