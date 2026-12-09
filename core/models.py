from decimal import Decimal

from django.db import models
from django.core.validators import FileExtensionValidator
from django.urls import reverse
from django.utils import timezone

from core.usefuls.choices import *

FILE_FORMATS = [
    ('xlsx', 'xlsx'),
    ('pdf', 'PDF'),
]


class SourceFile(models.Model):

    methodology = models.CharField(
        verbose_name="Metodologia",
        max_length=2,
        choices=METHODOLOGY,
        default=SICRO,
        )
    data_base = models.DateField(
        verbose_name="Data-base",
        auto_now=False, auto_now_add=False
        )
    source_file = models.FileField(
        verbose_name="Arquivo de origem",
        upload_to='core/file_uploaded/',
        validators=[FileExtensionValidator(['xlsx', 'pdf'])]
        )
    uf = models.CharField(
        verbose_name="UF",
        max_length=2,
        choices=UF,
        )
    type_system = models.CharField(
        verbose_name="Tipo de sistema",
        max_length=2,
        choices=TYPE_SYSTEM,
        default=NAO_APLICAVEL,
        )
    type_file = models.CharField(
        verbose_name="Tipo de arquivo",
        max_length=2,
        choices=FILE,
        )
    status = models.BooleanField(
        verbose_name="Arquivo processado",
        default=False,
    )
    # Preenchidos no envio (ingestion.upload.describe), a partir do conteúdo.
    original_name = models.CharField(
        verbose_name="Nome do arquivo enviado",
        max_length=255,
        blank=True,
        default='',
    )
    sha256 = models.CharField(
        verbose_name="SHA-256 do conteúdo",
        max_length=64,
        blank=True,
        default='',
        db_index=True,
        help_text="Impressão digital do conteúdo: identifica o arquivo exato e impede reenviar um idêntico.",
    )
    file_format = models.CharField(
        verbose_name="Formato",
        max_length=4,
        choices=FILE_FORMATS,
        blank=True,
        default='',
    )
    uploaded_at = models.DateTimeField(
        verbose_name="Enviado em",
        default=timezone.now,
    )

    class Meta:
        verbose_name="Arquivo de origem"
        verbose_name_plural="Arquivos de origem"
        # O analítico é a estrutura das composições, igual em todas as UFs
        # e nos dois sistemas: um por mês. Os sintéticos são preços: um
        # por mês, UF, sistema e tipo.
        constraints = [
            models.UniqueConstraint(
               fields=['methodology', 'data_base'],
               condition=models.Q(type_file=ANALITICO),
               name="unique_analytic_per_data_base"
            ),
            models.UniqueConstraint(
               fields=['methodology', 'data_base', 'uf', 'type_system', 'type_file'],
               condition=~models.Q(type_file=ANALITICO),
               name="unique_synthetic_per_uf"
            ),
        ]

    def __str__(self):
        return " - ".join([self.methodology, self.uf, self.parser_data_base_to_string(), self.type_system, self.type_file])
    
    def format_data_base(self):
        return self.data_base.__format__("%m/%Y")

    def parser_data_base_to_string(self):
        return str(self.format_data_base())

    def get_absolute_url(self):
        # Registro na API (rota "arquivos-base" do api/urls.py). Usado pelo
        # botão "Ver no site" do admin. Antes apontava para /scraper/<id>/,
        # que não tinha rota e levava a 404.
        return reverse('SourceFile-detail', args=[self.pk])
    

class Unit(models.Model):

    unit = models.CharField(
        verbose_name="Unidade",
        max_length=10,
        default=None,
        )
    dimensional = models.CharField(
        verbose_name="Dimensão",
        max_length=30,
        default=None,
        blank=True,
        null=True,
        )

    class Meta:
        verbose_name="Unidade"
        verbose_name_plural="Unidades"
        constraints = [
            models.UniqueConstraint(
               fields=['unit',],
               name="unique_unit"
            )
        ]

    def __str__(self):
        return str(self.unit)


class GenericItem(models.Model):
    
    code = models.CharField(
        verbose_name="Código",
        max_length=20,
        unique=True,
        blank=False,
        editable=False,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='items',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Item genérico"
        verbose_name_plural="Itens genéricos"
        constraints = [
            models.UniqueConstraint(
               fields=['code',],
               name="unique_generic_item"
            )
        ]

    def __str__(self):
        return str(self.code)


class GenericDescription(models.Model):

    generic_items = models.ManyToManyField(
        GenericItem,
        verbose_name="Código",
        related_name='descriptions',
        default=None,
        blank=True,
        )
    description = models.TextField(
        verbose_name="Descrição",
        blank=True,
        unique=True,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='descriptions',
        default=None,
        blank=True,
        )
    group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=GENERIC_GROUP,
        default=None,
        )

    class Meta:
        verbose_name="Descrição genérica"
        verbose_name_plural="Descrições genéricas"
        constraints = [
            models.UniqueConstraint(
               fields=['description','group'],
               name="unique_generic_description"
            )
        ]

    def __str__(self):
        return str(self.description)

 
