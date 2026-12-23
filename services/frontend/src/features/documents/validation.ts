import { ApiError } from "../../lib/apiClient";

export const MAX_FILE_BYTES = 200 * 1024;
export const MAX_DOCUMENTS = 20;
const ALLOWED_EXTENSIONS = [".txt", ".md"];

/** Fast client-side feedback; the server stays authoritative. */
export function validateFile(file: File, currentCount: number): string | null {
  const name = file.name.toLowerCase();
  if (!ALLOWED_EXTENSIONS.some((ext) => name.endsWith(ext))) {
    return `${file.name}: only .txt and .md files are supported.`;
  }
  if (file.size === 0) return `${file.name} is empty.`;
  if (file.size > MAX_FILE_BYTES) {
    return `${file.name} is larger than 200 KiB.`;
  }
  if (currentCount >= MAX_DOCUMENTS) {
    return `You can keep at most ${MAX_DOCUMENTS} documents. Delete one first.`;
  }
  return null;
}

/** Prefer the server's field message (errors.file) over the generic one. */
export function messageFromError(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    const errors = error.errors as { file?: unknown } | null;
    if (Array.isArray(errors?.file) && errors.file.length > 0) {
      return errors.file.map(String).join(" ");
    }
  }
  return error instanceof Error && error.message ? error.message : fallback;
}
