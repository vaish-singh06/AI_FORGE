import { useQuery } from "@tanstack/react-query";

import type { components } from "@/api/schema";
import { api, toApiError } from "@/lib/http";

export type ReadyStatus = components["schemas"]["ReadyStatus"];
export type VersionInfo = components["schemas"]["VersionInfo"];

export async function fetchReadiness(): Promise<ReadyStatus> {
  const { data, error, response } = await api.GET("/api/v1/health/ready");
  if (data) return data;
  throw toApiError(response.status, error);
}

export async function fetchVersion(): Promise<VersionInfo> {
  const { data, error, response } = await api.GET("/api/v1/version");
  if (data) return data;
  throw toApiError(response.status, error);
}

export function useReadiness() {
  return useQuery({ queryKey: ["health", "ready"], queryFn: fetchReadiness, retry: false });
}

export function useVersion() {
  return useQuery({ queryKey: ["version"], queryFn: fetchVersion, retry: false });
}
