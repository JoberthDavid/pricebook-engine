"""
Admin da validação das composições:

- ação "Validar composições (composition-engine)" nos arquivos de origem
  (SI), por core.admin_extensions;
- Pedidos de validação: a fila, com o andamento, e a ação Cancelar;
- Validações de composições: o resultado por composição e SI;
- nas composições do catálogo: o filtro "validação" e o histórico por SI.
"""

from django.contrib import admin, messages
from django.utils import timezone
from django.utils.html import format_html
from django.urls import reverse

from core import admin_extensions
from core.models import Composition, SourceFile
from core.usefuls.choices import SINTETICO
from validations import jobs
from validations.models import CompositionValidation, ValidationRequest

WORKER_HINT = "O worker (python manage.py run_worker) chama o composition-engine pelo manifold-api; acompanhe em Pedidos de validação."


@admin.action(description="Validar composições (composition-engine)")
def validate_compositions(modeladmin, request, queryset):
    synthetics = list(queryset.filter(type_file=SINTETICO))
    skipped = queryset.count() - len(synthetics)
    queued = [sf for sf in synthetics if jobs.enqueue(sf) is not None]
    text = f"{len(queued)} pedido(s) de validação na fila."
    if len(synthetics) > len(queued):
        text += f" {len(synthetics) - len(queued)} SI já tinha(m) pedido na fila ou em andamento."
    if skipped:
        text += f" {skipped} arquivo(s) ignorado(s): a validação é feita sobre o sintético de composições (SI)."
    level = messages.INFO if queued else messages.WARNING
    modeladmin.message_user(request, f"{text} {WORKER_HINT}" if queued else text, level)


admin_extensions.add_action(SourceFile, validate_compositions)


@admin.register(ValidationRequest)
class ValidationRequestAdmin(admin.ModelAdmin):
    list_display = ['source_file', 'status', 'andamento', 'validated', 'divergent', 'failed', 'tolerance', 'queued_at', 'finished_at', 'resultados']
    list_filter = ['status', 'source_file__data_base', 'source_file__uf', 'source_file__type_system']
    search_fields = ['summary']
    list_select_related = ['source_file']
    readonly_fields = [f.name for f in ValidationRequest._meta.fields]
    actions = ['cancel_queued']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Andamento')
    def andamento(self, obj):
        if not obj.total:
            return '-'
        return f'{obj.processed}/{obj.total} ({100 * obj.processed // obj.total}%)'

    @admin.display(description='Resultados')
    def resultados(self, obj):
        if not obj.processed:
            return '-'
        url = reverse('admin:validations_compositionvalidation_changelist') + f'?request__id__exact={obj.pk}'
        return format_html('<a href="{}">ver</a>', url)

    @admin.action(description='Cancelar (só os que ainda estão na fila)')
    def cancel_queued(self, request, queryset):
        cancelled = queryset.filter(status=ValidationRequest.NA_FILA).update(
            status=ValidationRequest.CANCELADO, finished_at=timezone.now(), summary='cancelado antes de terminar'
        )
        self.message_user(request, f'{cancelled} pedido(s) cancelado(s).')


class ValidationFilter(admin.SimpleListFilter):
    """Situação da validação pelo composition-engine, em qualquer UF e sistema."""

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
    fields = ['source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'message', 'validated_at']
    readonly_fields = fields
    verbose_name_plural = 'Validações pelo composition-engine (por UF e sistema)'

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(CompositionValidation)
class CompositionValidationAdmin(admin.ModelAdmin):
    """Gravadas pelos pedidos de validação; no admin, só consulta e exclusão."""

    list_display = ['codigo', 'source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'message', 'validated_at']
    list_filter = ['status', 'source_file__data_base', 'source_file__uf', 'source_file__type_system']
    search_fields = ['composition__generic_item__code', 'message']
    list_select_related = ['composition__generic_item', 'source_file']
    list_per_page = 200

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Código', ordering='composition__generic_item__code')
    def codigo(self, obj):
        return obj.composition.generic_item.code if obj.composition.generic_item else '-'


admin_extensions.add_list_filter(Composition, ValidationFilter)
admin_extensions.add_inline(Composition, CompositionValidationInline)
