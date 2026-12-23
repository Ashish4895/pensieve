import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { store } from "../app/store";
import { clearSession, login, logout } from "../features/auth/authSlice";
import { addMessage } from "../features/chat/chatSlice";
import { fakeJwt, reply } from "../test/session";
import { getAccessToken } from "./accessToken";
import { apiClient } from "./apiClient";
import { refreshAccess } from "./session";

const expired = () =>
  reply(401, null, { code: "token_not_valid", detail: "Token not valid" });

type Handler = (init: RequestInit) => Response | Promise<Response>;
let routes: Record<string, Handler>;

const callsTo = (path: string) =>
  vi.mocked(fetch).mock.calls.filter(([url]) => url === `/api/v1${path}`);
const headersOf = (path: string, index = 0) =>
  new Headers(callsTo(path)[index][1]?.headers);

/** Protected endpoint that accepts only the refreshed token. */
const protectedRoute: Handler = (init) =>
  new Headers(init.headers).get("Authorization") === "Bearer new"
    ? reply(200, "done")
    : expired();

async function signIn(access = "old") {
  routes["/auth/login/"] = () =>
    reply(200, { access, user: { id: 1, email: "a@b.com", role: "user" } });
  await store.dispatch(login({ email: "a@b.com", password: "x" })).unwrap();
}

function deferred() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((done) => (resolve = done));
  return { promise, resolve };
}

beforeEach(async () => {
  document.cookie = "csrftoken=csrf";
  routes = {
    "/thing/": protectedRoute,
    "/auth/refresh/": () => reply(200, { access: "new" }),
    "/auth/logout/": () => reply(200, null),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) =>
      routes[url.replace("/api/v1", "")](init),
    ),
  );
  await signIn();
});

afterEach(() => {
  store.dispatch(clearSession());
  sessionStorage.clear();
  vi.unstubAllGlobals();
});

