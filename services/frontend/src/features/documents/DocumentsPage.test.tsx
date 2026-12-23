import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Provider } from "react-redux";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { store } from "../../app/store";
import { ApiError } from "../../lib/apiClient";
import { fakeJwt } from "../../test/session";
import DocumentsPage from "./DocumentsPage";
import { documentsApi, type UserDocument } from "./documentsApi";
import { POLL_INTERVAL_MS } from "./useDocuments";

vi.mock("./documentsApi", () => ({
  documentsApi: { list: vi.fn(), upload: vi.fn(), remove: vi.fn() },
}));

const doc = (over: Partial<UserDocument> = {}): UserDocument => ({
  id: 1,
  filename: "notes.md",
  size_bytes: 2048,
  status: "ready",
  error: null,
  chunk_count: 3,
  created_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
  ...over,
});

const file = (name = "a.txt", content = "hello") =>
  new File([content], name, { type: "text/plain" });

function renderPage() {
  return render(
    <Provider store={store}>
      <DocumentsPage />
    </Provider>,
  );
}

const input = () => screen.getByTestId("document-input");

beforeEach(() => {
  store.dispatch({
    type: "auth/tokenRefreshed",
    payload: fakeJwt({ exp: 9999999999 }),
  });
  vi.mocked(documentsApi.list).mockResolvedValue({ results: [] });
});

afterEach(() => {
  vi.useRealTimers();
  vi.clearAllMocks();
});

describe("DocumentsPage", () => {
  it("shows the empty state", async () => {
    renderPage();
    expect(await screen.findByText(/Only you can search/)).toBeInTheDocument();
    expect(screen.getByText(/0 of 20 used/)).toBeInTheDocument();
  });

  it("shows a load error", async () => {
    vi.mocked(documentsApi.list).mockRejectedValue(new Error("boom"));
    renderPage();
    expect(await screen.findByText("boom")).toBeInTheDocument();
  });

  it("uploads a file and shows the new row", async () => {
    const user = userEvent.setup();
    vi.mocked(documentsApi.upload).mockResolvedValue(
      doc({ id: 5, filename: "a.txt", status: "pending" }),
    );
    renderPage();
    await screen.findByText(/Only you can search/);

    await user.upload(input(), file("A.TXT"));

    expect(documentsApi.upload).toHaveBeenCalledTimes(1);
    expect(await screen.findByText("a.txt")).toBeInTheDocument();
    expect(screen.getByText("Queued")).toBeInTheDocument();
  });

  it("shows an optimistic row while the upload is in flight", async () => {
    let finish!: (d: UserDocument) => void;
    vi.mocked(documentsApi.upload).mockReturnValue(
      new Promise((resolve) => (finish = resolve)),
    );
    renderPage();
    await screen.findByText(/Only you can search/);

    fireEvent.change(input(), { target: { files: [file("a.txt")] } });
    expect(await screen.findByText("a.txt")).toBeInTheDocument();

    await act(async () => finish(doc({ id: 9, filename: "a.txt" })));
    expect(screen.getAllByText("a.txt")).toHaveLength(1);
  });

  it.each([
    ["wrong type", file("a.pdf"), /only \.txt and \.md/],
    ["empty", file("a.txt", ""), /is empty/],
    ["too large", file("a.txt", "x".repeat(200 * 1024 + 1)), /larger than 200 KiB/],
  ])("rejects a %s file without calling the server", async (_n, f, message) => {
    renderPage();
    await screen.findByText(/Only you can search/);

    fireEvent.change(input(), { target: { files: [f] } });

    expect(await screen.findByText(message)).toBeInTheDocument();
    expect(documentsApi.upload).not.toHaveBeenCalled();
  });

  it("rejects an upload at the 20 document limit", async () => {
    vi.mocked(documentsApi.list).mockResolvedValue({
      results: Array.from({ length: 20 }, (_, i) =>
        doc({ id: i + 1, filename: `f${i}.txt` }),
      ),
    });
    renderPage();
    await screen.findByText("f0.txt");
    expect(screen.getByText(/20 of 20 used/)).toBeInTheDocument();

    fireEvent.change(input(), { target: { files: [file()] } });

    expect(await screen.findByText(/at most 20 documents/)).toBeInTheDocument();
    expect(documentsApi.upload).not.toHaveBeenCalled();
  });

  it("shows the server validation message and drops the row", async () => {
    vi.mocked(documentsApi.upload).mockRejectedValue(
      new ApiError("Validation failed", 400, { file: ["Not valid UTF-8 text."] }),
    );
    renderPage();
    await screen.findByText(/Only you can search/);

    fireEvent.change(input(), { target: { files: [file()] } });

    expect(await screen.findByText("Not valid UTF-8 text.")).toBeInTheDocument();
    expect(screen.queryByText("a.txt")).not.toBeInTheDocument();
  });

  it("renders status chips", async () => {
    vi.mocked(documentsApi.list).mockResolvedValue({
      results: [
        doc({ id: 1, filename: "r.md" }),
        doc({ id: 2, filename: "p.md", status: "processing", chunk_count: 0 }),
        doc({ id: 3, filename: "f.md", status: "failed", error: "No text found" }),
      ],
    });
    renderPage();
    expect(await screen.findByText("Ready · 3 chunks")).toBeInTheDocument();
    expect(screen.getByText("Processing")).toBeInTheDocument();
    expect(screen.getByText("Failed: No text found")).toBeInTheDocument();
  });

  it("deletes only after the dialog is confirmed", async () => {
    const user = userEvent.setup();
    vi.mocked(documentsApi.list).mockResolvedValue({ results: [doc()] });
    vi.mocked(documentsApi.remove).mockResolvedValue(null);
    renderPage();

    await user.click(await screen.findByRole("button", { name: "Delete notes.md" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(documentsApi.remove).not.toHaveBeenCalled();

    await user.click(
      await screen.findByRole("button", { name: "Delete notes.md" }),
    );
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: "Delete" }));

    expect(documentsApi.remove).toHaveBeenCalledWith(1);
    expect(await screen.findByText(/Only you can search/)).toBeInTheDocument();
  });
});

