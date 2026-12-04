import { type SyntheticEvent, useState } from "react";
import { Navigate, useSearchParams } from "react-router";

import { useLogin, useMe } from "@/api/auth";
import { usePageTitle } from "@/lib/usePageTitle";

/** Only same-site paths are allowed as a post-login destination (no open redirect). */
export function safeNext(next: string | null): string {
  return next?.startsWith("/") && !next.startsWith("//") ? next : "/";
}

export function LoginPage() {
  usePageTitle("Sign in");
  const [params] = useSearchParams();
  const me = useMe();
  const login = useLogin();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  if (me.data || login.isSuccess) return <Navigate to={safeNext(params.get("next"))} replace />;

  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    login.mutate({ email, password });
  };
  return (
    <div className="mx-auto max-w-sm">
      <h1 className="text-2xl font-semibold">Sign in</h1>
      <form onSubmit={onSubmit} className="mt-6 space-y-4" noValidate>
        <div>
          <label htmlFor="email" className="block text-sm font-medium">
            Email
          </label>
          <input
            id="email"
            type="email"
            autoComplete="username"
            required
            value={email}
            onChange={(e) => {
              setEmail(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
        </div>
        <div>
          <label htmlFor="password" className="block text-sm font-medium">
            Password
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            required
            value={password}
            onChange={(e) => {
              setPassword(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
        </div>
        {login.isError && (
          <p role="alert" className="text-red-700">
            {login.error.message}
          </p>
        )}
        <button
          type="submit"
          disabled={login.isPending}
          className="w-full rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          {login.isPending ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