describe("access token refresh", () => {
  it("refreshes once, retries a POST once and updates both token stores", async () => {
    routes["/thing/"] = (init) => {
      // The CSRF cookie changes while the first attempt is out.
      if (callsTo("/thing/").length === 1) document.cookie = "csrftoken=next";
      return protectedRoute(init);
    };

    await expect(apiClient("/thing/", { method: "POST" })).resolves.toBe("done");

    expect(callsTo("/thing/")).toHaveLength(2);
    expect(callsTo("/auth/refresh/")).toHaveLength(1);
    expect(headersOf("/thing/", 1).get("X-CSRFToken")).toBe("next");
    expect(headersOf("/auth/refresh/").has("Authorization")).toBe(false);
    expect(getAccessToken()).toBe("new");
    expect(store.getState().auth.access).toBe("new");
  });

  it("sends FormData without a Content-Type and re-sends the same file on retry", async () => {
    const body = new FormData();
    body.append("file", new File(["hello"], "a.txt", { type: "text/plain" }));

    await expect(
      apiClient("/thing/", { method: "POST", body }),
    ).resolves.toBe("done");

    expect(callsTo("/thing/")).toHaveLength(2);
    for (const index of [0, 1]) {
      const [, init] = callsTo("/thing/")[index];
      expect(init?.body).toBe(body);
      expect(new Headers(init?.headers).has("Content-Type")).toBe(false);
      expect(init?.signal).toBeInstanceOf(AbortSignal);
    }
    expect(headersOf("/thing/", 1).get("X-CSRFToken")).toBe("csrf");
  });

  it("keeps the field errors of a rejected request", async () => {
    routes["/thing/"] = () =>
      reply(400, null, { file: ["Too big."] }, "Validation failed");

    await expect(apiClient("/thing/", { method: "POST" })).rejects.toMatchObject(
      { status: 400, errors: { file: ["Too big."] } },
    );
  });

  it("does not retry a second time if the new token is also refused", async () => {
    routes["/thing/"] = () => expired();

    await expect(apiClient("/thing/", { method: "POST" })).rejects.toThrow();

    expect(callsTo("/thing/")).toHaveLength(2);
    expect(callsTo("/auth/refresh/")).toHaveLength(1);
  });

  it("leaves a provider API key 401 alone", async () => {
    routes["/chat/"] = () => reply(401, null, null, "API key required");

    await expect(apiClient("/chat/", { method: "POST" })).rejects.toThrow(
      "API key required",
    );
    expect(callsTo("/auth/refresh/")).toHaveLength(0);
    expect(store.getState().auth.access).toBe("old");
  });

  it.each(["/auth/login/", "/auth/register/", "/auth/logout/"])(
    "never refreshes for %s and sends it no bearer token",
    async (path) => {
      routes[path] = () => expired();

      await expect(apiClient(path, { method: "POST" })).rejects.toThrow();

      expect(callsTo("/auth/refresh/")).toHaveLength(0);
      expect(headersOf(path, callsTo(path).length - 1).has("Authorization")).toBe(
        false,
      );
    },
  );

  it.each(["/auth/me/", "/auth/change-password/"])(
    "refreshes for %s",
    async (path) => {
      routes[path] = protectedRoute;

      await expect(apiClient(path)).resolves.toBe("done");
      expect(callsTo("/auth/refresh/")).toHaveLength(1);
    },
  );

  it("shares one refresh between concurrent requests", async () => {
    await expect(
      Promise.all([
        apiClient("/thing/"),
        apiClient("/thing/"),
        apiClient("/thing/"),
      ]),
    ).resolves.toEqual(["done", "done", "done"]);
    expect(callsTo("/auth/refresh/")).toHaveLength(1);
  });

  it("serialises the refresh across tabs when Web Locks exist", async () => {
    const request = vi.fn((_name: string, task: () => unknown) => task());
    vi.stubGlobal("navigator", { locks: { request } });

    await refreshAccess();

    expect(request).toHaveBeenCalledWith(
      "pensieve-session",
      expect.any(Function),
    );
  });

  it("retries a refused refresh once without Web Locks", async () => {
    routes["/auth/refresh/"] = () =>
      callsTo("/auth/refresh/").length === 1
        ? expired()
        : reply(200, { access: "new" });

    await expect(refreshAccess()).resolves.toBe("new");
    expect(store.getState().auth.access).toBe("new");
  });

  it.each([401, 403])("clears the session on a %i refresh", async (status) => {
    sessionStorage.setItem("byok_api_key", "secret");
    store.dispatch(addMessage({ id: "1", role: "user", content: "hi" }));
    routes["/auth/refresh/"] = () => reply(status);

    await expect(apiClient("/thing/")).rejects.toThrow("session has ended");

    expect(store.getState().auth.access).toBeNull();
    expect(getAccessToken()).toBeNull();
    expect(store.getState().chat.messages).toEqual([]);
    expect(sessionStorage.getItem("byok_api_key")).toBeNull();
    expect(callsTo("/thing/")).toHaveLength(1);
  });

  it.each([
    ["a network error", () => Promise.reject(new TypeError("offline"))],
    ["a 502", () => new Response("<html>", { status: 502 })],
  ])("stays signed in after %s", async (_name, handler) => {
    sessionStorage.setItem("byok_api_key", "secret");
    routes["/auth/refresh/"] = handler;

    await expect(apiClient("/thing/")).rejects.toThrow("Unable to refresh");

    expect(store.getState().auth.access).toBe("old");
    expect(sessionStorage.getItem("byok_api_key")).toBe("secret");
  });

  it("does not restore a session after logout, and logs out after the refresh", async () => {
    const slow = deferred();
    routes["/auth/refresh/"] = () => slow.promise;
    const request = expect(apiClient("/thing/")).rejects.toThrow(
      "session has ended",
    );
    await vi.waitFor(() => expect(callsTo("/auth/refresh/")).toHaveLength(1));

    const loggingOut = store.dispatch(logout());
    // Logout waits so the refresh cannot set a cookie after it is cleared.
    expect(callsTo("/auth/logout/")).toHaveLength(0);
    slow.resolve(reply(200, { access: "new" }));
    await loggingOut;
    await request;

    expect(callsTo("/auth/logout/")).toHaveLength(1);
    expect(callsTo("/thing/")).toHaveLength(1);
    expect(store.getState().auth.access).toBeNull();
    expect(getAccessToken()).toBeNull();
  });

  it("does not overwrite a different login", async () => {
    const slow = deferred();
    routes["/auth/refresh/"] = () => slow.promise;
    const request = expect(apiClient("/thing/")).rejects.toThrow(
      "session has ended",
    );
    await vi.waitFor(() => expect(callsTo("/auth/refresh/")).toHaveLength(1));

    const signingIn = signIn("other");
    slow.resolve(reply(401));
    await signingIn;
    await request;

    expect(store.getState().auth.access).toBe("other");
    expect(callsTo("/thing/")).toHaveLength(1);
  });

  it("ends the session if the shared cookie now belongs to another account", async () => {
    await signIn(fakeJwt({ user_id: 1 }));
    routes["/auth/refresh/"] = () =>
      reply(200, { access: fakeJwt({ user_id: 2 }) });

    await expect(apiClient("/thing/", { method: "POST" })).rejects.toThrow(
      "session has ended",
    );
    expect(callsTo("/thing/")).toHaveLength(1);
    expect(store.getState().auth.access).toBeNull();
  });

  it("keeps the caller's time limit on the retry", async () => {
    const controller = new AbortController();
    routes["/thing/"] = (init) => {
      expect(init.signal).toBe(controller.signal);
      return protectedRoute(init);
    };

    await apiClient("/thing/", { signal: controller.signal });
    expect(callsTo("/thing/")).toHaveLength(2);
  });
});
