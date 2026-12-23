import { apiClient } from "../../lib/apiClient";

export type DocumentStatus = "pending" | "processing" | "ready" | "failed";

export interface UserDocument {
  id: number;
  filename: string;
  size_bytes: number;
  status: DocumentStatus;
  error: string | null;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export const documentsApi = {
  list: () => apiClient<{ results: UserDocument[] }>("/documents/"),
  upload: (file: File) => {
    // No Content-Type here: the browser sets the multipart boundary.
    const body = new FormData();
    body.append("file", file);
    return apiClient<UserDocument>("/documents/", { method: "POST", body });
  },
  remove: (id: number) =>
    apiClient<null>(`/documents/${id}/`, { method: "DELETE" }),
};
