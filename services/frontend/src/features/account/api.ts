import { apiClient } from "../../lib/apiClient";

export interface ChangePasswordPayload {
  current_password: string;
  new_password: string;
}

export const accountApi = {
  /** Resolves with null on success; throws Error(message) on failure. */
  changePassword: (payload: ChangePasswordPayload) =>
    apiClient<null>("/auth/change-password/", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
