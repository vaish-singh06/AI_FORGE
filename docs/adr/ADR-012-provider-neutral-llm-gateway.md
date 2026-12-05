# ADR-012: Provider-neutral LLM gateway with bring-your-own-key

- **Status:** Accepted (M1, P10–P11)
- **Date:** 2026-12-05
- **Supersedes:** the "LLM gateway" section of ADR-011. ADR-011's worker section still applies.

## Context
ADR-011 tied FORGE to one vendor. The gateway imported only the Anthropic SDK. Prompts named a Claude model,
prices covered three Claude models, and the server used one `ANTHROPIC_API_KEY` for everybody.
The product decision is that FORGE must not depend on one model or one provider:
- a user picks a provider (Anthropic, OpenAI, xAI Grok, Gemini, Groq, Mistral, DeepSeek, OpenRouter, a local
  model through Ollama, or any OpenAI-compatible endpoint);
- they paste their own key; FORGE validates it and lists the models that key can use;
- every run uses the model the user chose.

## Decision

### 1. One neutral request, one adapter per API family
- The gateway builds a provider-neutral `LLMRequest`: system text, messages, untrusted documents,
  `max_tokens`, an optional JSON Schema and an effort hint.
- An adapter turns it into a provider call and returns a neutral `ProviderResponse`. The response holds the
  text, a normalised stop reason (`end`, `max_tokens`, `refusal`, `other`) and token usage.
- There are two adapters. They cover almost every provider:
  - `anthropic`: the Anthropic Messages API through the official SDK. It keeps native document blocks,
    adaptive thinking and structured output.
  - `openai_compatible`: `GET /models` and `POST /chat/completions` over `httpx`. It is used by OpenAI,
    xAI, Gemini (its OpenAI-compatible endpoint), Groq, Mistral, DeepSeek, OpenRouter, Together, Ollama and
    custom endpoints.
- Providers are **presets** in a code catalogue (`gateway/providers/catalog.py`). A preset holds an id, a name,
  an adapter, a base URL, and whether a key is needed. Adding a compatible provider is one catalogue entry.
- Vendor SDKs may only be imported in `forge/gateway/providers/` (Ruff `TID251`).
- **Capability differences are handled in the gateway, not in agents.**
  - Documents go as native blocks where supported. Otherwise they are inlined between
    `<document title="…">` delimiters, still marked as untrusted data.
  - JSON output: native schema mode where the preset supports it. Otherwise the schema goes in the system
    prompt. Pydantic validates the result either way, as before.
  - Citations are an Anthropic-only feature in M1. ADR-008's own claim checker (M4) must not assume them.

### 2. Bring-your-own-key
- New table `provider_credentials`, scoped to one user: provider, label, optional base URL,
  **encrypted key**, the last 4 characters as a hint, status, validation time and the model list.
- Encryption: AES-256-GCM (`cryptography`), with a random 96-bit nonce per secret. The associated data
  binds the ciphertext to `user_id` and `provider`. The master key is `CREDENTIAL_ENCRYPTION_KEY`
  (32 random bytes, base64) and comes from the environment or a secret store, never the database.
  Rotation: re-encrypt with a new key (planned CLI, M11).
- The API never returns a key, only the hint. Keys are redacted from logs, as before.
- **Validation:** when a credential is saved, the adapter lists models with the key. Any auth error, network
  error or empty list is refused with 422, and nothing is stored. "Refresh" re-validates the key and reloads
  the model list.
- **SSRF:** preset base URLs are fixed. A user-supplied base URL (presets `custom` and `ollama`) must be
  `https`, or `http` to a host in `CUSTOM_PROVIDER_HOSTS`. That list defaults to local hosts only. Private and
  metadata addresses are refused unless listed explicitly. Redirects are not followed. Requests time out.
- The server-wide `ANTHROPIC_API_KEY` is removed. CI and stub/replay modes need no key at all.

### 3. The model is chosen per run, and prices go with it
- Starting a run in `live` or `record` mode requires a credential and a model. The run stores a snapshot:
  `credential_id`, `provider`, `model`, input and output price per million tokens. The run can be costed
  and audited even if the catalogue or the credential changes later.
- Prices: the catalogue holds known prices for some models. Each entry is marked `verify`, with the date it
  was last checked. For a model without a known price, the user must enter one when starting the run;
  otherwise the cost cap (ADR-001) cannot be enforced. Local providers default to price 0.
- The budget check before each call (ADR-001, AC-M1.5) uses the run's prices. `llm_calls` gains a
  `provider` column.
- Prompts no longer name a model. Front matter: `version, max_tokens, effort, description`. Effort is a hint
  that adapters map where the provider supports it.
- Replay fixtures are keyed by the full neutral request plus the provider and model, so a recording from one
  model never replays for another.

## Consequences
- Agents in M2 onward call `Gateway.call(agent, messages, run_id=…)` and never see provider details.
  **This must be in place before any M2 agent makes a real call.**
- Output quality now depends on the user's model. The evaluation protocol (ADR-006) must record the
  provider and model for every result. The baseline comparison uses one fixed model per study.
- Security work grows: secret storage, key rotation, SSRF on custom URLs. See threat T12 and T3.
- Some features degrade on weaker models (no native documents, no schema mode). The gateway still validates
  every output, so failures are explicit (`LLMSchemaError`), never silent.

## Alternatives considered
- **A third-party multi-provider library (LiteLLM and similar):** large dependency surface and fast-moving
  pricing data. We need two API shapes and want control over secrets and SSRF.
- **Server-wide keys only:** simpler, but against the product decision. It would also put all users' costs on
  one account.
