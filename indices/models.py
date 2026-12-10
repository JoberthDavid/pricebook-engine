"""Séries, grafias, valores, publicações (a fila) e revisões dos índices de reajustamento."""

from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

MONTH_NAMES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']


def month_label(value) -> str:
    return f'{MONTH_NAMES[value.month - 1]}/{value.year}' if value else '-'


class AdjustmentIndex(models.Model):
    """Uma série: o nome e o mês em que ela vale 100. Mudou a base, é outra série."""

    name = models.CharField(verbose_name='Nome', max_length=200)
    base_date = models.DateField(verbose_name='Base (mês = 100)')
    discontinued_after = models.DateField(
        verbose_name='Descontinuada após',
        null=True,
        blank=True,
        help_text='Último mês publicado, quando o DNIT descontinuou a série.',
    )
    notes = models.TextField(verbose_name='Observações', blank=True, default='')

    class Meta:
        verbose_name = 'Série de índice'
        verbose_name_plural = 'Séries de índices'
        ordering = ['base_date', 'name']
        constraints = [models.UniqueConstraint(fields=['name', 'base_date'], name='unique_index_name_base')]

    def __str__(self):
        return f'{self.name} ({month_label(self.base_date)} = 100)'


class AdjustmentIndexAlias(models.Model):
    """Uma grafia do nome da série nos PDFs, já normalizada (parsers_indices.names)."""

    index = models.ForeignKey(AdjustmentIndex, verbose_name='Série', on_delete=models.CASCADE, related_name='aliases')
    normalized_label = models.CharField(
        verbose_name='Grafia normalizada',
        max_length=200,
        db_index=True,
        help_text='Maiúsculas, sem acentos e sem pontuação; por exemplo "CONSULTORIA SUPERVISAO E PROJETOS".',
    )

    class Meta:
        verbose_name = 'Grafia'
        verbose_name_plural = 'Grafias'
        ordering = ['normalized_label']
        constraints = [
            models.UniqueConstraint(fields=['index', 'normalized_label'], name='unique_index_alias'),
        ]

    def __str__(self):
        return self.normalized_label


class IndexPublication(models.Model):
    """Um PDF enviado. Também é o item da fila de processamento (status)."""

    NA_FILA = 'NF'
    EM_ANDAMENTO = 'AN'
    GRAVADO = 'OK'
    RECUSADO = 'RE'
    FALHA = 'FA'
    CANCELADO = 'CA'
    STATUSES = [
        (NA_FILA, 'Na fila'),
        (EM_ANDAMENTO, 'Em andamento'),
        (GRAVADO, 'Gravado'),
        (RECUSADO, 'Recusado'),
        (FALHA, 'Falha'),
        (CANCELADO, 'Cancelado'),
    ]
    ACTIVE = (NA_FILA, EM_ANDAMENTO)

    file = models.FileField(
        verbose_name='Arquivo',
        upload_to='indices/publicacoes/',
        validators=[FileExtensionValidator(['pdf'])],
    )
    original_name = models.CharField(verbose_name='Nome do arquivo enviado', max_length=255)
    sha256 = models.CharField(verbose_name='SHA-256', max_length=64, unique=True)
    uploaded_at = models.DateTimeField(verbose_name='Enviado em', default=timezone.now)
    status = models.CharField(verbose_name='Situação', max_length=2, choices=STATUSES, default=NA_FILA, db_index=True)
    queued_at = models.DateTimeField(verbose_name='Entrada na fila', default=timezone.now)
    started_at = models.DateTimeField(verbose_name='Início', null=True, blank=True)
    finished_at = models.DateTimeField(verbose_name='Fim', null=True, blank=True)
    first_month = models.DateField(verbose_name='Primeiro mês', null=True, blank=True)
    last_month = models.DateField(verbose_name='Último mês', null=True, blank=True)
    values_count = models.IntegerField(verbose_name='Valores', default=0)
    new_values = models.IntegerField(verbose_name='Novos', default=0)
    revised_values = models.IntegerField(verbose_name='Revisados', default=0)
    summary = models.TextField(verbose_name='Resumo', blank=True, default='')
    issues = models.JSONField(verbose_name='Problemas', default=list, blank=True)

    class Meta:
        verbose_name = 'Publicação (PDF)'
        verbose_name_plural = 'Publicações (PDFs)'
        ordering = ['-pk']

    def __str__(self):
        return self.original_name


class AdjustmentIndexValue(models.Model):
    index = models.ForeignKey(AdjustmentIndex, verbose_name='Série', on_delete=models.CASCADE, related_name='values')
    month = models.DateField(verbose_name='Mês')
    value = models.DecimalField(verbose_name='Valor', max_digits=14, decimal_places=3)
    publication = models.ForeignKey(
        IndexPublication,
        verbose_name='Publicação',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='values',
    )

    class Meta:
        verbose_name = 'Valor de índice'
        verbose_name_plural = 'Valores de índices'
        ordering = ['index', 'month']
        constraints = [models.UniqueConstraint(fields=['index', 'month'], name='unique_index_month')]

    def __str__(self):
        return f'{self.index} {month_label(self.month)}: {self.value}'


class AdjustmentIndexRevision(models.Model):
    """Um valor já gravado que um PDF posterior mudou."""

    index = models.ForeignKey(AdjustmentIndex, verbose_name='Série', on_delete=models.CASCADE, related_name='revisions')
    month = models.DateField(verbose_name='Mês')
    old_value = models.DecimalField(verbose_name='Valor anterior', max_digits=14, decimal_places=3)
    new_value = models.DecimalField(verbose_name='Valor novo', max_digits=14, decimal_places=3)
    publication = models.ForeignKey(
        IndexPublication,
        verbose_name='Publicação',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='revisions',
    )
    revised_at = models.DateTimeField(verbose_name='Revisado em', default=timezone.now)

    class Meta:
        verbose_name = 'Revisão de valor'
        verbose_name_plural = 'Revisões de valores'
        ordering = ['-revised_at']

    def __str__(self):
        return f'{self.index} {month_label(self.month)}: {self.old_value} → {self.new_value}'
