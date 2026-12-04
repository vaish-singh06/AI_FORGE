import { z } from "zod";

/**
 * Frontend configuration, validated at startup.
 *
 * SECURITY: every VITE_* variable is baked into the public JavaScript bundle.
 * Never put a secret (API key, token, password) in a VITE_* variable.
 */
const ConfigSchema = z.object({
  // Empty means "same origin" — the dev proxy (or Nginx in production) forwards /api.
  apiBaseUrl: z.union([z.literal(""), z.url()]).default(""),
});

export type AppConfig = z.infer<typeof ConfigSchema>;

export function loadConfig(env: Record<string, string | undefined>): AppConfig {
  return ConfigSchema.parse({ apiBaseUrl: env["VITE_API_BASE_URL"] ?? "" });
}

export const config: AppConfig = loadConfig(import.meta.env);
