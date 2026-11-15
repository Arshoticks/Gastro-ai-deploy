const configuredApiUrl = process.env.NEXT_PUBLIC_API_URL?.trim();
const defaultApiUrl = process.env.NODE_ENV === "development" ? "http://localhost:8000" : "";
const apiBaseUrl = (configuredApiUrl || defaultApiUrl).replace(/\/+$/, "");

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
  if (!apiBaseUrl) {
    throw new ApiError("The API URL is not configured. Set NEXT_PUBLIC_API_URL and restart the frontend.");
  }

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
