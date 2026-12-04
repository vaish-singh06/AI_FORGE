import { type SyntheticEvent, useState } from "react";
import { Navigate } from "react-router";

import { useStartIdea } from "@/api/runs";
import { usePageTitle } from "@/lib/usePageTitle";

export function NewIdeaPage() {
  usePageTitle("New idea");
  const start = useStartIdea();
  const [title, setTitle] = useState("");
  const [idea, setIdea] = useState("");
  if (start.data) return <Navigate to={`/runs/${start.data.id}`} />;

  const tooShort = idea.trim().length < 20;
  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (!tooShort && title.trim()) start.mutate({ title: title.trim(), idea_text: idea.trim() });
  };
  return (
    <>
      <h1 className="text-2xl font-semibold">New idea</h1>
      <form onSubmit={onSubmit} className="mt-6 max-w-2xl space-y-4">
        <div>
          <label htmlFor="title" className="block text-sm font-medium">
            Project title
          </label>
          <input
            id="title"
            required
            maxLength={200}
            value={title}
            onChange={(e) => {
              setTitle(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
        </div>
        <div>
          <label htmlFor="idea" className="block text-sm font-medium">
            Describe your idea (20–4000 characters)
          </label>
          <textarea
            id="idea"
            required
            minLength={20}
            maxLength={4000}
            rows={6}
            value={idea}
            aria-describedby="idea-help"
            onChange={(e) => {
              setIdea(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
          <p id="idea-help" className="text-sm text-neutral-600">
            {idea.trim().length}/4000 characters
          </p>
        </div>
        {start.isError && (
          <p role="alert" className="text-red-700">
            {start.error.message}
          </p>
        )}
        <button
          type="submit"
          disabled={start.isPending || tooShort || !title.trim()}
          className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          {start.isPending ? "Starting…" : "Start run"}
        </button>
      </form>
    </>
  );
}
