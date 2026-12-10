"""
Arquivos recebidos pelo sistema, de qualquer fonte: os relatórios do
SICRO, os PDFs de índices de reajustamento do DNIT, as planilhas de
preços da ANP (e, no futuro, SINAPI e outras).

O core guarda o arquivo e o que vem dele (nome, conteúdo, formato,
impressão digital); o que o arquivo significa fica no app da fonte, que
aponta para o `File` (sicro.SourceFile, indices.IndexPublication,
anp.PricePublication). O core não importa nenhum desses apps.
"""

from django.db import models
from django.utils import timezone

SICRO = 'sicro'
INDICES_DNIT = 'indices'
ANP = 'anp'
KINDS = [
    (SICRO, 'SICRO'),
    (INDICES_DNIT, 'Índices de reajustamento (DNIT)'),
    (ANP, 'Preços ANP de asfaltos'),
]

FORMATS = [
    ('xlsx', 'xlsx'),
    ('xls', 'xls'),
    ('pdf', 'PDF'),
]


def upload_path(instance, filename):
    return f'core/arquivos/{instance.kind}/{filename}'


class File(models.Model):

    kind = models.CharField(verbose_name='Fonte', max_length=20, choices=KINDS, db_index=True)
    file = models.FileField(verbose_name='Arquivo', upload_to=upload_path, max_length=255)
    original_name = models.CharField(verbose_name='Nome do arquivo enviado', max_length=255)
    sha256 = models.CharField(
        verbose_name='SHA-256 do conteúdo',
        max_length=64,
        unique=True,
        help_text='Impressão digital do conteúdo: identifica o arquivo exato e impede reenviar um idêntico.',
    )
    file_format = models.CharField(verbose_name='Formato', max_length=4, choices=FORMATS, blank=True, default='')
    size = models.BigIntegerField(verbose_name='Tamanho (bytes)', default=0)
    uploaded_at = models.DateTimeField(verbose_name='Enviado em', default=timezone.now)

    class Meta:
        verbose_name = 'Arquivo'
        verbose_name_plural = 'Arquivos'
        ordering = ['-uploaded_at', '-pk']

    def __str__(self):
        return self.original_name
