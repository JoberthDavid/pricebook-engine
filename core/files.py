"""
Gravação dos arquivos recebidos (core.File), para todos os apps de fonte.

    describe(content, name)  nome original, SHA-256, formato e tamanho
    identical(sha256)        o File já gravado com o mesmo conteúdo, se houver
    store(kind, name, content)
                             grava o arquivo (storage configurado: S3 em
                             produção) ou recusa conteúdo repetido
    delete_with(Model)       apaga o File quando o registro do app que
                             aponta para ele (campo `upload`) é apagado,
                             para que o mesmo arquivo possa ser reenviado
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

from django.core.files.base import ContentFile
from django.db.models.signals import post_delete

from core.models import File

_SIGNATURES = (
    (b"%PDF", "pdf"),
    (b"PK\x03\x04", "xlsx"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "xls"),
)


def detect_format(content: bytes) -> str:
    """Formato pela assinatura do conteúdo ('' quando desconhecido)."""
    for signature, file_format in _SIGNATURES:
        if content.startswith(signature):
            return file_format
    return ""


def describe(content: bytes, name: str) -> dict:
    return {
        "original_name": name.replace("\\", "/").rsplit("/", 1)[-1][:255],
        "sha256": hashlib.sha256(content).hexdigest(),
        "file_format": detect_format(content),
        "size": len(content),
    }


def identical(sha256: str, *, exclude_pk: int | None = None) -> File | None:
    found = File.objects.filter(sha256=sha256)
    if exclude_pk is not None:
        found = found.exclude(pk=exclude_pk)
    return found.first()


@dataclass(frozen=True)
class Stored:
    file: File | None  # None quando recusado
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.file is not None


def store(kind: str, name: str, content: bytes) -> Stored:
    details = describe(content, name)
    existing = identical(details["sha256"])
    if existing is not None:
        return Stored(None, f"conteúdo idêntico ao de {existing.original_name!r}, já enviado")
    record = File(kind=kind, **details)
    record.file.save(details["original_name"], ContentFile(content), save=False)
    record.save()
    return Stored(record)


def read(record: File) -> bytes:
    with record.file.open("rb") as handle:
        return handle.read()


def _delete_upload(sender, instance, **kwargs):
    upload_id = getattr(instance, "upload_id", None)
    if upload_id:
        File.objects.filter(pk=upload_id).delete()


def delete_with(model) -> None:
    post_delete.connect(_delete_upload, sender=model, dispatch_uid=f"core.files.delete_with.{model._meta.label}")
