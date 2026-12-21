import { ensureFreshAccess, SessionEndedError } from "../../lib/session";
import type { NotificationItem } from "./notificationsApi";

const CLOSED = 2; // EventSource.CLOSED
const MAX_RETRY_DELAY_MS = 30_000;

interface ConnectNotificationStreamOptions {
  access: string;
  lastEventId?: string;
  onEvent: (notification: NotificationItem, lastEventId: string) => void;
  onError: (error: unknown) => void;
  onOpen?: () => void;
}

export function parseNotificationEventBlock(
  block: string,
): NotificationItem {
  const dataLines = block
    .split(/\r?\n/)
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart());
  const data = dataLines.length ? dataLines.join("\n") : block;

  return JSON.parse(data) as NotificationItem;
}

export function connectNotificationStream({
  access,
  lastEventId = "",
  onEvent,
  onError,
  onOpen,
}: ConnectNotificationStreamOptions) {
  let cursor = Number(lastEventId) || 0;
  let token = access;
  let source: EventSource;
  let retryTimer: ReturnType<typeof setTimeout> | undefined;
  let attempt = 0;
  let closed = false;

  const scheduleReconnect = () => {
    const delay = Math.min(1000 * 2 ** attempt, MAX_RETRY_DELAY_MS);
    attempt += 1;
    retryTimer = setTimeout(reconnect, delay);
  };

  const reconnect = async () => {
    try {
      token = await ensureFreshAccess(token);
    } catch (error) {
      if (!closed && !(error instanceof SessionEndedError)) scheduleReconnect();
      return;
    }
    if (!closed) open();
  };

  const open = () => {
    const query = new URLSearchParams({ access: token });
    source = new EventSource(
      `/api/v1/notifications/stream/?${query.toString()}`,
    );

    // A new EventSource cannot send Last-Event-ID, so the server replays and
    // the cursor drops what was already delivered.
    source.addEventListener("notification", (event) => {
      const message = event as MessageEvent<string>;
      const eventId = Number(message.lastEventId) || 0;
      if (eventId && eventId <= cursor) return;

      try {
        const notification = parseNotificationEventBlock(message.data);
        cursor = eventId || notification.id;
        onEvent(notification, String(cursor));
      } catch (error) {
        onError(error);
      }
    });

    source.onopen = () => {
      attempt = 0;
      onOpen?.();
    };
    source.onerror = (error) => {
      onError(error);
      // Native EventSource reconnects by itself (sending Last-Event-ID) unless
      // the server refused it, e.g. with 401; then it stays closed for good.
      if (!closed && source.readyState === CLOSED) {
        source.close();
        scheduleReconnect();
      }
    };
  };

  open();

  return {
    close: () => {
      closed = true;
      clearTimeout(retryTimer);
      source.close();
    },
  };
}
