import { useCallback, useEffect, useRef, useState } from "react";

import { useAppSelector } from "../../app/hooks";
import { documentsApi, type UserDocument } from "./documentsApi";
import { messageFromError, validateFile } from "./validation";

export const POLL_INTERVAL_MS = 3000;

const isActive = (doc: UserDocument) =>
  doc.status === "pending" || doc.status === "processing";

/**
 * Document list state. Only metadata is held; file contents are read by the
 * browser for the upload and never kept. Polls while a document is in flight.
 */
export function useDocuments() {
  const signedIn = useAppSelector((state) => Boolean(state.auth.access));
  const [documents, setDocuments] = useState<UserDocument[]>([]);
  // Rows shown right after a file is chosen, until the server answers.
  const [uploading, setUploading] = useState<UserDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const tempId = useRef(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const refresh = useCallback(async () => {
    try {
      const data = await documentsApi.list();
      if (!mounted.current) return;
      setDocuments(data.results);
      setLoadError(null);
    } catch (error) {
      if (!mounted.current) return;
      setLoadError(messageFromError(error, "Failed to load documents"));
    } finally {
      if (mounted.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (signedIn) void refresh();
  }, [signedIn, refresh]);

  const polling = signedIn && documents.some(isActive);
  useEffect(() => {
    if (!polling) return;
    const tick = () => {
      if (document.visibilityState === "visible") void refresh();
    };
    const timer = setInterval(tick, POLL_INTERVAL_MS);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, [polling, refresh]);

  const upload = useCallback(
    async (file: File) => {
      setActionError(null);
      const problem = validateFile(file, documents.length + uploading.length);
      if (problem) {
        setActionError(problem);
        return;
      }
      tempId.current -= 1;
      const now = new Date().toISOString();
      const temp: UserDocument = {
        id: tempId.current,
        filename: file.name,
        size_bytes: file.size,
        status: "pending",
        error: null,
        chunk_count: 0,
        created_at: now,
        updated_at: now,
      };
      setUploading((rows) => [temp, ...rows]);
      try {
        const created = await documentsApi.upload(file);
        if (!mounted.current) return;
        setDocuments((rows) => [
          created,
          ...rows.filter((row) => row.id !== created.id),
        ]);
      } catch (error) {
        if (mounted.current) {
          setActionError(messageFromError(error, "Upload failed"));
        }
      } finally {
        if (mounted.current) {
          setUploading((rows) => rows.filter((row) => row.id !== temp.id));
        }
      }
    },
    [documents.length, uploading.length],
  );

  const remove = useCallback(async (id: number) => {
    setActionError(null);
    try {
      await documentsApi.remove(id);
      if (mounted.current) {
        setDocuments((rows) => rows.filter((row) => row.id !== id));
      }
    } catch (error) {
      if (mounted.current) {
        setActionError(messageFromError(error, "Delete failed"));
      }
    }
  }, []);

  return {
    documents,
    uploading,
    loading,
    loadError,
    actionError,
    clearActionError: () => setActionError(null),
    upload,
    remove,
    refresh,
  };
}
