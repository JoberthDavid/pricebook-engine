"""
Catálogo do SICRO: os arquivos de origem (o que cada relatório recebido
é: metodologia, UF, data-base, sistema e tipo), itens, descrições,
valores, composições e insumos. O arquivo em si (bytes, nome, SHA-256)
fica no core (core.File), apontado por SourceFile.upload.
"""

from decimal import Decimal

from django.db import models
from django.urls import reverse

from sicro.usefuls.choices import *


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
    upload = models.OneToOneField(
        'core.File',
        verbose_name="Arquivo",
        on_delete=models.CASCADE,
        related_name="sicro_source_file",
        null=True,
        blank=True,
        help_text="O arquivo recebido (core). Apagar o arquivo de origem apaga também o arquivo.",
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
    
    # Dados do arquivo recebido (core.File), para as telas e a API.
    @property
    def original_name(self):
        return self.upload.original_name if self.upload else ''

    @property
    def sha256(self):
        return self.upload.sha256 if self.upload else ''

    @property
    def file_format(self):
        return self.upload.file_format if self.upload else ''

    @property
    def uploaded_at(self):
        return self.upload.uploaded_at if self.upload else None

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


class CanteiroContainerType(models.Model):
    """Tipo de contêiner de referência para instalações de canteiro."""

    code = models.CharField(max_length=16, unique=True)
    description = models.CharField(max_length=200)
    length_m = models.DecimalField(max_digits=7, decimal_places=2)
    width_m = models.DecimalField(max_digits=7, decimal_places=2)
    unit_area_m2 = models.DecimalField(max_digits=8, decimal_places=3)
    reference = models.CharField(max_length=160, default="SICRO V06 — Canteiro de obras")

    class Meta:
        db_table = "sicro_canteiro_container_types"
        ordering = ["code"]

    def __str__(self):
        return f"{self.code} — {self.description}"


class CanteiroInstallationReference(models.Model):
    """Finalidade prevista e seu tipo de contêiner por natureza de canteiro."""

    class Nature(models.TextChoices):
        ROAD_MAINTENANCE = "ROAD_MAINTENANCE", "Conservação rodoviária"

    nature = models.CharField(max_length=32, choices=Nature.choices)
    code = models.CharField(max_length=32)
    name = models.CharField(max_length=160)
    container_type = models.ForeignKey(
        CanteiroContainerType,
        on_delete=models.PROTECT,
        related_name="installation_references",
    )
    position = models.PositiveSmallIntegerField(default=0)
    reference = models.CharField(max_length=160, default="SICRO V06 — Canteiro de obras")
    active = models.BooleanField(default=True)

    class Meta:
        db_table = "sicro_canteiro_installations"
        ordering = ["nature", "position", "id"]
        constraints = [
            models.UniqueConstraint(fields=["nature", "code"], name="unique_canteiro_installation_nature_code"),
        ]

    def __str__(self):
        return f"{self.name} — {self.container_type.code}"
