"""
Fila e histórico de processamento dos arquivos.

Cada pedido de processamento de um arquivo é um IngestionRun: ele nasce
"na fila", o worker (ingestion.jobs, chamado pelo app workers) o passa
para "em andamento" e depois para o resultado. O registro fica como
histórico, inclusive quando o arquivo é recusado. Cada problema
encontrado gera um IngestionIssue.

O catálogo do SICRO (SourceFile e o resto) fica em sicro.models.
"""

from django.db import models
from django.utils import timezone

from sicro.models import SourceFile


class IngestionRun(models.Model):

    NA_FILA = 'NF'
    EM_ANDAMENTO = 'AN'
    GRAVADO = 'OK'
    PARCIAL = 'PA'
    RECUSADO = 'RE'
    FALHA = 'FA'
    CANCELADO = 'CA'
    OUTCOMES = [
        (NA_FILA, 'Na fila'),
        (EM_ANDAMENTO, 'Em andamento'),
        (GRAVADO, 'Gravado'),
        (PARCIAL, 'Gravado com composições ignoradas'),
        (RECUSADO, 'Recusado'),
        (FALHA, 'Falha inesperada'),
        (CANCELADO, 'Cancelado'),
    ]
    ACTIVE = (NA_FILA, EM_ANDAMENTO)

    source_file = models.ForeignKey(
        SourceFile,
        verbose_name='Arquivo de origem',
        on_delete=models.CASCADE,
        related_name='ingestion_runs',
        )
    queued_at = models.DateTimeField(
        verbose_name='Entrada na fila',
        default=timezone.now,
        )
    started_at = models.DateTimeField(
        verbose_name='Início',
        null=True,
        blank=True,
        )
    finished_at = models.DateTimeField(
        verbose_name='Fim',
        null=True,
        blank=True,
        )
    outcome = models.CharField(
        verbose_name='Resultado',
        max_length=2,
        choices=OUTCOMES,
        default=EM_ANDAMENTO,
        db_index=True,
        )
    summary = models.TextField(
        verbose_name='Resumo',
        blank=True,
        default='',
        )
    items = models.IntegerField(verbose_name='Itens', default=0)
    monetary_values = models.IntegerField(verbose_name='Valores monetários', default=0)
    compositions = models.IntegerField(verbose_name='Composições gravadas', default=0)
    inputs = models.IntegerField(verbose_name='Insumos gravados', default=0)
    skipped_compositions = models.IntegerField(verbose_name='Composições ignoradas', default=0)
    errors = models.IntegerField(verbose_name='Erros', default=0)
    warnings = models.IntegerField(verbose_name='Avisos', default=0)
    derive_missing_quantity = models.BooleanField(
        verbose_name='Quantidade em branco pelo custo da linha',
        default=False,
        help_text=(
            'Analítico em PDF: a linha de insumo sem quantidade (fora equipamentos) tem a quantidade '
            'calculada por custo total ÷ custo unitário da linha.'
        ),
        )

    class Meta:
        verbose_name = 'Processamento'
        verbose_name_plural = 'Processamentos'
        ordering = ['-pk']

    def __str__(self):
        return f'{self.source_file} - {self.queued_at:%d/%m/%Y %H:%M} - {self.get_outcome_display()}'


class IngestionIssue(models.Model):

    RECUSA = 'RE'
    IGNORADA = 'IG'
    AVISO = 'AV'
    ACTIONS = [
        (RECUSA, 'Recusou o arquivo'),
        (IGNORADA, 'Composição ignorada'),
        (AVISO, 'Aviso'),
    ]

    COMPOSICAO = 'CO'
    MATERIAL_ = 'MA'
    MAO_DE_OBRA = 'MO'
    EQUIPAMENTO_ = 'EQ'
    ARQUIVO = 'AR'
    ITEM_KINDS = [
        (COMPOSICAO, 'Composição'),
        (MATERIAL_, 'Material'),
        (MAO_DE_OBRA, 'Mão de obra'),
        (EQUIPAMENTO_, 'Equipamento'),
        (ARQUIVO, 'Arquivo'),
    ]

    run = models.ForeignKey(
        IngestionRun,
        verbose_name='Processamento',
        on_delete=models.CASCADE,
        related_name='issues',
        )
    action = models.CharField(
        verbose_name='Efeito',
        max_length=2,
        choices=ACTIONS,
        )
    item_kind = models.CharField(
        verbose_name='Tipo de item',
        max_length=2,
        choices=ITEM_KINDS,
        )
    code = models.CharField(
        verbose_name='Código',
        max_length=20,
        blank=True,
        default='',
        db_index=True,
        )
    related_code = models.CharField(
        verbose_name='Código citado',
        max_length=20,
        blank=True,
        default='',
        db_index=True,
        )
    location = models.CharField(
        verbose_name='Local no arquivo',
        max_length=100,
        blank=True,
        default='',
        )
    message = models.TextField(
        verbose_name='Problema',
        )

    class Meta:
        verbose_name = 'Problema de processamento'
        verbose_name_plural = 'Problemas de processamento'
        ordering = ['run', 'pk']

    def __str__(self):
        return f'{self.get_action_display()}: {self.code or "-"} - {self.message[:80]}'

    @classmethod
    def current(cls):
        """Problemas do último processamento de cada arquivo (os anteriores já foram superados)."""
        newer = IngestionRun.objects.filter(source_file=models.OuterRef('run__source_file'), pk__gt=models.OuterRef('run_id'))
        return cls.objects.filter(~models.Exists(newer))
