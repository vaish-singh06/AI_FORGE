import { type SyntheticEvent, useState } from "react";

import {
  type SearchCredential,
  useAddSearchCredential,
  useDeleteSearchCredential,
  useSearchCredentials,
  useSearchProviders,
} from "@/api/search";

function KeyRow({ cred }: { cred: SearchCredential }) {
  const remove = useDeleteSearchCredential();
  return (
    <li className="flex flex-wrap items-baseline gap-2 rounded border p-3" data-testid="search-key">
      {cred.position !== null && (
        <span className="rounded bg-neutral-200 px-1.5 text-sm" title="Order in the fallback chain">
          {cred.position === 1 ? "Primary" : `Fallback ${String(cred.position - 1)}`}
        </span>
      )}
      <strong>{cred.label}</strong>
      <span className="text-sm text-neutral-700">
        {cred.provider_name}
        {cred.key_hint ? ` · key …${cred.key_hint}` : ""}
      </span>
      <button
        type="button"
        onClick={() => {
          if (window.confirm(`Delete the search key "${cred.label}"?`)) remove.mutate(cred.id);
        }}
        className="ml-auto text-sm text-red-700 underline"
      >
        Delete {cred.label}
      </button>
      {remove.isError && (
        <p role="alert" className="w-full text-sm text-red-700">
          {remove.error.message}
        </p>
      )}
    </li>
  );
}

/** Settings section: the user's own search API keys (M3). The first key added is tried first. */
export function SearchKeys() {
  const providers = useSearchProviders();
  const creds = useSearchCredentials();
  const add = useAddSearchCredential();
  const [provider, setProvider] = useState("");
  const [label, setLabel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const preset = providers.data?.find((p) => p.id === provider);
  const keyless = preset ? !preset.needs_key : false;

  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (!preset) return;
    add.mutate(
      { provider, label: label.trim() || preset.name, api_key: apiKey.trim() || null },
      {
        onSuccess: () => {
          setApiKey("");
          setLabel("");
        },
      },
    );
  };

  return (
    <section aria-labelledby="search-heading" className="mt-10 max-w-2xl">
      <h2 id="search-heading" className="text-lg font-semibold">
        Search providers
      </h2>
      <p className="mt-1 text-neutral-700">
        FORGE researches on the live web with your own search keys. If the first provider fails or
        finds nothing, the next one is tried. Each search costs about a cent and counts towards the
        run&apos;s cost cap.
      </p>
      {creds.data?.length === 0 && <p className="mt-2">No search keys yet.</p>}
      <ul className="mt-2 space-y-2">
        {creds.data?.map((c) => (
          <KeyRow key={c.id} cred={c} />
        ))}
      </ul>
      <form onSubmit={onSubmit} className="mt-4 space-y-3 rounded border p-4">
        <h3 className="font-semibold">Add a search key</h3>
        <div>
          <label htmlFor="search-provider" className="block text-sm font-medium">
            Search provider
          </label>
          <select
            id="search-provider"
            required
            value={provider}
            onChange={(e) => {
              setProvider(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          >
            <option value="">Choose a search provider…</option>
            {providers.data?.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="search-label" className="block text-sm font-medium">
            Label (optional)
          </label>
          <input
            id="search-label"
            maxLength={80}
            value={label}
            placeholder={preset?.name}
            onChange={(e) => {
              setLabel(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
        </div>
        {preset && (
          <div>
            <label htmlFor="search-key" className="block text-sm font-medium">
              API key{keyless ? " (optional)" : ""}
            </label>
            <input
              id="search-key"
              type="password"
              autoComplete="off"
              required={!keyless}
              maxLength={500}
              value={apiKey}
              aria-describedby="search-key-help"
              onChange={(e) => {
                setApiKey(e.target.value);
              }}
              className="mt-1 w-full rounded border border-neutral-400 p-2"
            />
            <p id="search-key-help" className="text-sm text-neutral-600">
              FORGE checks the key with one search, then stores it encrypted. It is never shown
              again.
            </p>
          </div>
        )}
        {add.isError && (
          <p role="alert" className="text-red-700">
            {add.error.message}
          </p>
        )}
        {add.isSuccess && (
          <p role="status" className="text-green-800">
            Search key saved.
          </p>
        )}
        <button
          type="submit"
          disabled={!preset || add.isPending}
          className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
        >
          {add.isPending ? "Checking key…" : "Check and save search key"}
        </button>
      </form>
    </section>
  );
}
