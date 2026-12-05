import createClient, { type Middleware } from "openapi-fetch";

import type { paths } from "@/api/schema";
import { config } from "@/lib/config";

const TIMEOUT_MS = 10_000;
/** Link fetches and sandboxed PDF parsing take longer than a normal request (M2 P1). */
const SLOW_PATHS: [RegExp, number][] = [
  [/\/inputs\/files$/, 60_000],
  [/\/inputs\/links$/, 30_000],
];

export function timeoutFor(url: string): number {
  const path = new URL(url).pathname;
  return SLOW_PATHS.find(([re]) => re.test(path))?.[1] ?? TIMEOUT_MS;
}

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

const UNSAFE = new Set(["POST", "PUT", "PATCH", "DELETE"]);
export const CSRF_COOKIE = "forge_csrf";

export function readCookie(name: string, cookieString: string = document.cookie): string | null {
  for (const part of cookieString.split(";")) {
    const [key, ...rest] = part.trim().split("=");
    if (key === name) return decodeURIComponent(rest.join("="));
  }
  return null;
}

/** Double-submit CSRF: copy the readable forge_csrf cookie into a header on unsafe requests. */
export const csrfMiddleware: Middleware = {
  async onRequest({ request }) {
    if (!UNSAFE.has(request.method)) return request;
    let token = readCookie(CSRF_COOKIE);
    if (!token) {
      const response = await fetch(new URL("/api/v1/auth/csrf", request.url), {
        credentials: "same-origin",
      });
      token = ((await response.json()) as { csrf_token: string }).csrf_token;
    }
    request.headers.set("X-CSRF-Token", token);
    return request;
  },
};

export const api = createClient<paths>({
  // Same-origin by default; an absolute URL keeps Request() valid outside browsers too.
  baseUrl: config.apiBaseUrl || globalThis.location.origin,
  credentials: "same-origin", // session cookie (HttpOnly) is sent automatically
  fetch: (request: Request) =>
    fetch(request, { signal: AbortSignal.timeout(timeoutFor(request.url)) }),
});
api.use(requestIdMiddleware, csrfMiddleware);
