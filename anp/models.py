"""Produtos, grafias, preços, revisões, publicações (a fila), correspondência com o SICRO e ICMS por UF."""

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone

from structures.choices import UF

MONTH_NAMES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez']

STATE = 'UF'
REGION = 'RG'
SCOPES = [(STATE, 'UF'), (REGION, 'Região')]


def month_label(value) -> str:
    return f'{MONTH_NAMES[value.month - 1]}/{value.year}' if value else '-'


class AsphaltProduct(models.Model):
    name = models.CharField(verbose_name='Nome', max_length=200, unique=True)
    discontinued_after = models.DateField(
        verbose_name='Descontinuado após',
        null=True,
        blank=True,
        help_text='Último mês publicado, quando a ANP deixou de publicar o produto.',
    )
    notes = models.TextField(verbose_name='Observações', blank=True, default='')

    class Meta:
        verbose_name = 'Produto asfáltico'
        verbose_name_plural = 'Produtos asfálticos'
        ordering = ['name']

    def __str__(self):
        return self.name


class AsphaltProductAlias(models.Model):
    """Uma grafia do nome do produto nas planilhas, já normalizada (parsers_anp.reader.normalize_label)."""

    product = models.ForeignKey(AsphaltProduct, verbose_name='Produto', on_delete=models.CASCADE, related_name='aliases')
    normalized_label = models.CharField(
        verbose_name='Grafia normalizada',
        max_length=200,
        unique=True,
        help_text='Maiúsculas, sem acentos e sem pontuação; por exemplo "CIMENTOS ASFALTICOS CAP 50 70".',
    )

    class Meta:
        verbose_name = 'Grafia'
        verbose_name_plural = 'Grafias'
        ordering = ['normalized_label']

    def __str__(self):
        return self.normalized_label


class SicroAsphaltMaterial(models.Model):
    """Material asfáltico do SICRO cujo preço vem da ANP (o SICRO publica esses materiais sem preço)."""

    product = models.ForeignKey(
        AsphaltProduct, verbose_name='Produto ANP', on_delete=models.CASCADE, related_name='sicro_materials'
    )
    sicro_code = models.CharField(verbose_name='Código SICRO', max_length=20, unique=True)
    sicro_description = models.CharField(verbose_name='Descrição SICRO', max_length=255)
    sicro_unit = models.CharField(
        verbose_name='Unidade SICRO',
        max_length=10,
        default='t',
        help_text='O preço da ANP é em R$/kg; para a unidade "t" ele é multiplicado por 1.000.',
    )

    class Meta:
        verbose_name = 'Material SICRO'
        verbose_name_plural = 'Materiais SICRO ↔ produtos ANP'
        ordering = ['sicro_code']

    def __str__(self):
        return f'{self.sicro_code} - {self.sicro_description}'


class PricePublication(models.Model):
    """Uma planilha enviada. Também é o item da fila de processamento (status)."""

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

    upload = models.OneToOneField(
        'core.File',
        verbose_name='Arquivo',
        on_delete=models.CASCADE,
        related_name='anp_publication',
        help_text='O arquivo recebido (core). Apagar a publicação apaga também o arquivo.',
    )
    scope = models.CharField(verbose_name='Abrangência', max_length=2, choices=SCOPES, blank=True, default='')
    status = models.CharField(verbose_name='Situação', max_length=2, choices=STATUSES, default=NA_FILA, db_index=True)
    queued_at = models.DateTimeField(verbose_name='Entrada na fila', default=timezone.now)
    started_at = models.DateTimeField(verbose_name='Início', null=True, blank=True)
    finished_at = models.DateTimeField(verbose_name='Fim', null=True, blank=True)
    first_month = models.DateField(verbose_name='Primeiro mês', null=True, blank=True)
    last_month = models.DateField(verbose_name='Último mês', null=True, blank=True)
    values_count = models.IntegerField(verbose_name='Preços', default=0)
    missing_count = models.IntegerField(verbose_name='Sem preço', default=0)
    new_values = models.IntegerField(verbose_name='Novos', default=0)
    revised_values = models.IntegerField(verbose_name='Revisados', default=0)
    summary = models.TextField(verbose_name='Resumo', blank=True, default='')
    issues = models.JSONField(verbose_name='Problemas', default=list, blank=True)

    class Meta:
        verbose_name = 'Publicação (planilha)'
        verbose_name_plural = 'Publicações (planilhas)'
        ordering = ['-pk']

    def __str__(self):
        return self.original_name

    @property
    def original_name(self):
        return self.upload.original_name

    @property
    def uploaded_at(self):
        return self.upload.uploaded_at


class AsphaltPrice(models.Model):
    product = models.ForeignKey(AsphaltProduct, verbose_name='Produto', on_delete=models.CASCADE, related_name='prices')
    scope = models.CharField(verbose_name='Abrangência', max_length=2, choices=SCOPES)
    locality = models.CharField(
        verbose_name='Local', max_length=2, help_text='Sigla da UF, ou da região: N, NE, CO, SE, S e BR (Brasil).'
    )
    month = models.DateField(verbose_name='Mês')
    price = models.DecimalField(verbose_name='Preço (R$/kg)', max_digits=12, decimal_places=6)
    publication = models.ForeignKey(
        PricePublication,
        verbose_name='Publicação',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='prices',
    )

    class Meta:
        verbose_name = 'Preço'
        verbose_name_plural = 'Preços'
        ordering = ['product', 'scope', 'locality', 'month']
        constraints = [
            models.UniqueConstraint(fields=['product', 'scope', 'locality', 'month'], name='unique_asphalt_price'),
        ]

    def __str__(self):
        return f'{self.product} {self.locality} {month_label(self.month)}: {self.price}'


