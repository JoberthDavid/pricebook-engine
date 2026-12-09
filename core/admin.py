from typing import Any
from django.contrib import admin
from django.db.models import Exists, OuterRef, Q
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from core.models import Unit, Composition, EquipmentItem, WorkmanItem, MaterialItem, AuxiliaryActivityItem, TransportItem, GenericItem, GenericDescription, MonetaryValue, IngestionRun, IngestionIssue, CompositionValidation


from core.usefuls.choices import *


admin.site.site_header = "SICRO"
admin.site.index_title = "API custos"
admin.site.site_title = "Administração"


# ----------------------------------------------------------------------
# Problemas de processamento: filtro "com problema" calculado a partir do
# histórico (IngestionIssue), sem coluna nova nas tabelas do scraper.
# ----------------------------------------------------------------------

class IssuesFilter(admin.SimpleListFilter):
    """Itens citados por algum problema no último processamento de cada arquivo."""

    title = 'problemas no último processamento'
    parameter_name = 'problemas'
    code_path = 'code'

    def lookups(self, request, model_admin):
        return [('sim', 'Com problema'), ('nao', 'Sem problema')]

    def issues(self):
        code = OuterRef(self.code_path)
        return IngestionIssue.current().filter(Q(code=code) | Q(related_code=code))

    def queryset(self, request, queryset):
        if self.value() not in ('sim', 'nao'):
            return queryset
        exists = Exists(self.issues())
        return queryset.filter(exists if self.value() == 'sim' else ~exists)


class CompositionIssuesFilter(IssuesFilter):
    code_path = 'generic_item__code'


class MonetaryValueIssuesFilter(IssuesFilter):
    """Só os problemas da mesma data-base do valor."""

    code_path = 'generic_item__code'

    def issues(self):
        return super().issues().filter(run__source_file__data_base=OuterRef('source_file__data_base'))


def issues_link(code: str):
    url = reverse('admin:core_ingestionissue_changelist') + f'?q={code}'
    return format_html('<a href="{}">ver todos os problemas com {}</a>', url, code)


def current_issues_list(code: str):
    issues = (
        IngestionIssue.current()
        .filter(Q(code=code) | Q(related_code=code))
        .select_related('run__source_file')[:20]
    )
    if not issues:
        return 'nenhum no último processamento dos arquivos'
    rows = format_html_join(
        '', '<li>{} ({}): {}</li>', ((i.run.source_file, i.get_action_display(), i.message) for i in issues)
    )
    return format_html('<ul>{}</ul>{}', rows, issues_link(code))


class UnitAdmin(admin.ModelAdmin):

    order_by = ['unit',]
    list_filter = ['dimensional',]

class ValidationFilter(admin.SimpleListFilter):
    """Situação da validação pelo composition-engine, em qualquer analítico da composição."""

    title = 'validação (composition-engine)'
    parameter_name = 'validacao'

    def lookups(self, request, model_admin):
        return [*CompositionValidation.STATUSES, ('nenhuma', 'Não validada')]

    def queryset(self, request, queryset):
        value = self.value()
        if value == 'nenhuma':
            return queryset.filter(validations__isnull=True)
        if value in dict(CompositionValidation.STATUSES):
            return queryset.filter(validations__status=value).distinct()
        return queryset


class CompositionValidationInline(admin.TabularInline):
    model = CompositionValidation
    extra = 0
    can_delete = False
    fields = ['source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'message', 'engine_version', 'validated_at']
    readonly_fields = fields
    verbose_name_plural = 'Validações pelo composition-engine (por analítico)'

    def has_add_permission(self, request, obj=None):
        return False


class CompositionAdmin(admin.ModelAdmin):

    order_by = ['composition_group','source_files',]
    list_filter = ['composition_group', ValidationFilter, CompositionIssuesFilter]
    inlines = [CompositionValidationInline]
    search_fields = ['generic_item__code', 'generic_description__description']
    readonly_fields = ['problemas']

    @admin.display(description='Problemas de processamento')
    def problemas(self, obj):
        return current_issues_list(obj.generic_item.code) if obj.generic_item else '-'


class EquipmentItemAdmin(admin.ModelAdmin):
    
    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]
    

class WorkmanItemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class MaterialItemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class AuxiliaryActivitytemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class TransportItemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description', 'input_group']
    list_filter = [ 'source_files', 'input_group']


class GenericItemAdmin(admin.ModelAdmin):

    order_by = 'code'
    list_display = [ 'code',]
    search_fields = ['code',]
    list_filter = [ IssuesFilter, 'source_files', ]
    readonly_fields = ['problemas']

    @admin.display(description='Problemas de processamento')
    def problemas(self, obj):
        return current_issues_list(obj.code)


