import { describe, expect, it } from "vitest";

import { loadConfig } from "@/lib/config";
import { ApiError, toApiError } from "@/lib/http";

describe("loadConfig", () => {
  it("defaults to same-origin", () => {
    expect(loadConfig({}).apiBaseUrl).toBe("");
  });

  it("accepts an absolute URL", () => {
    expect(loadConfig({ VITE_API_BASE_URL: "https://api.example.com" }).apiBaseUrl).toBe(
      "https://api.example.com",
    );
  });

  it("rejects a malformed URL", () => {
    expect(() => loadConfig({ VITE_API_BASE_URL: "not a url" })).toThrow();
  });
});

describe("toApiError", () => {
  it("uses problem-details detail and request id", () => {
    const err = toApiError(500, {
      title: "Internal",
      detail: "Something went wrong.",
      request_id: "r1",
    });
    expect(err).toBeInstanceOf(ApiError);
    expect(err.message).toBe("Something went wrong.");
    expect(err.status).toBe(500);
    expect(err.requestId).toBe("r1");
  });

  it("falls back when the body is not a problem", () => {
    const err = toApiError(502, undefined);
    expect(err.message).toBe("Request failed with status 502");
    expect(err.requestId).toBeNull();
  });
});