class AsphaltPriceRevision(models.Model):
    """Um preço já gravado que uma planilha posterior mudou (a ANP reprocessa os dados preliminares)."""

    product = models.ForeignKey(AsphaltProduct, verbose_name='Produto', on_delete=models.CASCADE, related_name='revisions')
    scope = models.CharField(verbose_name='Abrangência', max_length=2, choices=SCOPES)
    locality = models.CharField(verbose_name='Local', max_length=2)
    month = models.DateField(verbose_name='Mês')
    old_price = models.DecimalField(verbose_name='Preço anterior', max_digits=12, decimal_places=6)
    new_price = models.DecimalField(verbose_name='Preço novo', max_digits=12, decimal_places=6)
    publication = models.ForeignKey(
        PricePublication,
        verbose_name='Publicação',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='revisions',
    )
    revised_at = models.DateTimeField(verbose_name='Revisado em', default=timezone.now)

    class Meta:
        verbose_name = 'Revisão de preço'
        verbose_name_plural = 'Revisões de preços'
        ordering = ['-revised_at']

    def __str__(self):
        return f'{self.product} {self.locality} {month_label(self.month)}: {self.old_price} → {self.new_price}'


class IcmsRate(models.Model):
    """Grafo do ICMS dos materiais asfálticos: uma aresta por par de UFs (UC-11).

    Os vértices são as 27 UFs; a aresta origem → destino tem a alíquota (%)
    da operação: interna quando origem = destino (a diagonal), interestadual
    (7% ou 12%) nos demais. O budget-engine usa a aresta da UF da origem do
    material (refinaria ou distribuidora) para a UF da obra e soma o ICMS
    "por dentro". 27 × 27 = 729 linhas, criadas pela migration com a tabela
    de referência; sem alíquota, o cálculo da origem avisa que falta.
    """

    origin_uf = models.CharField(verbose_name='UF de origem', max_length=2, choices=UF)
    destination_uf = models.CharField(verbose_name='UF de destino', max_length=2, choices=UF)
    rate = models.DecimalField(
        verbose_name='Alíquota (%)',
        max_digits=7,
        decimal_places=4,
        null=True,
        blank=True,
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text='Percentual, por exemplo 12 ou 20,5. Vazio: ainda não informada.',
    )
    notes = models.CharField(verbose_name='Fonte / observação', max_length=255, blank=True, default='')
    updated_at = models.DateTimeField(verbose_name='Atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'Alíquota de ICMS (origem → destino)'
        verbose_name_plural = 'Alíquotas de ICMS (grafo origem → destino)'
        ordering = ['origin_uf', 'destination_uf']
        constraints = [
            models.UniqueConstraint(fields=['origin_uf', 'destination_uf'], name='anp_icms_unique_route'),
        ]

    @property
    def internal(self) -> bool:
        return self.origin_uf == self.destination_uf

    def __str__(self):
        return f'{self.origin_uf} → {self.destination_uf}: {self.rate if self.rate is not None else "—"}%'


class AsphaltOrigin(models.Model):
    """Refinaria ou distribuidora de materiais asfálticos (UC-11).

    A UF define o preço da ANP e o ICMS usados no preço posto na obra. Sem
    materiais marcados, a origem fornece todos os materiais SICRO com preço
    da ANP. Os km de cada origem até a obra ficam no orçamento
    (budget-engine), que guarda o id desta tabela.
    """

    REFINARIA = 'refinaria'
    DISTRIBUIDORA = 'distribuidora'
    OUTRA = 'outra'
    KINDS = [(REFINARIA, 'Refinaria'), (DISTRIBUIDORA, 'Distribuidora'), (OUTRA, 'Outra')]

    MANUAL = 'manual'
    SHAPEFILE = 'shapefile'
    SOURCES = [(MANUAL, 'Digitada no admin'), (SHAPEFILE, 'Importada de shapefile')]

    name = models.CharField(verbose_name='Nome', max_length=200)
    kind = models.CharField(verbose_name='Tipo', max_length=20, choices=KINDS, blank=True, default='')
    code = models.CharField(
        verbose_name='Código (sigla)',
        max_length=60,
        blank=True,
        default='',
        help_text='Código da origem no arquivo importado (ex.: REPAR). Identifica a origem nas reimportações.',
    )
    company = models.CharField(verbose_name='Empresa', max_length=200, blank=True, default='')
    municipality = models.CharField(verbose_name='Município', max_length=120)
    uf = models.CharField(verbose_name='UF', max_length=2, choices=UF)
    latitude = models.DecimalField(verbose_name='Latitude', max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(verbose_name='Longitude', max_digits=9, decimal_places=6, null=True, blank=True)
    source = models.CharField(verbose_name='Origem do cadastro', max_length=20, choices=SOURCES, default=MANUAL)
    materials = models.ManyToManyField(
        SicroAsphaltMaterial,
        verbose_name='Materiais SICRO fornecidos',
        blank=True,
        related_name='origins',
        help_text='Nenhum marcado: a origem fornece todos os materiais asfálticos.',
    )
    active = models.BooleanField(verbose_name='Ativa', default=True)
    notes = models.TextField(verbose_name='Observações', blank=True, default='')

    class Meta:
        verbose_name = 'Origem (refinaria ou distribuidora)'
        verbose_name_plural = 'Origens (refinarias e distribuidoras)'
        ordering = ['uf', 'municipality', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['kind', 'code'],
                condition=~models.Q(code=''),
                name='anp_origin_unique_kind_code',
            ),
        ]

    def __str__(self):
        return f'{self.name} - {self.municipality}/{self.uf}'
