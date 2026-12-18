import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import ChangePasswordPage from "./ChangePasswordPage";
import { accountApi } from "./api";

vi.mock("./api", () => ({ accountApi: { changePassword: vi.fn() } }));

const fill = async (
  user: ReturnType<typeof userEvent.setup>,
  cur: string,
  next: string,
  confirm: string,
) => {
  await user.type(screen.getByLabelText(/^Current password/), cur);
  await user.type(screen.getByLabelText(/^New password/), next);
  await user.type(screen.getByLabelText(/^Confirm new password/), confirm);
};

describe("ChangePasswordPage", () => {
  beforeEach(() => {
    vi.mocked(accountApi.changePassword).mockReset();
  });

  it("renders fields", () => {
    render(<ChangePasswordPage />);
    expect(screen.getByLabelText(/^Current password/)).toHaveAttribute(
      "autocomplete",
      "current-password",
    );
    expect(screen.getByLabelText(/^New password/)).toHaveAttribute(
      "autocomplete",
      "new-password",
    );
    expect(screen.getByLabelText(/^Confirm new password/)).toBeInTheDocument();
  });

  it("requires all fields", async () => {
    const user = userEvent.setup();
    render(<ChangePasswordPage />);
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(screen.getByText("All fields are required.")).toBeInTheDocument();
    expect(accountApi.changePassword).not.toHaveBeenCalled();
  });

  it("blocks mismatched confirmation", async () => {
    const user = userEvent.setup();
    render(<ChangePasswordPage />);
    await fill(user, "oldpass1", "newpass-A1", "newpass-B1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(screen.getByText(/do not match/i)).toBeInTheDocument();
    expect(accountApi.changePassword).not.toHaveBeenCalled();
  });

  it("blocks new password equal to current", async () => {
    const user = userEvent.setup();
    render(<ChangePasswordPage />);
    await fill(user, "samepass1", "samepass1", "samepass1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(screen.getByText(/must be different/i)).toBeInTheDocument();
    expect(accountApi.changePassword).not.toHaveBeenCalled();
  });

  it("submits, shows success and clears fields", async () => {
    const user = userEvent.setup();
    vi.mocked(accountApi.changePassword).mockResolvedValue(null);
    render(<ChangePasswordPage />);
    await fill(user, "oldpass1", "newpass-A1", "newpass-A1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(accountApi.changePassword).toHaveBeenCalledWith({
      current_password: "oldpass1",
      new_password: "newpass-A1",
    });
    expect(await screen.findByText("Password changed.")).toBeInTheDocument();
    expect(screen.getByLabelText(/^Current password/)).toHaveValue("");
    expect(screen.getByLabelText(/^New password/)).toHaveValue("");
    expect(screen.getByLabelText(/^Confirm new password/)).toHaveValue("");
  });

  it("shows the server error message", async () => {
    const user = userEvent.setup();
    vi.mocked(accountApi.changePassword).mockRejectedValue(
      new Error("Current password is incorrect."),
    );
    render(<ChangePasswordPage />);
    await fill(user, "wrong", "newpass-A1", "newpass-A1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(
      await screen.findByText("Current password is incorrect."),
    ).toBeInTheDocument();
  });

  it("disables the button while pending", async () => {
    const user = userEvent.setup();
    let resolve: (v: null) => void = () => {};
    vi.mocked(accountApi.changePassword).mockReturnValue(
      new Promise<null>((r) => {
        resolve = r;
      }),
    );
    render(<ChangePasswordPage />);
    await fill(user, "oldpass1", "newpass-A1", "newpass-A1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(screen.getByRole("button", { name: /changing/i })).toBeDisabled();
    resolve(null);
    expect(await screen.findByText("Password changed.")).toBeInTheDocument();
  });
});

describe("ChangePasswordPage extra", () => {
  beforeEach(() => {
    vi.mocked(accountApi.changePassword).mockReset();
  });

  it("shows throttle message from server", async () => {
    const user = userEvent.setup();
    const msg = "Request was throttled. Expected available in 3000 seconds.";
    vi.mocked(accountApi.changePassword).mockRejectedValue(new Error(msg));
    render(<ChangePasswordPage />);
    await fill(user, "oldpass1", "newpass-A1", "newpass-A1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    expect(await screen.findByText(msg)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /change password/i })).toBeEnabled();
  });

  it("does not double-submit while pending", async () => {
    const user = userEvent.setup();
    vi.mocked(accountApi.changePassword).mockReturnValue(new Promise(() => {}));
    render(<ChangePasswordPage />);
    await fill(user, "oldpass1", "newpass-A1", "newpass-A1");
    const form = screen.getByRole("button", { name: /change password/i }).closest("form")!;
    await user.click(screen.getByRole("button", { name: /change password/i }));
    // Enter-key / programmatic submit bypasses the disabled button.
    form.requestSubmit();
    form.requestSubmit();
    expect(accountApi.changePassword).toHaveBeenCalledTimes(1);
  });

  it("does not persist passwords in web storage", async () => {
    const user = userEvent.setup();
    vi.mocked(accountApi.changePassword).mockResolvedValue(null);
    render(<ChangePasswordPage />);
    await fill(user, "oldpass1", "newpass-A1", "newpass-A1");
    await user.click(screen.getByRole("button", { name: /change password/i }));
    await screen.findByText("Password changed.");
    expect(JSON.stringify({ ...localStorage, ...sessionStorage })).not.toMatch(/pass/i);
  });
});
