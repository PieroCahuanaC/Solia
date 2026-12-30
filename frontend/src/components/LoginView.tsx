import { type FormEvent, useState } from "react";

import { toUserFriendlyErrorMessage } from "../lib/errors";
import { ServerStatusBanner } from "./ServerStatusBanner";

interface LoginViewProps {
  onLogin: (email: string, password: string) => Promise<void>;
  configError?: string | null;
  serverStatus?: "idle" | "waking" | "ready" | "error";
  showSlowWakeup?: boolean;
  onRetryServer?: () => void;
}

export function LoginView({
  onLogin,
  configError,
  serverStatus = "idle",
  showSlowWakeup = false,
  onRetryServer,
}: LoginViewProps) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await onLogin(email.trim(), password);
    } catch (err) {
      setError(toUserFriendlyErrorMessage(err, "login", "No se pudo iniciar sesión."));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-[#F7F7F5] px-4 py-8">
      <div className="w-full max-w-sm space-y-3">
        <div className="rounded-2xl border border-[#E5E5E5] bg-white p-6">
          <div className="mb-6 flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-[#111111] text-sm font-semibold text-white">
              S
            </div>
            <span className="text-lg font-semibold tracking-tight text-[#111111]">Solia</span>
          </div>

          {configError && (
            <div
              role="alert"
              className="mb-4 rounded-lg border border-[#E5E5E5] bg-[#FAF7F0] px-3 py-2.5 text-sm text-[#7A4B00]"
            >
              {configError}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="login-email" className="mb-1.5 block text-sm font-medium text-[#111111]">
                Correo
              </label>
              <input
                id="login-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="correo@empresa.pe"
                className="w-full rounded-lg border border-[#E5E5E5] bg-white px-3 py-2.5 text-sm text-[#111111] outline-none transition-colors focus:border-[#111111]"
              />
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="mb-1.5 block text-sm font-medium text-[#111111]"
              >
                Contraseña
              </label>
              <input
                id="login-password"
                type="password"
                required
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="w-full rounded-lg border border-[#E5E5E5] bg-white px-3 py-2.5 text-sm text-[#111111] outline-none transition-colors focus:border-[#111111]"
              />
            </div>

            {error && (
              <p role="alert" className="text-sm text-[#B42318]">
                {error}
              </p>
            )}

            <button
              type="submit"
              disabled={submitting || Boolean(configError)}
              className="w-full rounded-lg bg-[#111111] px-4 py-2.5 text-sm font-medium text-white transition-opacity hover:opacity-90 disabled:opacity-40"
            >
              {submitting ? "Ingresando..." : "Ingresar"}
            </button>
          </form>
        </div>

        {serverStatus === "waking" && showSlowWakeup && <ServerStatusBanner mode="waking" />}
        {serverStatus === "error" && (
          <ServerStatusBanner mode="error" onRetry={onRetryServer} />
        )}
      </div>
    </div>
  );
}
