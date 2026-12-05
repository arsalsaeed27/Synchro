/** Backend errors as classes, so callers can catch exactly the kind they can handle. */

// SC: exception handling — a hierarchy mirroring the backend's status mapping
// (Java: class ConflictException extends ApiException).
export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    /** The backend's error class name, e.g. "RunNotActiveError". */
    readonly code: string,
    readonly runId?: number,
    options?: ErrorOptions,
  ) {
    super(message, options);
    this.name = new.target.name;
  }
}

export class UnauthorizedError extends ApiError {}
export class ForbiddenError extends ApiError {}
export class NotFoundError extends ApiError {}
export class ConflictError extends ApiError {}
export class ValidationError extends ApiError {}
export class RateLimitedError extends ApiError {}
/** No response at all: the server is down, unreachable or the request was blocked. */
export class NetworkError extends ApiError {
  constructor(cause?: unknown) {
    super('Cannot reach the server. Is the API running?', 0, 'NetworkError', undefined, { cause });
  }
}

type ErrorClass = new (message: string, status: number, code: string, runId?: number) => ApiError;

const BY_STATUS: Readonly<Record<number, ErrorClass>> = {
  401: UnauthorizedError,
  403: ForbiddenError,
  404: NotFoundError,
  409: ConflictError,
  422: ValidationError,
  429: RateLimitedError,
};

/** Build the matching error from a status and an unknown body ({error, message, run_id?}). */
export function toApiError(status: number, body: unknown): ApiError {
  // SC: type conversion at the boundary — the body is `unknown` until each field is checked.
  const record = typeof body === 'object' && body !== null ? (body as Record<string, unknown>) : {};
  const message =
    typeof record.message === 'string' ? record.message : `The server answered ${status}`;
  const code = typeof record.error === 'string' ? record.error : 'UnknownError';
  const runId = typeof record.run_id === 'number' ? record.run_id : undefined;
  const Kind = BY_STATUS[status] ?? ApiError;
  return new Kind(message, status, code, runId);
}

/** A sentence to show the user for anything that was thrown. */
export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : 'Something went wrong';
}
