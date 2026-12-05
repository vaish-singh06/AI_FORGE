import { type SyntheticEvent, useState } from "react";

import {
  type Credential,
  useAddCredential,
  useCredentials,
  useDeleteCredential,
  useProviders,
  useRefreshCredential,
} from "@/api/providers";
import { SearchKeys } from "@/components/SearchKeys";
import { usePageTitle } from "@/lib/usePageTitle";

function AddKeyForm() {
  const providers = useProviders();
  const add = useAddCredential();
  const [provider, setProvider] = useState("");
  const [label, setLabel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const preset = providers.data?.find((p) => p.id === provider);

  const onSubmit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (!preset) return;
    add.mutate(
      {
        provider,
        label: label.trim() || preset.name,
        api_key: apiKey.trim() || null,
        base_url: preset.custom_url ? baseUrl.trim() || null : null,
      },
      {
        onSuccess: () => {
          setApiKey(""); // never keep the key in memory longer than needed
          setLabel("");
          setBaseUrl("");
        },
      },
    );
  };

  return (
    <form onSubmit={onSubmit} className="mt-4 max-w-2xl space-y-4 rounded border p-4">
      <h2 className="text-lg font-semibold">Add a provider key</h2>
      <div>
        <label htmlFor="provider" className="block text-sm font-medium">
          Provider
        </label>
        <select
          id="provider"
          required
          value={provider}
          onChange={(e) => {
            const next = providers.data?.find((p) => p.id === e.target.value);
            setProvider(e.target.value);
            setBaseUrl(next?.custom_url ? (next.default_base_url ?? "") : "");
          }}
          className="mt-1 w-full rounded border border-neutral-400 p-2"
        >
          <option value="">Choose a provider…</option>
          {providers.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </div>
      <div>
        <label htmlFor="label" className="block text-sm font-medium">
          Label (optional)
        </label>
        <input
          id="label"
          maxLength={80}
          value={label}
          placeholder={preset?.name}
          onChange={(e) => {
            setLabel(e.target.value);
          }}
          className="mt-1 w-full rounded border border-neutral-400 p-2"
        />
      </div>
      {preset?.custom_url && (
        <div>
          <label htmlFor="base-url" className="block text-sm font-medium">
            Base URL
          </label>
          <input
            id="base-url"
            type="url"
            required
            maxLength={300}
            value={baseUrl}
            aria-describedby="base-url-help"
            onChange={(e) => {
              setBaseUrl(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
          <p id="base-url-help" className="text-sm text-neutral-600">
            An OpenAI-compatible API root, for example http://localhost:11434/v1.
          </p>
        </div>
      )}
      {preset && (
        <div>
          <label htmlFor="api-key" className="block text-sm font-medium">
            API key{preset.needs_key ? "" : " (optional)"}
          </label>
          <input
            id="api-key"
            type="password"
            autoComplete="off"
            required={preset.needs_key}
            maxLength={500}
            value={apiKey}
            aria-describedby="api-key-help"
            onChange={(e) => {
              setApiKey(e.target.value);
            }}
            className="mt-1 w-full rounded border border-neutral-400 p-2"
          />
          <p id="api-key-help" className="text-sm text-neutral-600">
            FORGE checks the key by listing your models, then stores it encrypted. It is never shown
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
          Key saved: {add.data.models.length} models available.
        </p>
      )}
      <button
        type="submit"
        disabled={!preset || add.isPending}
        className="rounded bg-blue-700 px-3 py-2 text-white disabled:opacity-50"
      >
        {add.isPending ? "Checking key…" : "Check and save key"}
      </button>
    </form>
  );
}

function CredentialRow({ cred }: { cred: Credential }) {
  const refresh = useRefreshCredential();
  const remove = useDeleteCredential();
  return (
    <li className="rounded border p-3">
      <div className="flex flex-wrap items-baseline gap-2">
        <strong>{cred.label}</strong>
        <span className="text-sm text-neutral-700">
          {cred.provider_name}
          {cred.key_hint ? ` · key …${cred.key_hint}` : ""}
          {cred.base_url ? ` · ${cred.base_url}` : ""}
        </span>
        <span
          className={`text-sm font-medium ${cred.status === "valid" ? "text-green-800" : "text-red-700"}`}
        >
          {cred.status === "valid" ? "Valid" : "Invalid"}
        </span>
        <span className="ml-auto flex gap-2">
          <button
            type="button"
            onClick={() => {
              refresh.mutate(cred.id);
            }}
            disabled={refresh.isPending}
            className="text-sm underline"
          >
            Recheck {cred.label}
          </button>
          <button
            type="button"
            onClick={() => {
              if (window.confirm(`Delete the key "${cred.label}"?`)) remove.mutate(cred.id);
            }}
            className="text-sm text-red-700 underline"
          >
            Delete {cred.label}
          </button>
        </span>
      </div>
      <details className="mt-2">
        <summary className="cursor-pointer text-sm">{cred.models.length} models</summary>
        <ul className="mt-1 max-h-48 overflow-y-auto text-sm">
          {cred.models.map((m) => (
            <li key={m.id}>
              <span className="font-mono">{m.id}</span>
              {m.price_input_per_mtok !== null && (
                <span className="text-neutral-600">
                  {" "}
                  · ${m.price_input_per_mtok} / ${m.price_output_per_mtok} per M tokens
                </span>
              )}
            </li>
          ))}
        </ul>
      </details>
      {(refresh.isError || remove.isError) && (
        <p role="alert" className="mt-1 text-sm text-red-700">
          {(refresh.error ?? remove.error)?.message}
        </p>
      )}
    </li>
  );
}

export function ProvidersPage() {
  usePageTitle("Model providers");
  const creds = useCredentials();
  return (
    <>
      <h1 className="text-2xl font-semibold">Model providers</h1>
      <p className="mt-2 max-w-2xl text-neutral-700">
        FORGE works with any provider. Add your own key, then choose a model when you start a run.
        Runs are charged to your provider account.
      </p>
      <section aria-labelledby="keys-heading" className="mt-6">
        <h2 id="keys-heading" className="text-lg font-semibold">
          Your keys
        </h2>
        {creds.data?.length === 0 && <p className="mt-2">No keys yet.</p>}
        <ul className="mt-2 space-y-2">
          {creds.data?.map((c) => (
            <CredentialRow key={c.id} cred={c} />
          ))}
        </ul>
      </section>
      <AddKeyForm />
      <SearchKeys />
    </>
  );
}
