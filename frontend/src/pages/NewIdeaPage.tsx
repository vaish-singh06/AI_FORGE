import { useMutation, useQueryClient } from "@tanstack/react-query";
import { type SyntheticEvent, useState } from "react";
import { Link, Navigate } from "react-router";

import { addFile, addLink, createDraft } from "@/api/intake";
import { useCredentials } from "@/api/providers";
import { type RunChoice, unwrap } from "@/api/runs";
import { FILE_ACCEPT, MAX_FILES, MAX_LINKS, fileProblem } from "@/components/InputsPanel";
import { api } from "@/lib/http";
import { usePageTitle } from "@/lib/usePageTitle";

const IDEA_MAX = 20_000;

interface Idea {
  title: string;
  idea_text: string;
  run?: RunChoice;
  links: string[];
  files: File[];
}

/** Create a Draft run, add its links and files, and start it if nothing was refused. */
function useStartIdea() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ links, files, ...body }: Idea) => {
      const run = await createDraft(body);
      const refused: string[] = [];
      for (const url of links) {
        await addLink(run.id, url).catch((e: unknown) => {
          refused.push(`${url}: ${e instanceof Error ? e.message : String(e)}`);
        });
      }
      for (const file of files) {
        await addFile(run.id, file).catch((e: unknown) => {
          refused.push(`${file.name}: ${e instanceof Error ? e.message : String(e)}`);
        });
      }
      if (refused.length === 0) {
        await unwrap(
          api.POST("/api/v1/runs/{run_id}/start", { params: { path: { run_id: run.id } } }),
        );
      }
      return { id: run.id, refused };
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["projects"] }),
  });
}

