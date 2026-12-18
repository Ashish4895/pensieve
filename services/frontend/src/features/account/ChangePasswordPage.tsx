import { Alert, Button, Stack, TextField, Typography } from "@mui/material";
import { useRef, useState } from "react";
import type { FormEvent } from "react";

import { accountApi } from "./api";

/**
 * Change-password form. Passwords stay in component state only (never Redux
 * or web storage) and are cleared on success.
 */
export default function ChangePasswordPage() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const inFlight = useRef(false);

  const validate = (): string | null => {
    if (!current || !next || !confirm) return "All fields are required.";
    if (next !== confirm) return "New password and confirmation do not match.";
    if (next === current)
      return "New password must be different from the current password.";
    return null;
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    // Ref guard: state updates are async, so two synchronous submits (Enter key,
    // requestSubmit) would both see submitting=false before a re-render.
    if (inFlight.current) return;
    setSuccess(false);
    const problem = validate();
    setError(problem);
    if (problem) return;

    inFlight.current = true;
    setSubmitting(true);
    try {
      await accountApi.changePassword({
        current_password: current,
        new_password: next,
      });
      setSuccess(true);
      setCurrent("");
      setNext("");
      setConfirm("");
    } catch (err) {
      setError(
        err instanceof Error && err.message
          ? err.message
          : "Unable to change password.",
      );
    } finally {
      inFlight.current = false;
      setSubmitting(false);
    }
  };

  return (
    <Stack
      component="form"
      noValidate
      spacing={3}
      onSubmit={handleSubmit}
      sx={{ maxWidth: 480 }}
    >
      <Typography component="h1" variant="h5">
        Account
      </Typography>
      <Typography component="h2" variant="h6">
        Change password
      </Typography>
      {error && <Alert severity="error">{error}</Alert>}
      {success && <Alert severity="success">Password changed.</Alert>}
      <TextField
        autoComplete="current-password"
        label="Current password"
        onChange={(e) => setCurrent(e.target.value)}
        required
        type="password"
        value={current}
      />
      <TextField
        autoComplete="new-password"
        label="New password"
        onChange={(e) => setNext(e.target.value)}
        required
        type="password"
        value={next}
      />
      <TextField
        autoComplete="new-password"
        label="Confirm new password"
        onChange={(e) => setConfirm(e.target.value)}
        required
        type="password"
        value={confirm}
      />
      <Button disabled={submitting} type="submit" variant="contained">
        {submitting ? "Changing…" : "Change password"}
      </Button>
    </Stack>
  );
}
