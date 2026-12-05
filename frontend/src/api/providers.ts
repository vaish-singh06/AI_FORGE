import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { api, toApiError } from "@/lib/http";

export type Provider = components["schemas"]["ProviderOut"];
export type Credential = components["schemas"]["CredentialOut"];
export type ModelOption = components["schemas"]["ModelOut"];

async function unwrap<T>(
  p: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  const { data, error, response } = await p;
  if (data !== undefined && response.ok) return data;
  throw toApiError(response.status, error);
}

export function useProviders() {
  return useQuery({
    queryKey: ["providers"],
    queryFn: () => unwrap(api.GET("/api/v1/providers")),
    staleTime: Infinity,
  });
}

export function useCredentials() {
  return useQuery({
    queryKey: ["credentials"],
    queryFn: () => unwrap(api.GET("/api/v1/credentials")),
  });
}

export interface NewCredential {
  provider: string;
  label: string;
  api_key: string | null;
  base_url: string | null;
}

export function useAddCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: NewCredential) => unwrap(api.POST("/api/v1/credentials", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["credentials"] }),
  });
}

export function useRefreshCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      unwrap(
        api.POST("/api/v1/credentials/{credential_id}/refresh", {
          params: { path: { credential_id: id } },
        }),
      ),
    onSettled: () => qc.invalidateQueries({ queryKey: ["credentials"] }),
  });
}

export function useDeleteCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const { error, response } = await api.DELETE("/api/v1/credentials/{credential_id}", {
        params: { path: { credential_id: id } },
      });
      if (!response.ok) throw toApiError(response.status, error);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["credentials"] }),
  });
}
