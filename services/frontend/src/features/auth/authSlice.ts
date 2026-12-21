import {
  createAsyncThunk,
  createSlice,
  type PayloadAction,
} from "@reduxjs/toolkit";

import { setAccessToken } from "../../lib/accessToken";
import {
  refreshAccess,
  startNewSessionGeneration,
} from "../../lib/session";
import { authApi } from "./api";
import type { Credentials, User } from "./api";

type AuthStatus = "idle" | "loading" | "succeeded" | "failed";

interface AuthState {
  access: string | null;
  user: User | null;
  status: AuthStatus;
}

const initialState: AuthState = {
  access: null,
  user: null,
  status: "idle",
};

function syncAccess(access: string | null) {
  setAccessToken(access);
  return access;
}

export const login = createAsyncThunk("auth/login", authApi.login);
export const register = createAsyncThunk(
  "auth/register",
  (credentials: Credentials) => authApi.register(credentials),
);
export const logout = createAsyncThunk("auth/logout", authApi.logout);
/** The new token reaches the state through `tokenRefreshed`. */
export const refreshSession = createAsyncThunk(
  "auth/refreshSession",
  async () => {
    await refreshAccess();
  },
);
export const loadMe = createAsyncThunk("auth/loadMe", authApi.me);

const authSlice = createSlice({
  name: "auth",
  initialState,
  reducers: {
    tokenRefreshed: (state, action: PayloadAction<string>) => {
      state.access = syncAccess(action.payload);
    },
    clearSession: (state) => {
      startNewSessionGeneration();
      state.access = syncAccess(null);
      state.user = null;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(login.fulfilled, (state, action) => {
        startNewSessionGeneration();
        state.access = syncAccess(action.payload.access);
        state.user = action.payload.user;
      })
      .addCase(register.fulfilled, (state, action) => {
        startNewSessionGeneration();
        state.access = syncAccess(action.payload.access);
        state.user = action.payload.user;
      })
      .addCase(loadMe.fulfilled, (state, action) => {
        state.user = action.payload;
      })
      .addCase(logout.pending, () => {
        startNewSessionGeneration();
      })
      .addCase(logout.fulfilled, (state) => {
        startNewSessionGeneration();
        state.access = syncAccess(null);
        state.user = null;
      })
      .addMatcher(
        (action) =>
          action.type.startsWith("auth/") && action.type.endsWith("/pending"),
        (state) => {
          state.status = "loading";
        },
      )
      .addMatcher(
        (action) =>
          action.type.startsWith("auth/") && action.type.endsWith("/fulfilled"),
        (state) => {
          state.status = "succeeded";
        },
      )
      .addMatcher(
        (action) =>
          action.type.startsWith("auth/") && action.type.endsWith("/rejected"),
        (state) => {
          state.status = "failed";
        },
      );
  },
});

export const { clearSession, tokenRefreshed } = authSlice.actions;
export default authSlice.reducer;
