import { type SyntheticEvent, useState } from "react";
import { Link, Navigate } from "react-router";

import { useCredentials } from "@/api/providers";
import { type RunChoice, useStartIdea } from "@/api/runs";
import { usePageTitle } from "@/lib/usePageTitle";

export function NewIdeaPage() {
  usePageTitle("New idea");
  const start = useStartIdea();
  const [title, setTitle] = useState("");
  const [idea, setIdea] = useState("");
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
  if (start.data) return <Navigate to={`/runs/${start.data.id}`} />;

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
    start.mutate({ title: title.trim(), idea_text: idea.trim(), run });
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