export function NewIdeaPage() {
  usePageTitle("New idea");
  const start = useStartIdea();
  const [title, setTitle] = useState("");
  const [idea, setIdea] = useState("");
  const [links, setLinks] = useState<string[]>([]);
  const [linkDraft, setLinkDraft] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [fileErrors, setFileErrors] = useState<string[]>([]);
  const creds = useCredentials();
  const usable = (creds.data ?? []).filter((c) => c.status === "valid" && c.models.length > 0);
  const [credId, setCredId] = useState<string | null>(null);
  const [modelId, setModelId] = useState("");
  const [priceIn, setPriceIn] = useState("");
  const [priceOut, setPriceOut] = useState("");
  // Default to the user's first valid key; "" means "no model" (stub/test runs).
  const cred = usable.find((c) => c.id === (credId ?? usable[0]?.id));
  const model = cred?.models.find((m) => m.id === modelId) ?? cred?.models[0];
  const needsPrice = model?.price_input_per_mtok === null;
  if (start.data) {
    return <Navigate to={`/runs/${start.data.id}`} state={{ refused: start.data.refused }} />;
  }

  const tooShort = idea.trim().length < 20;
  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (tooShort || !title.trim()) return;
    let run: RunChoice | undefined;
    if (cred && model) {
      run = { credential_id: cred.id, model: model.id };
      if (needsPrice) {
        run.price_input_per_mtok = priceIn;
        run.price_output_per_mtok = priceOut;
      }
    }
    start.mutate({ title: title.trim(), idea_text: idea.trim(), run, links, files });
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
            Describe your idea (20–20,000 characters)
          </label>
          <textarea
            id="idea"
            required
            minLength={20}
            maxLength={IDEA_MAX}
            rows={6}
            value={idea}
            aria-describedby="idea-help"
            onChange={(e) => {
              setIdea(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
          <p id="idea-help" className="text-sm text-neutral-600">
            {idea.trim().length}/{IDEA_MAX} characters
          </p>
        </div>
        <fieldset className="space-y-2 rounded border p-3">
          <legend className="px-1 text-sm font-medium">
            Web pages about the idea (optional, up to {MAX_LINKS})
          </legend>
          <ul className="space-y-1">
            {links.map((l, i) => (
              <li key={l} className="flex items-center gap-2 text-sm">
                <span className="break-all">{l}</span>
                <button
                  type="button"
                  aria-label={`Remove link ${String(i + 1)}`}
                  onClick={() => {
                    setLinks(links.filter((x) => x !== l));
                  }}
                  className="underline"
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
          <div className="flex gap-2">
            <label htmlFor="link" className="sr-only">
              Web page address
            </label>
            <input
              id="link"
              type="url"
              maxLength={2000}
              placeholder="https://…"
              value={linkDraft}
              disabled={links.length >= MAX_LINKS}
              onChange={(e) => {
                setLinkDraft(e.target.value);
              }}
              className="w-full rounded border border-neutral-400 p-2"
            />
            <button
              type="button"
              disabled={
                links.length >= MAX_LINKS ||
                !/^https?:\/\/\S+$/i.test(linkDraft.trim()) ||
                links.includes(linkDraft.trim())
              }
              onClick={() => {
                setLinks([...links, linkDraft.trim()]);
                setLinkDraft("");
              }}
              className="rounded border border-neutral-600 px-3 disabled:opacity-50"
            >
              Add link
            </button>
          </div>
        </fieldset>
        <div>
          <label htmlFor="files" className="block text-sm font-medium">
            Files (optional, up to {MAX_FILES}: PDF, .txt or .md, 10 MB each)
          </label>
          <input
            id="files"
            type="file"
            multiple
            accept={FILE_ACCEPT}
            onChange={(e) => {
              const picked = Array.from(e.target.files ?? []);
              const errors = picked.map(fileProblem).filter((x): x is string => x !== null);
              const ok = picked.filter((f) => fileProblem(f) === null);
              const next = [...files, ...ok].slice(0, MAX_FILES);
              if (files.length + ok.length > MAX_FILES) {
                errors.push(`Only ${String(MAX_FILES)} files can be added.`);
              }
              setFiles(next);
              setFileErrors(errors);
              e.target.value = "";
            }}
            className="mt-1 text-sm"
          />
          {fileErrors.length > 0 && (
            <ul role="alert" className="mt-1 text-sm text-red-700">
              {fileErrors.map((m) => (
                <li key={m}>{m}</li>
              ))}
            </ul>
          )}
          <ul className="mt-1 space-y-1 text-sm">
            {files.map((f, i) => (
              <li key={`${f.name}-${String(i)}`} className="flex gap-2">
                {f.name}
                <button
                  type="button"
                  aria-label={`Remove file ${f.name}`}
                  onClick={() => {
                    setFiles(files.filter((_, j) => j !== i));
                  }}
                  className="underline"
                >
                  Remove
                </button>
              </li>
            ))}
          </ul>
        </div>
        <fieldset className="space-y-3 rounded border p-3">
          <legend className="px-1 text-sm font-medium">Model</legend>
          {usable.length === 0 ? (
            <p className="text-sm text-neutral-700">
              No provider keys yet.{" "}
              <Link to="/settings/providers" className="underline">
                Add a key
              </Link>{" "}
              to use a real model; without one the run uses test stubs.
            </p>
          ) : (
            <>
              <div>
                <label htmlFor="credential" className="block text-sm font-medium">
                  Provider key
                </label>
                <select
                  id="credential"
                  value={cred?.id ?? ""}
                  onChange={(e) => {
                    setCredId(e.target.value);
                    setModelId("");
                  }}
                  className="mt-1 w-full rounded border border-neutral-400 p-2"
                >
                  {usable.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} ({c.provider_name})
                    </option>
                  ))}
                  <option value="">No model (test stubs)</option>
                </select>
              </div>
              {cred && (
                <div>
                  <label htmlFor="model" className="block text-sm font-medium">
                    Model
                  </label>
                  <select
                    id="model"
                    value={model?.id ?? ""}
                    onChange={(e) => {
                      setModelId(e.target.value);
                    }}
                    className="mt-1 w-full rounded border border-neutral-400 p-2"
                  >
                    {cred.models.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              {needsPrice && (
                <div className="grid grid-cols-2 gap-3">
                  <p id="price-help" className="col-span-2 text-sm text-neutral-700">
                    FORGE does not know this model&apos;s price. Enter it from your provider&apos;s
                    pricing page (USD per million tokens) so the cost cap can be enforced.
                  </p>
                  <div>
                    <label htmlFor="price-in" className="block text-sm font-medium">
                      Input price
                    </label>
                    <input
                      id="price-in"
                      type="number"
                      min="0"
                      step="any"
                      required
                      value={priceIn}
                      aria-describedby="price-help"
                      onChange={(e) => {
                        setPriceIn(e.target.value);
                      }}
                      className="mt-1 w-full rounded border border-neutral-400 p-2"
                    />
                  </div>
                  <div>
                    <label htmlFor="price-out" className="block text-sm font-medium">
                      Output price
                    </label>
                    <input
                      id="price-out"
                      type="number"
                      min="0"
                      step="any"
                      required
                      value={priceOut}
                      aria-describedby="price-help"
                      onChange={(e) => {
                        setPriceOut(e.target.value);
                      }}
                      className="mt-1 w-full rounded border border-neutral-400 p-2"
                    />
                  </div>
                </div>
              )}
            </>
          )}
        </fieldset>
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
