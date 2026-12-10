"""
Admin das validações e, nas composições do catálogo (por
core.admin_extensions), o filtro "validação" e o histórico por SI.
"""

from django.contrib import admin

from core import admin_extensions
from core.models import Composition
from validations.models import CompositionValidation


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
    fields = ['source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'message', 'engine_version', 'validated_at']
    readonly_fields = fields
    verbose_name_plural = 'Validações pelo composition-engine (por UF e sistema)'

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(CompositionValidation)
class CompositionValidationAdmin(admin.ModelAdmin):
    """Gravadas pelo composition-engine pela API; no admin, só consulta e exclusão."""

    list_display = ['codigo', 'source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'engine_version', 'validated_at']
    list_filter = ['status', 'source_file__data_base', 'source_file__uf', 'source_file__type_system', 'engine_version']
    search_fields = ['composition__generic_item__code', 'message']
    list_select_related = ['composition__generic_item', 'source_file']

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Código', ordering='composition__generic_item__code')
    def codigo(self, obj):
        return obj.composition.generic_item.code if obj.composition.generic_item else '-'


admin_extensions.add_list_filter(Composition, ValidationFilter)
admin_extensions.add_inline(Composition, CompositionValidationInline)
