import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { ApiError, api, toApiError } from "@/lib/http";

export type User = components["schemas"]["UserOut"];

export async function fetchMe(): Promise<User | null> {
  const { data, error, response } = await api.GET("/api/v1/auth/me");
  if (data) return data;
  if (response.status === 401) return null;
  throw toApiError(response.status, error);
}

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: fetchMe, retry: false, staleTime: 60_000 });
}

function dropAllButMe(qc: ReturnType<typeof useQueryClient>) {
  qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
}

export function useLogin() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (body: { email: string; password: string }) => {
      const { data, error, response } = await api.POST("/api/v1/auth/login", { body });
      if (data) return data;
      throw toApiError(response.status, error);
    },
    onSuccess: (user) => {
      // Drop the previous user's data but keep the "me" entry: clear() would detach the
      // header's live subscription and leave the navigation signed out until a reload.
      dropAllButMe(qc);
      qc.setQueryData(["me"], user);
    },
  });
}

export function useLogout() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const { response, error } = await api.POST("/api/v1/auth/logout");
      if (!response.ok) throw toApiError(response.status, error);
    },
    onSettled: () => {
      dropAllButMe(qc);
      qc.setQueryData(["me"], null);
    },
  });
}

export function isUnauthorized(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}
