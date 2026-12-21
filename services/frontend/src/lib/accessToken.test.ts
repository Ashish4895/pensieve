import { afterEach, describe, expect, it, vi } from "vitest";

import { accessJwt, fakeJwt, PAST_EXPIRY_MS } from "../test/session";
import { isAccessTokenStale, setAccessToken } from "./accessToken";

afterEach(() => {
  setAccessToken(null);
  vi.useRealTimers();
});

describe("isAccessTokenStale", () => {
  it("measures the held token from receipt, whatever the device clock says", () => {
    vi.useFakeTimers();
    const token = accessJwt();
    // The device clock is an hour ahead of the server that issued the token.
    vi.setSystemTime(Date.now() + 3_600_000);
    setAccessToken(token);

    expect(isAccessTokenStale(token)).toBe(false);
    vi.advanceTimersByTime(PAST_EXPIRY_MS);
    expect(isAccessTokenStale(token)).toBe(true);
  });

  it("falls back to exp for a token it did not receive", () => {
    expect(isAccessTokenStale(fakeJwt({ exp: 1 }))).toBe(true);
    expect(isAccessTokenStale(fakeJwt({ exp: 4_000_000_000 }))).toBe(false);
  });

  it("treats an unreadable token as fresh", () => {
    expect(isAccessTokenStale("not-a-jwt")).toBe(false);
  });
});
