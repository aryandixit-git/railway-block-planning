import * as React from "react";
import { AlertCircle, TrainFront } from "lucide-react";
import { useState } from "react";
import { Button } from "./ui/button";
import { Field, Input } from "./ui/input";
import { useAuth } from "@/lib/auth";
import { ApiError } from "@/lib/api";

export function LoginForm() {
  const { login } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(username.trim(), password);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("Invalid username or password.");
      } else if (err instanceof ApiError && err.status === 0) {
        setError("Can't reach the API. Start the backend on :8000, then try again.");
      } else {
        setError(err instanceof Error ? err.message : "Sign-in failed.");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-paper px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex flex-col items-center text-center">
          <div className="mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-rail text-white">
            <TrainFront className="h-6 w-6" />
          </div>
          <h1 className="text-xl font-semibold text-ink">Block Planning Console</h1>
          <p className="eyebrow mt-1">SIH26027 · Ministry of Railways</p>
        </div>

        <form onSubmit={onSubmit} className="panel space-y-4 p-6">
          <Field label="Username" htmlFor="username">
            <Input
              id="username"
              autoFocus
              autoComplete="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="planner.rao"
              required
            />
          </Field>
          <Field label="Password" htmlFor="password">
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              required
            />
          </Field>

          {error ? (
            <div className="flex items-start gap-2 rounded-xl border border-signal-red/30 bg-signal-red/10 px-3 py-2 text-sm text-signal-red">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{error}</span>
            </div>
          ) : null}

          <Button type="submit" className="w-full" size="lg" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </Button>

          <p className="text-center text-xs text-steel">
            Role-based access · approvals require MFA. Accounts are provisioned by the backend seed
            (see Member 1's fixtures).
          </p>
        </form>
      </div>
    </div>
  );
}
