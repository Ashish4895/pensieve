/**
 * Owns the refresh cookie on the client: one refresh at a time, and nothing
 * that writes the cookie may overlap another. The server accepts each refresh
 * token exactly once, so a duplicate refresh would end the session.
 *
 * Must not import the store; it is told about state changes through handlers.
 */
import {
  getAccessToken,
  isAccessTokenStale,
  readClaims,
  setAccessToken,
} from "./accessToken";
import { getCookie } from "./csrf";

interface SessionHandlers {
  onRefreshed: (access: string) => void;
  onExpired: () => void;
}

/** The session is over (rejected, or replaced by a logout or another login). */
export class SessionEndedError extends Error {
  constructor() {
    super("Your session has ended. Sign in again.");
    this.name = "SessionEndedError";
  }
}

const LOCK_NAME = "pensieve-session";
const REFRESH_TIMEOUT_MS = 15_000;
const UNLOCKED_RETRY_DELAY_MS = 750;
const UNAVAILABLE =
  "Unable to refresh your session. Check your connection and try again.";

let handlers: SessionHandlers = { onRefreshed: () => {}, onExpired: () => {} };
let generation = 0;
let pending: { generation: number; promise: Promise<string> } | null = null;
let queue: Promise<unknown> = Promise.resolve();

export function registerSessionHandlers(next: SessionHandlers) {
  handlers = next;
}

export function getSessionGeneration() {
  return generation;
}

/** Call on login and logout so that work begun before it is discarded. */
export function startNewSessionGeneration() {
  generation += 1;
}

const hasWebLocks = () => Boolean(globalThis.navigator?.locks);

/** Runs tasks one at a time in this tab and, where supported, across tabs. */
export function withSessionLock<T>(task: () => Promise<T>): Promise<T> {
  const result = queue.then(
    (): Promise<T> =>
      hasWebLocks() ? navigator.locks.request(LOCK_NAME, task) : task(),
  );
  queue = result.catch(() => {});
  return result;
}

function assertCurrent(startedIn: number) {
  if (startedIn !== generation) throw new SessionEndedError();
}

async function postRefresh(): Promise<Response> {
  const headers = new Headers({ "Content-Type": "application/json" });
  const csrfToken = getCookie("csrftoken");
  if (csrfToken) headers.set("X-CSRFToken", csrfToken);
  try {
    return await fetch("/api/v1/auth/refresh/", {
      method: "POST",
      credentials: "include",
      headers,
      signal: AbortSignal.timeout(REFRESH_TIMEOUT_MS),
    });
  } catch {
    throw new Error(UNAVAILABLE);
  }
}

function expire(): never {
  handlers.onExpired();
  throw new SessionEndedError();
}

async function performRefresh(startedIn: number): Promise<string> {
  assertCurrent(startedIn);
  let response = await postRefresh();

  // Without Web Locks another tab may have spent the same token a moment ago.
  // Its response replaces the cookie, so one later attempt can still succeed.
  if (response.status === 401 && !hasWebLocks() && getCookie("csrftoken")) {
    await new Promise((resolve) => setTimeout(resolve, UNLOCKED_RETRY_DELAY_MS));
    assertCurrent(startedIn);
    response = await postRefresh();
  }

  assertCurrent(startedIn);
  if (response.status === 401 || response.status === 403) expire();
  if (!response.ok) throw new Error(UNAVAILABLE);

  const envelope = await response.json().catch(() => null);
  assertCurrent(startedIn);
  const access: unknown = envelope?.success ? envelope.data?.access : null;
  if (typeof access !== "string") throw new Error(UNAVAILABLE);

  // The cookie is shared by all tabs: if another account signed in elsewhere,
  // this tab must not carry on (or replay a request) as that account.
  const previous = getAccessToken();
  const before = previous ? readClaims(previous)?.user_id : undefined;
  const after = readClaims(access)?.user_id;
  if (before !== undefined && after !== undefined && `${before}` !== `${after}`) {
    expire();
  }

  setAccessToken(access);
  handlers.onRefreshed(access);
  return access;
}

/** Refreshes the access token; concurrent callers share one request. */
export function refreshAccess(): Promise<string> {
  if (pending?.generation === generation) return pending.promise;

  const startedIn = generation;
  const promise: Promise<string> = withSessionLock(() =>
    performRefresh(startedIn),
  ).finally(() => {
    if (pending?.promise === promise) pending = null;
  });
  pending = { generation: startedIn, promise };
  return promise;
}

/** For long-lived connections: the token to reconnect with. */
export async function ensureFreshAccess(access: string): Promise<string> {
  const current = getAccessToken();
  if (current && current !== access) return current;
  return isAccessTokenStale(access) ? refreshAccess() : access;
}
