"""
Validação das composições pelo composition-engine (outro repositório).

A estrutura da composição (o analítico) é a mesma em todas as UFs, e a
mesma Composition é reaproveitada entre meses quando não muda. O custo
depende dos preços do mês, da UF e do sistema, que estão no sintético de
composições (SI). Por isso a validação é por composição e por SI, e não
um campo na Composition. Sem linha aqui, a composição ainda não foi
validada para aquele mês, UF e sistema. Quem grava é o
composition-engine, pela API (POST /validacoes-composicoes/, com token).
"""

from django.db import models
from django.utils import timezone

from core.models import Composition, SourceFile
from core.usefuls.choices import SINTETICO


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
