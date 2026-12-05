import { useState } from "react";

import { type InputItem, useInputMutations, useInputs } from "@/api/intake";

export const MAX_LINKS = 5;
export const MAX_FILES = 3;
export const FILE_MAX_BYTES = 10 * 1024 * 1024;
const FILE_TYPES = [".pdf", ".txt", ".md"];
export const FILE_ACCEPT = "application/pdf,text/plain,text/markdown,.pdf,.txt,.md";

/** Browser-side check before upload; the server checks again (magic bytes, size, pages). */
export function fileProblem(file: File): string | null {
  const name = file.name.toLowerCase();
  if (!FILE_TYPES.some((ext) => name.endsWith(ext))) {
    return `${file.name}: only PDF, .txt and .md files are accepted.`;
  }
  if (file.size > FILE_MAX_BYTES) return `${file.name}: files must be 10 MB or smaller.`;
  if (file.size === 0) return `${file.name}: the file is empty.`;
  return null;
}

const KIND = new Map([
  ["text", "Idea text"],
  ["link", "Web page"],
  ["file", "File"],
]);

function InputRow({ item, onRemove }: { item: InputItem; onRemove?: () => void }) {
  return (
    <li className="rounded border border-neutral-300 p-3" data-testid="input-row">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-neutral-600">{KIND.get(item.kind) ?? item.kind}</span>
        <strong className="break-all">{item.name}</strong>
        <span className="rounded bg-green-100 px-1.5 text-xs text-green-900">{item.status}</span>
        {item.truncated && (
          <span className="rounded bg-amber-100 px-1.5 text-xs text-amber-900">
            shortened to fit ({item.included_tokens} of {item.tokens} tokens)
          </span>
        )}
        {onRemove && (
          <button
            type="button"
            onClick={onRemove}
            aria-label={`Remove ${item.name}`}
            className="ml-auto text-sm underline"
          >
            Remove
          </button>
        )}
      </div>
      <p className="mt-1 line-clamp-2 text-sm text-neutral-700">{item.preview}</p>
    </li>
  );
}

/** The idea's material while the run is a Draft: add links/files, see status, then start. */
export function InputsPanel({ runId, refused = [] }: { runId: string; refused?: string[] }) {
  const inputs = useInputs(runId);
  const m = useInputMutations(runId);
  const [url, setUrl] = useState("");
  const [problems, setProblems] = useState<string[]>(refused);

  if (inputs.isPending) return <p role="status">Loading inputs…</p>;
  if (inputs.isError) return <p role="alert">{inputs.error.message}</p>;
  const items = inputs.data.inputs;
  const links = items.filter((i) => i.kind === "link").length;
  const files = items.filter((i) => i.kind === "file").length;
  const busy = m.addLink.isPending || m.addFile.isPending || m.begin.isPending;
  const report = (e: Error) => {
    setProblems((p) => [...p, e.message]);
  };

  return (
    <section aria-labelledby="inputs-heading" className="space-y-3">
      <h2 id="inputs-heading" className="text-lg font-semibold">
        Your material
      </h2>
      <p className="text-sm text-neutral-700">
        Add up to {MAX_LINKS} web pages and {MAX_FILES} files (PDF, .txt or .md, 10 MB each), then
        start. Used {inputs.data.budget.used_tokens} of {inputs.data.budget.limit_tokens} tokens.
      </p>
      {problems.length > 0 && (
        <ul role="alert" className="space-y-1 text-red-700">
          {problems.map((p, i) => (
            <li key={`problem-${String(i)}`}>{p}</li>
          ))}
        </ul>
      )}
      <ul className="space-y-2">
        {items.map((item) => (
          <InputRow
            key={item.id}
            item={item}
            onRemove={
              item.kind === "text"
                ? undefined
                : () => {
                    m.remove.mutate(item.id);
                  }
            }
          />
        ))}
      </ul>
      <form
        className="flex gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          m.addLink.mutate(url.trim(), {
            onSuccess: () => {
              setUrl("");
            },
            onError: report,
          });
        }}
      >
        <label htmlFor="add-link" className="sr-only">
          Web page address
        </label>
        <input
          id="add-link"
          type="url"
          required
          maxLength={2000}
          placeholder="https://…"
          value={url}
          disabled={links >= MAX_LINKS}
          onChange={(e) => {
            setUrl(e.target.value);
          }}
          className="w-full rounded border border-neutral-400 p-2"
        />
        <button
          type="submit"
          disabled={busy || links >= MAX_LINKS || !url.trim()}
          className="rounded border border-neutral-600 px-3 disabled:opacity-50"
        >
          {m.addLink.isPending ? "Fetching…" : "Add link"}
        </button>
      </form>
      <div>
        <label htmlFor="add-file" className="block text-sm font-medium">
          Add a file
        </label>
        <input
          id="add-file"
          type="file"
          accept={FILE_ACCEPT}
          disabled={busy || files >= MAX_FILES}
          onChange={(e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            const problem = fileProblem(file);
            if (problem) {
              setProblems((p) => [...p, problem]);
              return;
            }
            m.addFile.mutate(file, { onError: report });
          }}
          className="mt-1 text-sm"
        />
        {m.addFile.isPending && <p role="status">Reading the file…</p>}
      </div>
      {m.begin.isError && (
        <p role="alert" className="text-red-700">
          {m.begin.error.message}
        </p>
      )}
      <button
        type="button"
        disabled={busy}
        onClick={() => {
          m.begin.mutate();
        }}
        className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
      >
        {m.begin.isPending ? "Starting…" : "Start run"}
      </button>
    </section>
  );
}
