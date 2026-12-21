import { configureStore } from "@reduxjs/toolkit";
import { render, screen, waitFor } from "@testing-library/react";
import { Provider } from "react-redux";
import { createMemoryRouter, RouterProvider } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import authReducer from "../features/auth/authSlice";
import chatReducer from "../features/chat/chatSlice";
import notificationsReducer from "../features/notifications/notificationsSlice";
import MainLayout from "./MainLayout";
import { store as appStore } from "../app/store";
import { clearSession, tokenRefreshed } from "../features/auth/authSlice";
import { accessJwt, PAST_EXPIRY_MS, reply } from "../test/session";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("MainLayout", () => {
  it("renders the shell and only marks the current navigation item active", () => {
    vi.stubGlobal(
      "WebSocket",
      class {
        readyState = 0;
        onopen: ((ev: Event) => void) | null = null;
        onclose: ((ev: CloseEvent) => void) | null = null;
        onerror: ((ev: Event) => void) | null = null;
        constructor(_url: string) {}
        send() {}
        close() {}
      },
    );

    const store = configureStore({
      reducer: {
        auth: authReducer,
        chat: chatReducer,
        notifications: notificationsReducer,
      },
      preloadedState: {
        auth: { access: "access-token", user: null, status: "idle" as const },
      },
    });
    const router = createMemoryRouter(
      [
        {
          element: <MainLayout />,
          children: [
            { path: "/", element: <h1>Chat page</h1> },
            {
              path: "/notifications",
              element: <h1>Notifications page</h1>,
            },
          ],
        },
      ],
      { initialEntries: ["/notifications"] },
    );

    render(
      <Provider store={store}>
        <RouterProvider router={router} />
      </Provider>,
    );

    expect(screen.getByText("Connecting…")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Chat settings" })).toBeEnabled();
    expect(screen.getByRole("link", { name: "Chat" })).not.toHaveAttribute(
      "aria-current",
    );
    expect(
      screen.getByRole("link", { name: "Notifications" }),
    ).toHaveAttribute("aria-current", "page");
  });

  it("marks Live after the chat socket opens", async () => {
    const sockets: Array<{
      onopen: ((ev: Event) => void) | null;
      onclose: ((ev: CloseEvent) => void) | null;
    }> = [];

    vi.stubGlobal(
      "WebSocket",
      class {
        readyState = 1;
        onopen: ((ev: Event) => void) | null = null;
        onclose: ((ev: CloseEvent) => void) | null = null;
        onerror: ((ev: Event) => void) | null = null;
        constructor(_url: string) {
          sockets.push(this);
          queueMicrotask(() => this.onopen?.(new Event("open")));
        }
        send() {}
        close() {}
      },
    );

    const store = configureStore({
      reducer: {
        auth: authReducer,
        chat: chatReducer,
        notifications: notificationsReducer,
      },
      preloadedState: {
        auth: { access: "access-token", user: null, status: "idle" as const },
      },
    });
    const router = createMemoryRouter(
      [
        {
          element: <MainLayout />,
          children: [{ path: "/", element: <h1>Chat page</h1> }],
        },
      ],
      { initialEntries: ["/"] },
    );

    render(
      <Provider store={store}>
        <RouterProvider router={router} />
      </Provider>,
    );

    expect(await screen.findByText("Live")).toBeInTheDocument();
    expect(sockets.length).toBeGreaterThan(0);
  });

  it("refreshes before connecting with an expired token", async () => {
    const urls: string[] = [];
    vi.stubGlobal(
      "WebSocket",
      class {
        readyState = 0;
        constructor(url: string) {
          urls.push(url);
        }
        send() {}
        close() {}
      },
    );
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => reply(200, { access: "new-token" })),
    );
    appStore.dispatch(tokenRefreshed(accessJwt()));
    const later = Date.now() + PAST_EXPIRY_MS;
    vi.spyOn(Date, "now").mockReturnValue(later);
    const router = createMemoryRouter(
      [{ element: <MainLayout />, children: [{ path: "/", element: null }] }],
      { initialEntries: ["/"] },
    );

    const view = render(
      <Provider store={appStore}>
        <RouterProvider router={router} />
      </Provider>,
    );

    await waitFor(() => expect(urls).toHaveLength(1));
    expect(urls[0]).toContain("token=new-token");
    expect(fetch).toHaveBeenCalledOnce();

    view.unmount();
    appStore.dispatch(clearSession());
  });
});
