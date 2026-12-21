import { getAccessToken } from "./accessToken";
import { getCookie } from "./csrf";
import {
  getSessionGeneration,
  refreshAccess,
  SessionEndedError,
  withSessionLock,
} from "./session";

interface ApiEnvelope<T> {
  success: boolean;
  message: string;
  data: T;
  errors: unknown;
}

const unsafeMethods = new Set(["POST", "PUT", "PATCH", "DELETE"]);

/**
 * Public or cookie-authenticated. No Bearer token is sent (an expired one would
 * make the server reject the call) and a 401 is never answered with a refresh.
 */
const tokenlessPaths = new Set([
  "/auth/login/",
  "/auth/register/",
  "/auth/refresh/",
  "/auth/logout/",
]);

/** These set or clear the refresh cookie, so they must not overlap a refresh. */
const cookiePaths = new Set([
  "/auth/login/",
  "/auth/register/",
  "/auth/logout/",
  "/auth/change-password/",
]);
const COOKIE_REQUEST_TIMEOUT_MS = 30_000;

function isExpiredToken(response: Response, envelope: ApiEnvelope<unknown>) {
  // Other 401s (such as a bad provider API key) have nothing to do with us.
  const errors = envelope.errors as { code?: unknown } | null | undefined;
  return response.status === 401 && errors?.code === "token_not_valid";
}

async function send<T>(path: string, init: RequestInit) {
  const headers = new Headers(init.headers);
  const access = tokenlessPaths.has(path) ? null : getAccessToken();
  const method = (init.method ?? "GET").toUpperCase();

  if (access) headers.set("Authorization", `Bearer ${access}`);
  if (unsafeMethods.has(method)) {
    const csrfToken = getCookie("csrftoken");
    if (csrfToken) headers.set("X-CSRFToken", csrfToken);
  }

  // Don't forward caller AbortSignal twice via spread after we may wrap it.
  const { signal: callerSignal, ...rest } = init;
  const signal =
    callerSignal ??
    (cookiePaths.has(path)
      ? AbortSignal.timeout(COOKIE_REQUEST_TIMEOUT_MS)
      : undefined);

  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      ...rest,
      credentials: "include",
      headers,
      signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new Error("Request timed out. Try again.");
    }
    if (error instanceof Error && error.name === "AbortError") {
      throw new Error("Request timed out. Try again.");
    }
    throw error;
  }

  const envelope = (await response.json()) as ApiEnvelope<T>;
  return { response, envelope, access };
}

export async function apiClient<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const attempt = () =>
    cookiePaths.has(path)
      ? withSessionLock(() => send<T>(path, init))
      : send<T>(path, init);

  const generation = getSessionGeneration();
  let result = await attempt();

  if (result.access && isExpiredToken(result.response, result.envelope)) {
    // Never replay a request under a session other than the one that made it.
    if (generation !== getSessionGeneration()) throw new SessionEndedError();
    // Another caller may already have replaced the token we used.
    if (getAccessToken() === result.access) await refreshAccess();
    if (generation !== getSessionGeneration()) throw new SessionEndedError();
    // The caller's signal is reused, so its time limit covers both attempts.
    result = await attempt();
  }

  const { response, envelope } = result;
  if (!response.ok || !envelope.success) {
    throw new Error(envelope.message || `Request failed (${response.status})`);
  }

  return envelope.data;
}
