import { createBrowserRouter, Navigate } from "react-router-dom";

import ChangePasswordPage from "../features/account/ChangePasswordPage";
import DocumentsPage from "../features/documents/DocumentsPage";
import LoginPage from "../features/auth/LoginPage";
import RegisterPage from "../features/auth/RegisterPage";
import ChatPage from "../features/chat/ChatPage";
import NotificationsPage from "../features/notifications/NotificationsPage";
import ToolsPage from "../features/tools/ToolsPage";
import AuthLayout from "../layouts/AuthLayout";
import MainLayout from "../layouts/MainLayout";
import ProtectedRoute from "../routes/ProtectedRoute";

export const router = createBrowserRouter([
  {
    element: <AuthLayout />,
    children: [
      { path: "/login", element: <LoginPage /> },
      { path: "/register", element: <RegisterPage /> },
    ],
  },
  {
    element: <ProtectedRoute />,
    children: [
      {
        element: <MainLayout />,
        children: [
          { path: "/", element: <ChatPage /> },
          {
            path: "/notifications",
            element: <NotificationsPage />,
          },
          { path: "/tools", element: <ToolsPage /> },
          { path: "/documents", element: <DocumentsPage /> },
          { path: "/account", element: <ChangePasswordPage /> },
        ],
      },
    ],
  },
  { path: "*", element: <Navigate to="/" replace /> },
]);