class MonetaryValue(models.Model):

    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='values',
        default=None,
        null=True,
        blank=True,
        )
    source_file = models.ForeignKey(
        SourceFile,
        verbose_name="Arquivo de origem",
        on_delete=models.CASCADE,
        related_name='values',
        default=None,
        null=True,
        blank=True,
    )
    monetary_value = models.DecimalField(
        verbose_name="Valor monetário",
        max_digits=12,
        decimal_places=4,
        default=Decimal(0.0),
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='values',
        default=None,
        null=True,
        blank=True,
        )
    classification = models.CharField(
        verbose_name="Classificação",
        max_length=2,
        choices=MONETARY,
        default=CUSTO,
        )
    group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=GENERIC_GROUP,
        default=None,
        )
    type_system = models.CharField(
        verbose_name="Tipo de sistema",
        max_length=2,
        choices=TYPE_SYSTEM,
        default=NAO_APLICAVEL,
        )

    class Meta:
        verbose_name="Valor monetário"
        verbose_name_plural="Valores monetários"
        constraints = [
            models.UniqueConstraint(
               fields=['generic_item', 'source_file', 'classification'],
               name="unique_monetary_value"
            )
        ]


class Composition(models.Model):

    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='compositions',
        default=None,
        null=True,
        blank=True,
        )
    generic_description = models.ForeignKey(
        GenericDescription,
        verbose_name="Descrição",
        on_delete=models.CASCADE,
        related_name='compositions',
        default=None,
        null=True,
        blank=True,
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='compositions',
        default=None,
        null=True,
        blank=True,
        )
    fic = models.DecimalField(
        verbose_name="FIC",
        max_digits=18,
        decimal_places=5,
        default=Decimal(0.0),
        )
    production = models.DecimalField(
        verbose_name="Produção",
        max_digits=18,
        decimal_places=5
        )
    composition_group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=COMPOSITION_GROUP,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='compositions',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Composição"
        verbose_name_plural="Composições"
        constraints = [
            models.UniqueConstraint(
               fields=['generic_item', 'unit', 'fic', 'production', 'composition_group'],
               name="unique_composition"
            )
        ]

    def __str__(self):
        return str(self.generic_item) + ' - ' + str(self.generic_description)


class EquipmentItem(models.Model):

    composition = models.ForeignKey(
        Composition,
        verbose_name="Composição",
        on_delete=models.CASCADE,
        related_name='equipments',
        default=None,
        null=True,
        blank=True,
        )
    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='equipments',
        default=None,
        null=True,
        blank=True,
        )
    generic_description = models.ForeignKey(
        GenericDescription,
        verbose_name="Descrição",
        on_delete=models.CASCADE,
        related_name='equipments',
        default=None,
        null=True,
        blank=True,
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='equipments',
        default=None,
        null=True,
        blank=True,
        )
    input_quantity = models.DecimalField(
        verbose_name="Quantidade",
        max_digits=18,
        decimal_places=5,
        )
    input_use = models.DecimalField(
        verbose_name="Utilização",
        max_digits=18,
        decimal_places=5,
        default=None,
        null=True,
        blank=True,
        )
    input_group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=INPUT_GROUP,
        default=EQUIPAMENTO,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='equipments',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Equipamento"
        verbose_name_plural="Equipamentos"
        constraints = [
            models.UniqueConstraint(
               fields=['composition', 'generic_item', 'input_quantity', 'input_use'],
               name="unique_equipment_item"
            )
        ]
    
    def __str__(self):
        return str(self.composition.generic_item.code) + ' - ' + str(self.generic_item) + ' - ' + str(self.generic_description)


class WorkmanItem(models.Model):

    composition = models.ForeignKey(
        Composition,
        verbose_name="Composição",
        on_delete=models.CASCADE,
        related_name='workmen',
        default=None,
        null=True,
        blank=True,
        )
    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='workmen',
        default=None,
        null=True,
        blank=True,
        )
    generic_description = models.ForeignKey(
        GenericDescription,
        verbose_name="Descrição",
        on_delete=models.CASCADE,
        related_name='workmen',
        default=None,
        null=True,
        blank=True,
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='workmen',
        default=None,
        null=True,
        blank=True,
        )
    input_quantity = models.DecimalField(
        verbose_name="Quantidade",
        max_digits=18,
        decimal_places=5,
        )
    input_group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=INPUT_GROUP,
        default=MAODEOBRA,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='workmen',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Mão-de-obra"
        verbose_name_plural="Mão-de-obra"
        constraints = [
            models.UniqueConstraint(
               fields=['composition', 'generic_item', 'input_quantity'],
               name="unique_workman_item"
            )
        ]
    
    def __str__(self):
        return str(self.composition.generic_item.code) + ' - ' + str(self.generic_item) + ' - ' + str(self.generic_description)