class GenericDescriptionAdmin(admin.ModelAdmin):

    order_by = 'generic_items'
    list_display = [ 'description' ]
    search_fields = [ 'generic_items__code', 'description',]
    list_filter = [ 'source_files',]


class MonetaryValueAdmin(admin.ModelAdmin):

    order_by = 'generic_item'
    list_display = [ 'generic_item', 'monetary_value', 'unit','type_system']
    search_fields = [ 'generic_item__code',]
    list_filter = [ MonetaryValueIssuesFilter, 'type_system', 'classification', 'source_file', 'unit__dimensional']


class LatestRunFilter(admin.SimpleListFilter):
    title = 'processamento'
    parameter_name = 'processamento'

    def lookups(self, request, model_admin):
        return [('ultimo', 'Só o último de cada arquivo')]

    def queryset(self, request, queryset):
        if self.value() == 'ultimo':
            return queryset.filter(pk__in=IngestionIssue.current().values('pk'))
        return queryset


class ReadOnlyAdmin(admin.ModelAdmin):
    """O histórico é escrito só pelo processamento; no admin, só consulta e exclusão."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class IngestionIssueAdmin(ReadOnlyAdmin):

    list_display = ['code', 'related_code', 'item_kind', 'action', 'arquivo', 'location', 'message']
    list_filter = [
        LatestRunFilter, 'action', 'item_kind', 'run__outcome',
        'run__source_file__data_base', 'run__source_file__uf', 'run__source_file__type_file',
    ]
    search_fields = ['code', 'related_code', 'message']
    list_select_related = ['run__source_file']
    list_per_page = 200

    @admin.display(description='Arquivo', ordering='run__source_file')
    def arquivo(self, obj):
        return obj.run.source_file


class IngestionRunAdmin(ReadOnlyAdmin):
    """Fila e histórico: um registro por pedido de processamento de um arquivo."""

    list_display = ['source_file', 'queued_at', 'started_at', 'finished_at', 'outcome', 'compositions', 'skipped_compositions', 'errors', 'warnings', 'problemas']
    list_filter = ['outcome', 'source_file__data_base', 'source_file__uf', 'source_file__type_file']
    actions = ['cancel_queued']

    @admin.action(description='Cancelar (só os que ainda estão na fila)')
    def cancel_queued(self, request, queryset):
        cancelled = queryset.filter(outcome=IngestionRun.NA_FILA).update(
            outcome=IngestionRun.CANCELADO, finished_at=timezone.now(), summary='cancelado antes de começar'
        )
        self.message_user(request, f'{cancelled} processamento(s) cancelado(s).')
    search_fields = ['summary']
    list_select_related = ['source_file']

    @admin.display(description='Problemas')
    def problemas(self, obj):
        total = obj.errors + obj.warnings
        if not total:
            return '-'
        url = reverse('admin:core_ingestionissue_changelist') + f'?run__id__exact={obj.pk}'
        return format_html('<a href="{}">{} problema(s)</a>', url, total)


class CompositionValidationAdmin(ReadOnlyAdmin):
    """Gravadas pelo composition-engine pela API; no admin, só consulta e exclusão."""

    list_display = ['codigo', 'source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'engine_version', 'validated_at']
    list_filter = ['status', 'source_file__data_base', 'source_file__uf', 'engine_version']
    search_fields = ['composition__generic_item__code', 'message']
    list_select_related = ['composition__generic_item', 'source_file']

    @admin.display(description='Código', ordering='composition__generic_item__code')
    def codigo(self, obj):
        return obj.composition.generic_item.code if obj.composition.generic_item else '-'


admin.site.register(CompositionValidation, CompositionValidationAdmin)
admin.site.register(IngestionRun, IngestionRunAdmin)
admin.site.register(IngestionIssue, IngestionIssueAdmin)
admin.site.register(MonetaryValue, MonetaryValueAdmin)
admin.site.register(GenericDescription, GenericDescriptionAdmin)
admin.site.register(GenericItem, GenericItemAdmin)
admin.site.register(Unit, UnitAdmin)
admin.site.register(Composition, CompositionAdmin)
admin.site.register(EquipmentItem, EquipmentItemAdmin)
admin.site.register(WorkmanItem, WorkmanItemAdmin)
admin.site.register(MaterialItem, MaterialItemAdmin)
admin.site.register(AuxiliaryActivityItem, AuxiliaryActivitytemAdmin)
admin.site.register(TransportItem, TransportItemAdmin)