/** Breaks apiClient ↔ store cycles; authSlice keeps this in sync. */
let accessToken: string | null = null;
let receivedAt = 0;

/** Refresh slightly early so a token does not expire on its way to the server. */
const EXPIRY_LEEWAY_SECONDS = 10;

export interface AccessClaims {
  exp?: number;
  iat?: number;
  user_id?: number | string;
}

export function setAccessToken(token: string | null) {
  if (token !== accessToken) receivedAt = Date.now();
  accessToken = token;
}

export function getAccessToken() {
  return accessToken;
}

/** Reads the JWT payload without verifying it; the server does the verifying. */
export function readClaims(token: string): AccessClaims | null {
  try {
    const payload = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(payload)) as AccessClaims;
  } catch {
    return null;
  }
}

export function isAccessTokenStale(token: string): boolean {
  const claims = readClaims(token);
  if (!claims?.exp) return false;
  // For the token we hold, measure its age locally so that a wrong device
  // clock cannot make it look permanently fresh or permanently expired.
  if (claims.iat && token === accessToken) {
    const lifetime = claims.exp - claims.iat - EXPIRY_LEEWAY_SECONDS;
    return Date.now() - receivedAt >= lifetime * 1000;
  }
  return Date.now() >= (claims.exp - EXPIRY_LEEWAY_SECONDS) * 1000;
}
