import { useEffect } from "react";
import { Link, Outlet, Route, Routes } from "react-router";

import { HealthStatus } from "@/components/HealthStatus";

function usePageTitle(title: string) {
  useEffect(() => {
    document.title = `${title} · FORGE`;
  }, [title]);
}

function Layout() {
  return (
    <div className="min-h-screen bg-white text-neutral-900">
      <header className="border-b border-neutral-200">
        <nav aria-label="Main" className="mx-auto flex max-w-4xl items-center gap-4 px-4 py-3">
          <Link to="/" className="font-semibold">
            FORGE
          </Link>
        </nav>
      </header>
      <main id="main" className="mx-auto max-w-4xl px-4 py-8">
        <Outlet />
      </main>
    </div>
  );
}

export function Home() {
  usePageTitle("Home");
  return (
    <>
      <h1 className="text-3xl font-semibold">FORGE</h1>
      <p className="mt-2 text-neutral-700">
        From a raw idea to researched documents and a build plan.
      </p>
      <div className="mt-6">
        <HealthStatus />
      </div>
    </>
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

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Home />} />
        <Route path="*" element={<NotFound />} />
      </Route>
    </Routes>
  );
}
