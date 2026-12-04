import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router";

import { useMe } from "@/api/auth";

/** Renders children for signed-in users; sends everyone else to the sign-in page. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const me = useMe();
  const location = useLocation();
  if (me.isPending) return <p role="status">Loading…</p>;
  if (me.isError) return <p role="alert">Could not check your session. Try again later.</p>;
  if (!me.data) {
    const next = encodeURIComponent(location.pathname);
    return <Navigate to={`/login?next=${next}`} replace />;
  }
  return <>{children}</>;
}
