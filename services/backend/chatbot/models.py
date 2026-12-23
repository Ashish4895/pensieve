from django.conf import settings
from django.db import models
from pgvector.django import VectorField


class Message(models.Model):
    session_id = models.CharField(max_length=100, default="default")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="chat_messages",
    )
    role = models.CharField(max_length=20)  # "user" or "model"
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [
            models.Index(fields=["session_id", "user"]),
        ]

    def __str__(self):
        return f"{self.role}: {self.content[:30]}..."


# gemini-embedding-2 default output size observed in this project
EMBEDDING_DIMENSIONS = 3072


class Document(models.Model):
    """A text file uploaded by a user, searchable only by that user."""

    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSING = "processing"
        READY = "ready"
        FAILED = "failed"

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    # Display only: never used as a filesystem path.
    filename = models.CharField(max_length=255)
    size_bytes = models.PositiveIntegerField()
    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING
    )
    # Short safe message for the owner, never a raw provider error.
    error = models.CharField(max_length=255, blank=True, default="")
    # Held only until processing ends, then cleared.
    text = models.TextField(blank=True, default="")
    chunk_count = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["owner", "-created_at"])]

    def __str__(self):
        return f"{self.filename} ({self.status})"


class DocumentChunk(models.Model):
    # Null means the shared corpus from admin ingest, visible to everyone.
    document = models.ForeignKey(
        Document,
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="chunks",
    )
    source_name = models.CharField(max_length=255)
    content = models.TextField()
    embedding = VectorField(dimensions=EMBEDDING_DIMENSIONS)

    def __str__(self):
        return f"{self.source_name} - Chunk {self.id}"
