/** Error thrown for any non-2xx API response, mirroring the API's uniform error body. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(
    status: number,
    code: string,
    message: string,
    requestId: string | null,
    details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }

  /** Field-level validation messages keyed by field name (422 responses). */
  fieldErrors(): Record<string, string> {
    if (!Array.isArray(this.details)) return {};
    const out: Record<string, string> = {};
    for (const item of this.details) {
      if (item && typeof item === "object" && "field" in item && "message" in item) {
        const { field, message } = item as { field: unknown; message: unknown };
        if (typeof field === "string" && typeof message === "string") out[field] = message;
      }
    }
    return out;
  }
}

interface ErrorBody {
  error?: { code?: unknown; message?: unknown; request_id?: unknown; details?: unknown };
}

export async function toApiError(response: Response): Promise<ApiError> {
  let body: unknown = undefined;
  try {
    body = await response.clone().json();
  } catch {
    // Non-JSON error (e.g. a gateway 502 HTML page) — fall through to a generic message.
  }
  return apiErrorFromBody(response, body);
}

/** Build an ApiError from an already-parsed body (openapi-fetch consumes the response stream). */
export function apiErrorFromBody(response: Response, body: unknown): ApiError {
  const err = (body && typeof body === "object" ? (body as ErrorBody).error : undefined) ?? {};
  const message =
    typeof err.message === "string"
      ? err.message
      : response.status === 429
        ? "Too many requests. Please wait a moment and try again."
        : response.status >= 500
          ? "The server is having trouble. Please try again shortly."
          : "Request failed";
  return new ApiError(
    response.status,
    typeof err.code === "string" ? err.code : `http_${response.status}`,
    message,
    typeof err.request_id === "string" ? err.request_id : response.headers.get("x-request-id"),
    err.details,
  );
}

/** Human-readable message for any thrown value (network failures included). */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof TypeError) return "Cannot reach the server. Check your connection.";
  if (error instanceof DOMException && error.name === "TimeoutError")
    return "The server didn't answer in time. Please try again.";
  return "Something went wrong. Please try again.";
}