describe("document polling", () => {
  const advance = (ms: number) =>
    act(async () => {
      await vi.advanceTimersByTimeAsync(ms);
    });

  it("polls while a document is active, then stops", async () => {
    vi.useFakeTimers();
    vi.mocked(documentsApi.list)
      .mockResolvedValueOnce({ results: [doc({ status: "processing" })] })
      .mockResolvedValue({ results: [doc({ status: "ready" })] });
    renderPage();
    await advance(0);
    expect(documentsApi.list).toHaveBeenCalledTimes(1);

    await advance(POLL_INTERVAL_MS);
    expect(documentsApi.list).toHaveBeenCalledTimes(2);
    expect(screen.getByText(/Ready/)).toBeInTheDocument();

    await advance(POLL_INTERVAL_MS * 3);
    expect(documentsApi.list).toHaveBeenCalledTimes(2);
  });

  it("does not poll when everything is settled", async () => {
    vi.useFakeTimers();
    vi.mocked(documentsApi.list).mockResolvedValue({ results: [doc()] });
    renderPage();
    await advance(POLL_INTERVAL_MS * 3);
    expect(documentsApi.list).toHaveBeenCalledTimes(1);
  });

  it("stops polling on unmount and while the tab is hidden", async () => {
    vi.useFakeTimers();
    vi.mocked(documentsApi.list).mockResolvedValue({
      results: [doc({ status: "pending" })],
    });
    const { unmount } = renderPage();
    await advance(0);

    const visibility = vi.spyOn(document, "visibilityState", "get");
    visibility.mockReturnValue("hidden");
    await advance(POLL_INTERVAL_MS * 2);
    expect(documentsApi.list).toHaveBeenCalledTimes(1);

    visibility.mockReturnValue("visible");
    await advance(POLL_INTERVAL_MS);
    expect(documentsApi.list).toHaveBeenCalledTimes(2);

    unmount();
    await advance(POLL_INTERVAL_MS * 3);
    expect(documentsApi.list).toHaveBeenCalledTimes(2);
    visibility.mockRestore();
  });
});
