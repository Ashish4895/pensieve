import CloudUploadOutlinedIcon from "@mui/icons-material/CloudUploadOutlined";
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  Stack,
  Typography,
} from "@mui/material";
import { useRef, useState, type DragEvent } from "react";

import type { UserDocument } from "./documentsApi";
import { useDocuments } from "./useDocuments";
import { MAX_DOCUMENTS } from "./validation";

function formatSize(bytes: number) {
  return bytes < 1024 ? `${bytes} B` : `${(bytes / 1024).toFixed(1)} KiB`;
}

function StatusChip({ doc }: { doc: UserDocument }) {
  if (doc.status === "ready") {
    return (
      <Chip
        size="small"
        color="success"
        label={`Ready · ${doc.chunk_count} ${doc.chunk_count === 1 ? "chunk" : "chunks"}`}
      />
    );
  }
  if (doc.status === "failed") {
    return (
      <Chip
        size="small"
        color="error"
        label={`Failed: ${doc.error || "processing error"}`}
      />
    );
  }
  return (
    <Chip
      size="small"
      icon={<CircularProgress size={12} aria-hidden />}
      label={doc.status === "pending" ? "Queued" : "Processing"}
    />
  );
}

export default function DocumentsPage() {
  const {
    documents,
    uploading,
    loading,
    loadError,
    actionError,
    upload,
    remove,
  } = useDocuments();
  const inputRef = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<UserDocument | null>(null);

  const rows = [...uploading, ...documents];

  const pick = (files: FileList | null) => {
    if (!files) return;
    // Sequential, so the 20 document limit is checked against each upload.
    void (async () => {
      for (const file of Array.from(files)) await upload(file);
    })();
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    pick(event.dataTransfer.files);
  };

  const confirmDelete = async () => {
    const target = pendingDelete;
    setPendingDelete(null);
    if (target) await remove(target.id);
  };

  return (
    <Stack spacing={3}>
      <Box>
        <Typography variant="h4" fontWeight={700}>
          Documents
        </Typography>
        <Typography color="text.secondary">
          Upload .txt or .md files (up to 200 KiB each). {rows.length} of{" "}
          {MAX_DOCUMENTS} used.
        </Typography>
      </Box>

      <Box
        role="button"
        tabIndex={0}
        aria-label="Upload documents: drop files here or press Enter to choose"
        onClick={() => inputRef.current?.click()}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        sx={{
          p: 3,
          textAlign: "center",
          cursor: "pointer",
          border: "2px dashed var(--border)",
          borderRadius: 3,
          background: dragging ? "var(--glass-subtle)" : "transparent",
          "&:focus-visible": { outline: "2px solid currentColor" },
        }}
      >
        <CloudUploadOutlinedIcon aria-hidden />
        <Typography>Drag and drop files here</Typography>
        <Button
          variant="contained"
          sx={{ mt: 1 }}
          onClick={(event) => {
            event.stopPropagation();
            inputRef.current?.click();
          }}
        >
          Choose files
        </Button>
        <input
          ref={inputRef}
          type="file"
          hidden
          multiple
          accept=".txt,.md,text/plain,text/markdown"
          data-testid="document-input"
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => {
            pick(event.target.files);
            event.target.value = "";
          }}
        />
      </Box>

      {actionError && <Alert severity="error">{actionError}</Alert>}
      {loadError && <Alert severity="error">{loadError}</Alert>}

      {loading && rows.length === 0 ? (
        <Box sx={{ display: "grid", placeItems: "center", py: 6 }}>
          <CircularProgress aria-label="Loading documents" />
        </Box>
      ) : rows.length === 0 && !loadError ? (
        <Typography color="text.secondary">
          No documents yet. Only you can search your documents, and answers in
          chat cite them when they are used.
        </Typography>
      ) : (
        <Stack component="ul" spacing={1} sx={{ listStyle: "none", p: 0, m: 0 }}>
          {rows.map((doc) => (
            <Stack
              component="li"
              key={doc.id}
              direction={{ xs: "column", sm: "row" }}
              spacing={1}
              alignItems={{ sm: "center" }}
              justifyContent="space-between"
              sx={{ borderBottom: "1px solid var(--border)", py: 1 }}
            >
              <Box sx={{ minWidth: 0 }}>
                <Typography fontWeight={600} noWrap>
                  {doc.filename}
                </Typography>
                <Typography variant="body2" color="text.secondary">
                  {formatSize(doc.size_bytes)}
                </Typography>
              </Box>
              <Stack direction="row" spacing={1} alignItems="center">
                <StatusChip doc={doc} />
                <Button
                  size="small"
                  color="error"
                  disabled={doc.id < 0}
                  aria-label={`Delete ${doc.filename}`}
                  onClick={() => setPendingDelete(doc)}
                >
                  Delete
                </Button>
              </Stack>
            </Stack>
          ))}
        </Stack>
      )}

      <Dialog open={pendingDelete !== null} onClose={() => setPendingDelete(null)}>
        <DialogTitle>Delete document?</DialogTitle>
        <DialogContent>
          <DialogContentText>
            {pendingDelete?.filename} will be removed and no longer searchable.
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPendingDelete(null)}>Cancel</Button>
          <Button color="error" onClick={() => void confirmDelete()}>
            Delete
          </Button>
        </DialogActions>
      </Dialog>
    </Stack>
  );
}
