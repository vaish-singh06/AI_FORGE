import createClient, { type Middleware } from "openapi-fetch";

import type { paths } from "@/api/schema";
import { config } from "@/lib/config";

const TIMEOUT_MS = 10_000;

/** One error type for every failed API call, built from the backend's problem-details body. */
export class ApiError extends Error {
  readonly status: number;
  readonly requestId: string | null;

  constructor(status: number, message: string, requestId: string | null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.requestId = requestId;
  }
}

interface ProblemDetails {
  title?: string;
  detail?: string;
  request_id?: string;
}

function isProblem(value: unknown): value is ProblemDetails {
  return typeof value === "object" && value !== null;
}

export function toApiError(status: number, body: unknown): ApiError {
  const problem = isProblem(body) ? body : {};
  const message = problem.detail ?? problem.title ?? `Request failed with status ${status}`;
  return new ApiError(status, message, problem.request_id ?? null);
}

const requestIdMiddleware: Middleware = {
  onRequest({ request }) {
    request.headers.set("X-Request-ID", crypto.randomUUID());
    return request;
  },
};

export const api = createClient<paths>({
  // Same-origin by default; an absolute URL keeps Request() valid outside browsers too.
  baseUrl: config.apiBaseUrl || globalThis.location.origin,
  credentials: "include", // session cookies arrive in M1
  fetch: (request: Request) => fetch(request, { signal: AbortSignal.timeout(TIMEOUT_MS) }),
});
api.use(requestIdMiddleware);
