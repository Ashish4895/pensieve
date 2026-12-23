from __future__ import annotations

from rest_framework import serializers

from chatbot.models import Document
from chatbot.services.documents import (
    ALLOWED_EXTENSIONS,
    MAX_UPLOAD_BYTES,
    sanitise_filename,
)


class DocumentSerializer(serializers.ModelSerializer):
    """Public shape of an uploaded document. The stored text is never exposed."""

    error = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = (
            "id",
            "filename",
            "size_bytes",
            "status",
            "error",
            "chunk_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields

    def get_error(self, obj: Document) -> str | None:
        return obj.error or None


class DocumentUploadSerializer(serializers.Serializer):
    """Validates one uploaded file and exposes ``filename``, ``text``, ``size_bytes``."""

    file = serializers.FileField(allow_empty_file=True, use_url=False)

    def validate_file(self, upload):
        filename = sanitise_filename(upload.name)
        if not filename.lower().endswith(ALLOWED_EXTENSIONS):
            raise serializers.ValidationError("Only .txt and .md files are accepted.")
        if upload.size > MAX_UPLOAD_BYTES:
            raise serializers.ValidationError(
                f"The file is larger than {MAX_UPLOAD_BYTES // 1024} KiB."
            )
        # Read in memory, bounded one byte past the limit in case size lied.
        raw = upload.read(MAX_UPLOAD_BYTES + 1)
        if len(raw) > MAX_UPLOAD_BYTES:
            raise serializers.ValidationError(
                f"The file is larger than {MAX_UPLOAD_BYTES // 1024} KiB."
            )
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise serializers.ValidationError("The file must be valid UTF-8 text.")
        if "\x00" in text:
            raise serializers.ValidationError("The file must be plain text.")
        if not text.strip():
            raise serializers.ValidationError("The file is empty.")
        return {"filename": filename, "text": text, "size_bytes": len(raw)}
