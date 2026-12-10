"""Peças de API comuns às fontes (o core não expõe rotas próprias)."""

from rest_framework import serializers

from core.models import File


class FileSerializer(serializers.ModelSerializer):
    """O arquivo recebido (core.File), aninhado nas publicações de cada fonte."""

    class Meta:
        model = File
        fields = ["id", "kind", "original_name", "sha256", "file_format", "size", "uploaded_at"]


class PublicationSerializer(serializers.ModelSerializer):
    """Base das publicações (índices, ANP): o arquivo, a situação e o resultado do processamento."""

    file = FileSerializer(source="upload", read_only=True)
    status_display = serializers.CharField(source="get_status_display", read_only=True)

    publication_fields = [
        "id", "file", "status", "status_display", "queued_at", "started_at", "finished_at", "first_month",
        "last_month", "values_count", "new_values", "revised_values", "summary", "issues",
    ]  # fmt: skip
