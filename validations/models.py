"""
Validação das composições pelo composition-engine (outro repositório).

O pricebook-engine pede a validação (ação no admin, num SI): o pedido é
um ValidationRequest, processado em segundo plano pelo worker (app
workers), que chama o composition-engine pelo manifold-api, composição
por composição, e compara o custo calculado com o preço do SI.

A estrutura da composição (o analítico) é a mesma em todas as UFs, e a
mesma Composition é reaproveitada entre meses quando não muda. O custo
depende dos preços do mês, da UF e do sistema, que estão no sintético de
composições (SI). Por isso a validação é por composição e por SI, e não
um campo na Composition. Sem linha aqui, a composição ainda não foi
validada para aquele mês, UF e sistema.
"""

from decimal import Decimal

from django.db import models
from django.utils import timezone

from sicro.models import Composition, SourceFile
from sicro.usefuls.choices import SINTETICO


class ValidationRequest(models.Model):
    """Um pedido de validação das composições de um SI (mês, UF e sistema)."""

    NA_FILA = 'NF'
    EM_ANDAMENTO = 'AN'
    CONCLUIDO = 'OK'
    FALHA = 'FA'
    CANCELADO = 'CA'
    STATUSES = [
        (NA_FILA, 'Na fila'),
        (EM_ANDAMENTO, 'Em andamento'),
        (CONCLUIDO, 'Concluído'),
        (FALHA, 'Falha'),
        (CANCELADO, 'Cancelado'),
    ]
    ACTIVE = (NA_FILA, EM_ANDAMENTO)

    source_file = models.ForeignKey(
        SourceFile,
        verbose_name='Sintético de composições (preços da UF)',
        on_delete=models.CASCADE,
        related_name='validation_requests',
        limit_choices_to={'type_file': SINTETICO},
        )
    status = models.CharField(
        verbose_name='Situação',
        max_length=2,
        choices=STATUSES,
        default=NA_FILA,
        db_index=True,
        )
    tolerance = models.DecimalField(
        verbose_name='Tolerância (R$)',
        max_digits=10,
        decimal_places=5,
        default=Decimal('0.02'),
        help_text='Diferença máxima, em valor absoluto, para a composição contar como validada.',
        )
    queued_at = models.DateTimeField(verbose_name='Entrada na fila', default=timezone.now)
    started_at = models.DateTimeField(verbose_name='Início', null=True, blank=True)
    finished_at = models.DateTimeField(verbose_name='Fim', null=True, blank=True)
    total = models.IntegerField(verbose_name='Composições', default=0)
    processed = models.IntegerField(verbose_name='Processadas', default=0)
    validated = models.IntegerField(verbose_name='Validadas', default=0)
    divergent = models.IntegerField(verbose_name='Divergentes', default=0)
    failed = models.IntegerField(verbose_name='Com erro', default=0)
    elapsed_seconds = models.FloatField(
        verbose_name='Tempo de cálculo (s)',
        default=0,
        help_text='Soma do tempo das chamadas ao composition-engine, em segundos (também entre pausas do worker).',
        )
    summary = models.TextField(verbose_name='Resumo', blank=True, default='')
    codes = models.JSONField(
        verbose_name='Composições',
        default=list,
        blank=True,
        help_text='Códigos das composições a validar; vazio: todas as do analítico do mês.',
        )

    class Meta:
        verbose_name = 'Pedido de validação'
        verbose_name_plural = 'Pedidos de validação'
        ordering = ['-pk']

    def __str__(self):
        return f'{self.source_file} - {self.get_status_display()}'


class CompositionValidation(models.Model):

    VALIDADA = 'VA'
    DIVERGENTE = 'DI'
    ERRO = 'ER'
    STATUSES = [
        (VALIDADA, 'Validada'),
        (DIVERGENTE, 'Divergente'),
        (ERRO, 'Erro no cálculo'),
    ]

    composition = models.ForeignKey(
        Composition,
        verbose_name='Composição',
        on_delete=models.CASCADE,
        related_name='validations',
        )
    source_file = models.ForeignKey(
        SourceFile,
        verbose_name='Sintético de composições (preços da UF)',
        on_delete=models.CASCADE,
        related_name='composition_validations',
        limit_choices_to={'type_file': SINTETICO},
        )
    status = models.CharField(
        verbose_name='Situação',
        max_length=2,
        choices=STATUSES,
        db_index=True,
        )
    computed_cost = models.DecimalField(
        verbose_name='Custo calculado',
        max_digits=18,
        decimal_places=5,
        null=True,
        blank=True,
        )
    reference_cost = models.DecimalField(
        verbose_name='Custo de referência',
        max_digits=18,
        decimal_places=5,
        null=True,
        blank=True,
        )
    difference = models.DecimalField(
        verbose_name='Diferença (calculado - referência)',
        max_digits=18,
        decimal_places=5,
        null=True,
        blank=True,
        )
    message = models.TextField(
        verbose_name='Mensagem',
        blank=True,
        default='',
        )
    engine_version = models.CharField(
        verbose_name='Versão do composition-engine',
        max_length=50,
        blank=True,
        default='',
        )
    validated_at = models.DateTimeField(
        verbose_name='Validada em',
        default=timezone.now,
        )
    duration = models.FloatField(
        verbose_name='Tempo (s)',
        null=True,
        blank=True,
        help_text='Tempo da chamada ao composition-engine, pelo manifold-api, em segundos.',
        )
    request = models.ForeignKey(
        ValidationRequest,
        verbose_name='Pedido',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='results',
        )

    class Meta:
        verbose_name = 'Validação de composição'
        verbose_name_plural = 'Validações de composições'
        ordering = ['source_file', 'composition']
        constraints = [
            models.UniqueConstraint(
                fields=['composition', 'source_file'],
                name='unique_composition_validation',
            )
        ]

    def __str__(self):
        code = self.composition.generic_item.code if self.composition.generic_item else self.composition_id
        return f'{code} - {self.source_file} - {self.get_status_display()}'