class MaterialItem(models.Model):

    composition = models.ForeignKey(
        Composition,
        verbose_name="Composição",
        on_delete=models.CASCADE,
        related_name='materials',
        default=None,
        null=True,
        blank=True,
        )
    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='materials',
        default=None,
        null=True,
        blank=True,
        )
    generic_description = models.ForeignKey(
        GenericDescription,
        verbose_name="Descrição",
        on_delete=models.CASCADE,
        related_name='materials',
        default=None,
        null=True,
        blank=True,
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='materials',
        default=None,
        null=True,
        blank=True,
        )
    input_quantity = models.DecimalField(
        verbose_name="Quantidade",
        max_digits=18,
        decimal_places=5,
        )
    input_group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=INPUT_GROUP,
        default=MATERIAL,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='materials',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Material"
        verbose_name_plural="Materiais"
        constraints = [
            models.UniqueConstraint(
               fields=['composition', 'generic_item', 'input_quantity'],
               name="unique_material_item"
            )
        ]
    
    def __str__(self):
        return str(self.composition.generic_item.code) + ' - ' + str(self.generic_item) + ' - ' + str(self.generic_description)
    

class AuxiliaryActivityItem(models.Model):

    composition = models.ForeignKey(
        Composition,
        verbose_name="Composição",
        on_delete=models.CASCADE,
        related_name='activities',
        default=None,
        null=True,
        blank=True,
        )
    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='activities',
        default=None,
        null=True,
        blank=True,
        )
    generic_description = models.ForeignKey(
        GenericDescription,
        verbose_name="Descrição",
        on_delete=models.CASCADE,
        related_name='activities',
        default=None,
        null=True,
        blank=True,
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='activities',
        default=None,
        null=True,
        blank=True,
        )
    input_quantity = models.DecimalField(
        verbose_name="Quantidade",
        max_digits=18,
        decimal_places=5,
        )
    input_group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=INPUT_GROUP,
        default=AUXILIAR,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='activities',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Atividade auxiliar"
        verbose_name_plural="Atividades auxiliares"
        constraints = [
            models.UniqueConstraint(
               fields=['composition', 'generic_item', 'input_quantity'],
               name="unique_activity_item"
            )
        ]
    
    def __str__(self):
        return str(self.composition.generic_item.code) + ' - ' + str(self.generic_item) + ' - ' + str(self.generic_description)


class TransportItem(models.Model):

    composition = models.ForeignKey(
        Composition,
        verbose_name="Composição",
        on_delete=models.CASCADE,
        related_name='transports',
        default=None,
        null=True,
        blank=True,
        )
    generic_item = models.ForeignKey(
        GenericItem,
        verbose_name="Código",
        on_delete=models.CASCADE,
        related_name='transports',
        default=None,
        null=True,
        blank=True,
        )
    generic_description = models.ForeignKey(
        GenericDescription,
        verbose_name="Descrição",
        on_delete=models.CASCADE,
        related_name='transports',
        default=None,
        null=True,
        blank=True,
        )
    unit = models.ForeignKey(
        Unit,
        verbose_name='Unidade',
        on_delete=models.CASCADE,
        related_name='transports',
        default=None,
        null=True,
        blank=True,
        )
    input_quantity = models.DecimalField(
        verbose_name="Quantidade",
        max_digits=18,
        decimal_places=5,
        )
    input_group = models.CharField(
        verbose_name="Grupo",
        max_length=2,
        choices=INPUT_GROUP,
        default=None,
        )
    proprietary_item = models.ForeignKey(
        GenericItem,
        verbose_name='Insumo proprietário',
        on_delete=models.CASCADE,
        related_name='proprietaries',
        default=None,
        null=True,
        blank=True,
        )
    source_files = models.ManyToManyField(
        SourceFile,
        verbose_name='Arquivos de origem',
        related_name='transports',
        default=None,
        blank=True,
        )

    class Meta:
        verbose_name="Transporte"
        verbose_name_plural="Transportes"
        constraints = [
            models.UniqueConstraint(
               fields=['composition', 'generic_item', 'input_quantity', 'proprietary_item'],
               name="unique_transport_item"
            )
        ]
    
    def __str__(self):
        return str(self.composition.generic_item.code) + ' - ' + str(self.generic_item) + ' - ' + str(self.generic_description)

# ----------------------------------------------------------------------
# Fila e histórico de processamento
#
# Tabelas novas; as do scraper não mudam. Cada pedido de processamento de
# um arquivo é um IngestionRun: ele nasce "na fila", o worker
# (ingestion.jobs, comando run_worker do app workers) o passa para "em andamento"
# e depois para o resultado. O registro fica como histórico, inclusive
# quando o arquivo é recusado. Cada problema encontrado gera um
# IngestionIssue.
# ----------------------------------------------------------------------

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


# ----------------------------------------------------------------------
# Validação das composições pelo composition-engine (outro repositório)
#
# A estrutura da composição (o analítico) é a mesma em todas as UFs, e a
# mesma Composition é reaproveitada entre meses quando não muda. O custo
# depende dos preços do mês, da UF e do sistema, que estão no sintético
# de composições (SI). Por isso a validação é por composição e por SI, e
# não um campo na Composition. Sem linha aqui, a composição ainda não foi
# validada para aquele mês, UF e sistema. Quem grava é o
# composition-engine, pela API (POST /validacoes-composicoes/, com token).
# ----------------------------------------------------------------------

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
