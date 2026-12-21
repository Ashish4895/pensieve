import { afterEach, describe, expect, it, vi } from "vitest";

import { connectNotificationStream } from "../features/notifications/sse";
import { accessJwt, PAST_EXPIRY_MS, reply } from "../test/session";
import { setAccessToken } from "./accessToken";
import { apiClient } from "./apiClient";
import { refreshAccess, startNewSessionGeneration } from "./session";

afterEach(() => {
  startNewSessionGeneration();
  setAccessToken(null);
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

/** A Web Locks stand-in that, like the real one, is exclusive and not reentrant. */
function stubExclusiveLocks() {
  let tail: Promise<unknown> = Promise.resolve();
  const request = vi.fn((_name: string, task: () => Promise<unknown>) => {
    const result = tail.then(task);
    tail = result.catch(() => {});
    return result;
  });
  vi.stubGlobal("navigator", { locks: { request } });
}

describe("session edge cases", () => {
  it("does not deadlock when a password change itself needs a refresh", async () => {
    stubExclusiveLocks();
    setAccessToken("old");
    const calls: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init: RequestInit) => {
        calls.push(url);
        if (url.endsWith("/refresh/")) return reply(200, { access: "new" });
        const token = new Headers(init.headers).get("Authorization");
        return token === "Bearer new"
          ? reply(200, "changed")
          : reply(401, null, { code: "token_not_valid" });
      }),
    );

    await expect(
      apiClient("/auth/change-password/", { method: "POST" }),
    ).resolves.toBe("changed");
    expect(calls).toEqual([
      "/api/v1/auth/change-password/",
      "/api/v1/auth/refresh/",
      "/api/v1/auth/change-password/",
    ]);
  });

  it("tries again after a refresh that could not reach the server", async () => {
    const fetch = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("offline"))
      .mockResolvedValueOnce(reply(200, { access: "new" }));
    vi.stubGlobal("fetch", fetch);

    await expect(refreshAccess()).rejects.toThrow("Unable to refresh");
    await expect(refreshAccess()).resolves.toBe("new");
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it.each([
    ["stops after the refresh is rejected", 401, 1, 1],
    ["backs off while the refresh is unavailable", 502, 6, 1],
  ])("notification stream %s", async (_name, status, refreshes, streams) => {
    vi.useFakeTimers();
    let opened = 0;
    let refuse = () => {};
    vi.stubGlobal(
      "EventSource",
      class {
        readyState = 0;
        onerror: ((event: Event) => void) | null = null;
        constructor() {
          opened += 1;
          refuse = () => {
            this.readyState = 2;
            this.onerror?.(new Event("error"));
          };
        }
        addEventListener() {}
        close() {}
      },
    );
    const fetch = vi.fn(async () => reply(status));
    vi.stubGlobal("fetch", fetch);
    const access = accessJwt();
    setAccessToken(access);
    vi.setSystemTime(Date.now() + PAST_EXPIRY_MS);
    const connection = connectNotificationStream({
      access,
      onEvent: vi.fn(),
      onError: vi.fn(),
    });

    refuse();
    // Delays of 1, 2, 4, 8, 16 and then 30 seconds.
    await vi.advanceTimersByTimeAsync(61_000);

    expect(fetch).toHaveBeenCalledTimes(refreshes);
    expect(opened).toBe(streams);
    connection.close();
  });
});
