/** Test helpers for session and token refresh tests. */
export function reply(
  status: number,
  data: unknown = null,
  errors: unknown = null,
  message = "",
) {
  const success = status < 400;
  return new Response(JSON.stringify({ success, message, data, errors }), {
    status,
  });
}

export function fakeJwt(claims: Record<string, unknown>) {
  return `header.${btoa(JSON.stringify(claims))}.signature`;
}

/** A 15 minute access token issued now; move the clock to expire it. */
export const accessJwt = () => {
  const now = Math.floor(Date.now() / 1000);
  return fakeJwt({ user_id: 1, iat: now, exp: now + 900 });
};

export const PAST_EXPIRY_MS = 16 * 60 * 1000;
