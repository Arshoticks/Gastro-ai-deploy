// Keep the session first-party even when FastAPI is hosted on another domain.
const apiBaseUrl = "/api";
export const SESSION_EXPIRED_EVENT = "gastro:session-expired";

export function apiAssetUrl(path: string): string {
  return /^https?:\/\//i.test(path) ? path : `${apiBaseUrl}${path}`;
}

export class ApiError extends Error {
  constructor(message: string, readonly status?: number) {
    super(message);
    this.name = "ApiError";
  }
}

export async function apiRequest<T>(
  path: string,
  init: RequestInit = {},
  timeoutMs = 12_000,
): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const headers = new Headers(init.headers);
    const binaryBody = typeof Blob !== "undefined" && init.body instanceof Blob;
    if (!binaryBody && !headers.has("Content-Type")) {
      headers.set("Content-Type", "application/json");
    }
    const response = await fetch(`${apiBaseUrl}${path}`, {
      ...init,
      signal: controller.signal,
      credentials: "include",
      cache: "no-store",
      headers,
    });

    const responseText = await response.text();
    let responseBody: unknown;
    try {
      responseBody = responseText ? JSON.parse(responseText) : undefined;
    } catch {
      responseBody = undefined;
    }

    if (!response.ok) {
      if (response.status === 401 && !path.startsWith("/auth/")) {
        if (typeof window !== "undefined") window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
        throw new ApiError("Your session has expired. Please sign in again.", 401);
      }
      const detail =
        typeof responseBody === "object" &&
        responseBody !== null &&
        "detail" in responseBody &&
        typeof responseBody.detail === "string"
          ? responseBody.detail
          : undefined;
      const message =
        response.status >= 500
          ? "The service encountered a problem. Please try again shortly."
          : detail || `The request could not be completed (${response.status}).`;
      throw new ApiError(message, response.status);
    }

    if (response.status === 204 || !responseText) {
      return undefined as T;
    }

    if (responseBody === undefined) {
      throw new ApiError("The service returned an unreadable response.", response.status);
    }
    return responseBody as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    if (error instanceof Error && error.name === "AbortError") {
      throw new ApiError("The request timed out. Check your connection and try again.");
    }
    if (error instanceof TypeError) {
      throw new ApiError("Could not reach the API. Check that the backend is running and its URL is correct.");
    }
    throw new ApiError("An unexpected network error occurred. Please try again.");
  } finally {
    clearTimeout(timeout);
  }
}
