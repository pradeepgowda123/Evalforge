import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Activity } from "lucide-react";
import { toast } from "sonner";
import { Button, Input, Label } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { ApiError } from "@/lib/api";

export function AuthPage() {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [orgName, setOrgName] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const { login, register } = useAuth();
  const navigate = useNavigate();

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      if (mode === "login") {
        await login(email.trim(), password);
      } else {
        await register({
          email: email.trim(),
          password,
          full_name: fullName.trim(),
          organization_name: orgName.trim(),
        });
      }
      navigate("/projects");
    } catch (err) {
      const msg = err instanceof ApiError ? err.message : "Authentication failed";
      setError(msg);
      toast.error(msg);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-[#09090b] px-4">
      <div className="w-full max-w-sm rounded-md border border-zinc-800 bg-[#0f0f12] p-6">
        <div className="mb-5 flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded border border-zinc-700 bg-zinc-900">
            <Activity className="h-3.5 w-3.5 text-zinc-100" />
          </span>
          <span className="text-sm font-semibold tracking-tight text-zinc-100">EvalForge</span>
        </div>

        <h1 className="text-base font-semibold text-zinc-100">
          {mode === "login" ? "Sign in" : "Create workspace"}
        </h1>
        <p className="mt-1 text-xs text-zinc-500">
          {mode === "login"
            ? "LLM and RAG evaluation engine."
            : "Creates a new isolated organization and admin user."}
        </p>

        <form onSubmit={onSubmit} className="mt-5 space-y-3">
          {mode === "register" && (
            <>
              <div>
                <Label htmlFor="org">Organization</Label>
                <Input
                  id="org"
                  required
                  value={orgName}
                  onChange={(e) => setOrgName(e.target.value)}
                  placeholder="Acme AI"
                />
              </div>
              <div>
                <Label htmlFor="full-name">Full name</Label>
                <Input
                  id="full-name"
                  value={fullName}
                  onChange={(e) => setFullName(e.target.value)}
                  placeholder="Alex Rivera"
                />
              </div>
            </>
          )}

          <div>
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="demo@evalforge.dev"
            />
          </div>

          <div>
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              required
              minLength={mode === "register" ? 8 : 1}
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
            />
          </div>

          {error && (
            <div className="rounded border border-rose-900/70 bg-rose-950/40 px-2.5 py-1.5 text-xs text-rose-300">
              {error}
            </div>
          )}

          <Button type="submit" variant="primary" size="lg" className="w-full" disabled={submitting}>
            {submitting
              ? mode === "login"
                ? "Signing in…"
                : "Creating workspace…"
              : mode === "login"
              ? "Sign in"
              : "Create account"}
          </Button>
        </form>

        {mode === "login" && (
          <div className="mt-4 rounded border border-zinc-800/80 bg-zinc-950/70 px-3 py-2 text-[11px] text-zinc-400">
            <div className="font-medium text-zinc-300">Seeded demo account (MockJudge)</div>
            <div className="mt-0.5 font-mono text-zinc-500">
              demo@evalforge.dev / see README.md
            </div>
          </div>
        )}

        <div className="mt-4 text-center text-xs text-zinc-500">
          {mode === "login" ? (
            <>
              No workspace?{" "}
              <button
                type="button"
                onClick={() => {
                  setMode("register");
                  setError(null);
                }}
                className="text-zinc-200 underline underline-offset-2 hover:text-white"
              >
                Register
              </button>
            </>
          ) : (
            <>
              Already have an account?{" "}
              <button
                type="button"
                onClick={() => {
                  setMode("login");
                  setError(null);
                }}
                className="text-zinc-200 underline underline-offset-2 hover:text-white"
              >
                Sign in
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
