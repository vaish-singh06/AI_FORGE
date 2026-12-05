import { Link, Outlet, Route, Routes } from "react-router";

import { useLogout, useMe } from "@/api/auth";
import { HealthStatus } from "@/components/HealthStatus";
import { RequireAuth } from "@/components/RequireAuth";
import { usePageTitle } from "@/lib/usePageTitle";
import { BriefPage } from "@/pages/BriefPage";
import { ClarifyPage } from "@/pages/ClarifyPage";
import { DashboardPage } from "@/pages/DashboardPage";
import { LoginPage } from "@/pages/LoginPage";
import { NewIdeaPage } from "@/pages/NewIdeaPage";
import { ProvidersPage } from "@/pages/ProvidersPage";
import { RunPage } from "@/pages/RunPage";
import { EvidencePage } from "@/pages/EvidencePage";
import { SourcesPage } from "@/pages/SourcesPage";

function Layout() {
  const me = useMe();
  const logout = useLogout();
  return (
    <div className="flex min-h-screen flex-col bg-white text-neutral-900">
      <header className="border-b border-neutral-200">
        <nav aria-label="Main" className="mx-auto flex max-w-4xl items-center gap-4 px-4 py-3">
          <Link to="/" className="font-semibold">
            FORGE
          </Link>
          {me.data && (
            <>
              <Link to="/new" className="text-sm underline">
                New idea
              </Link>
              <Link to="/settings/providers" className="text-sm underline">
                Model providers
              </Link>
              <span className="ml-auto text-sm text-neutral-700">{me.data.display_name}</span>
              <button
                type="button"
                onClick={() => {
                  logout.mutate();
                }}
                className="text-sm underline"
              >
                Sign out
              </button>
            </>
          )}
        </nav>
      </header>
      <main id="main" className="mx-auto w-full max-w-4xl flex-1 px-4 py-8">
        <Outlet />
      </main>
      <footer className="border-t border-neutral-200">
        <div className="mx-auto max-w-4xl px-4 py-2 text-sm">
          <HealthStatus />
        </div>
      </footer>
    </div>
  );
}

export function NotFound() {
  usePageTitle("Not found");
  return (
    <>
      <h1 className="text-2xl font-semibold">Page not found</h1>
      <p className="mt-2">
        <Link to="/" className="underline">
          Go to the home page
        </Link>
      </p>
    </>
  );
}

const guard = (page: React.ReactNode) => <RequireAuth>{page}</RequireAuth>;

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="login" element={<LoginPage />} />
        <Route index element={guard(<DashboardPage />)} />
        <Route path="new" element={guard(<NewIdeaPage />)} />
        <Route path="runs/:runId" element={guard(<RunPage />)} />
        <Route path="runs/:runId/clarify" element={guard(<ClarifyPage />)} />
        <Route path="runs/:runId/brief" element={guard(<BriefPage />)} />
        <Route path="runs/:runId/sources" element={guard(<SourcesPage />)} />
        <Route path="runs/:runId/evidence" element={guard(<EvidencePage />)} />
        <Route path="settings/providers" element={guard(<ProvidersPage />)} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
