"""Endpoints for a signed-in user's own uploaded documents."""

from __future__ import annotations

import logging

from drf_spectacular.utils import OpenApiTypes, extend_schema
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.status import HTTP_202_ACCEPTED
from rest_framework.views import APIView

from chatbot.models import Document
from chatbot.serializers import DocumentSerializer, DocumentUploadSerializer
from chatbot.services.documents import (
    MAX_UPLOAD_BYTES,
    create_document,
    delete_document,
)
from chatbot.tasks import process_document_task
from core.api import api_error, api_success

logger = logging.getLogger(__name__)

# Multipart framing adds a little to the file itself.
_MAX_REQUEST_BYTES = MAX_UPLOAD_BYTES + 56 * 1024
_TOO_LARGE = f"The file is larger than {MAX_UPLOAD_BYTES // 1024} KiB."


def _own_documents(user):
    """Only the caller's rows: another user's id is indistinguishable from a missing one."""
    return Document.objects.filter(owner=user)


class DocumentListCreateView(APIView):
    """List the caller's documents or upload a new one."""

    permission_classes = [IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    @property
    def throttle_scope(self):
        # Reading the list must not use up the upload allowance.
        request = getattr(self, "request", None)
        return "document_upload" if request and request.method == "POST" else None

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def get(self, request):
        documents = _own_documents(request.user)
        return api_success(
            data={"results": DocumentSerializer(documents, many=True).data}
        )

    @extend_schema(
        request={"multipart/form-data": DocumentUploadSerializer},
        responses={202: DocumentSerializer},
    )
    def post(self, request):
        # Refuse an over-large body before the framework reads it.
        try:
            declared = int(request.META.get("CONTENT_LENGTH") or 0)
        except ValueError:
            declared = 0
        if declared > _MAX_REQUEST_BYTES:
            return api_error(
                message="Invalid upload",
                errors={"file": [_TOO_LARGE]},
                status_code=400,
            )

        serializer = DocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = create_document(owner=request.user, **serializer.validated_data["file"])

        try:
            process_document_task.delay(document.id)
        except Exception as exc:
            logger.error(
                "document.enqueue_failed",
                extra={"document_id": document.id, "error_type": type(exc).__name__},
            )
            document.status = Document.Status.FAILED
            document.error = "Processing could not be started. Delete it and try again."
            document.text = ""
            document.save()

        logger.info(
            "document.uploaded",
            extra={"document_id": document.id, "user_id": request.user.id},
        )
        return api_success(
            data=DocumentSerializer(document).data,
            message="Document uploaded",
            status_code=HTTP_202_ACCEPTED,
        )


class DocumentDetailView(APIView):
    """Read or delete one of the caller's documents."""

    permission_classes = [IsAuthenticated]

    def _get(self, request, pk):
        return _own_documents(request.user).filter(pk=pk).first()

    @extend_schema(responses=DocumentSerializer)
    def get(self, request, pk):
        document = self._get(request, pk)
        if document is None:
            return api_error(message="Document not found", status_code=404)
        return api_success(data=DocumentSerializer(document).data)

    @extend_schema(responses=OpenApiTypes.OBJECT)
    def delete(self, request, pk):
        document = self._get(request, pk)
        if document is None:
            return api_error(message="Document not found", status_code=404)
        delete_document(document)
        logger.info(
            "document.deleted",
            extra={"document_id": pk, "user_id": request.user.id},
        )
        return api_success(data=None, message="Document deleted")
