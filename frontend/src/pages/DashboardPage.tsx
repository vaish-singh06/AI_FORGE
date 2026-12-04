import { Link } from "react-router";

import { useProjects } from "@/api/runs";
import { usePageTitle } from "@/lib/usePageTitle";

export function DashboardPage() {
  usePageTitle("Projects");
  const projects = useProjects();
  return (
    <>
      <div className="flex items-center justify-between">
        <h1 className="text-2xl font-semibold">Your projects</h1>
        <Link to="/new" className="rounded bg-blue-700 px-3 py-1.5 text-white">
          New idea
        </Link>
      </div>
      {projects.isPending && <p role="status">Loading…</p>}
      {projects.isError && <p role="alert">Could not load projects.</p>}
      {projects.data?.length === 0 && (
        <p className="mt-6 text-neutral-700">No projects yet. Start with a new idea.</p>
      )}
      <ul className="mt-6 divide-y divide-neutral-200">
        {projects.data?.map((p) => (
          <li key={p.id} className="py-3">
            <p className="font-medium">{p.title}</p>
            <p className="line-clamp-2 text-sm text-neutral-700">{p.idea_text}</p>
            {p.latest_run && (
              <Link to={`/runs/${p.latest_run.id}`} className="text-sm text-blue-800 underline">
                Latest run: {p.latest_run.state}
              </Link>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}
