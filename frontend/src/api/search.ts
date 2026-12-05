import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { unwrap } from "@/api/runs";
import type { components } from "@/api/schema";
import { api, toApiError } from "@/lib/http";

export type SearchProvider = components["schemas"]["SearchProviderOut"];
export type SearchCredential = components["schemas"]["SearchCredentialOut"];
export type SearchOut = components["schemas"]["SearchOut"];
export type SearchIn = components["schemas"]["SearchIn"];

export function useSearchProviders() {
  return useQuery({
    queryKey: ["search-providers"],
    queryFn: () => unwrap(api.GET("/api/v1/search/providers")),
    staleTime: Infinity,
  });
}

export function useSearchCredentials() {
  return useQuery({
    queryKey: ["search-credentials"],
    queryFn: () => unwrap(api.GET("/api/v1/search/credentials")),
  });
}

export function useAddSearchCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: { provider: string; label: string; api_key: string | null }) =>
      unwrap(api.POST("/api/v1/search/credentials", { body })),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["search-credentials"] }),
  });
}

export function useDeleteSearchCredential() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) => {
      const { error, response } = await api.DELETE("/api/v1/search/credentials/{credential_id}", {
        params: { path: { credential_id: id } },
      });
      if (!response.ok) throw toApiError(response.status, error);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["search-credentials"] }),
  });
}

export function useSearch() {
  return useMutation({
    mutationFn: (body: SearchIn) => unwrap(api.POST("/api/v1/search", { body })),
  });
}
