import { configureStore } from "@reduxjs/toolkit";

import authReducer, {
  clearSession,
  tokenRefreshed,
} from "../features/auth/authSlice";
import { clearByok } from "../features/chat/byok";
import chatReducer from "../features/chat/chatSlice";
import notificationsReducer from "../features/notifications/notificationsSlice";
import { registerSessionHandlers } from "../lib/session";

export const store = configureStore({
  reducer: {
    auth: authReducer,
    chat: chatReducer,
    notifications: notificationsReducer,
  },
});

registerSessionHandlers({
  onRefreshed: (access) => store.dispatch(tokenRefreshed(access)),
  // Same cleanup as logging out; ProtectedRoute then redirects to login.
  onExpired: () => {
    clearByok();
    store.dispatch(clearSession());
  },
});

export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;
