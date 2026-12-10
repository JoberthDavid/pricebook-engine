"""
Admin da validação das composições. Três jeitos de pedir:

- botão "Validar data-base", no topo das listas de arquivos de origem,
  de composições e de pedidos de validação: todas as composições do mês,
  para todas as UFs e sistemas ou para os escolhidos;
- ação "Validar estas composições" na lista de composições: só as
  selecionadas, em cada mês e SI em que aparecem;
- ação "Validar composições (composition-engine)" nos arquivos de origem
  (SI selecionados).

E também:

- Pedidos de validação: a fila, com o andamento, e a ação Cancelar;
- Validações de composições: o resultado por composição e SI;
- nas composições do catálogo: o filtro "validação" e o histórico por SI.
"""

from django.contrib import admin, messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html

from core import admin_extensions
from sicro.models import Composition, SourceFile
from sicro.usefuls.choices import SINTETICO
from validations import jobs, timing
from validations.forms import ValidateDataBaseForm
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


@admin.action(description="Validar estas composições (composition-engine)")
def validate_selected_compositions(modeladmin, request, queryset):
    created, skipped = jobs.enqueue_compositions(queryset)
    if not created and not skipped:
        modeladmin.message_user(
            request,
            "Nenhum pedido criado: não há sintético de composições (SI) nos meses das composições selecionadas.",
            messages.WARNING,
        )
        return
    text = f"{len(created)} pedido(s) de validação na fila, um por mês, UF e sistema."
    if skipped:
        text += f" {skipped} já tinha(m) pedido ativo cobrindo essas composições."
    modeladmin.message_user(request, f"{text} {WORKER_HINT}", messages.INFO)


admin_extensions.add_action(SourceFile, validate_compositions)
admin_extensions.add_action(Composition, validate_selected_compositions)
VALIDATE_DATA_BASE_URL = "admin:validations_validationrequest_validate_data_base"
admin_extensions.add_object_tool(SourceFile, "Validar data-base", VALIDATE_DATA_BASE_URL)
admin_extensions.add_object_tool(Composition, "Validar data-base", VALIDATE_DATA_BASE_URL)


@admin.register(ValidationRequest)
class ValidationRequestAdmin(admin.ModelAdmin):
    list_display = ['source_file', 'status', 'escopo', 'andamento', 'validated', 'divergent', 'failed', 'tolerance', 'entrada', 'inicio', 'fim', 'duracao', 'resultados']
    list_filter = ['status', 'source_file__data_base', 'source_file__uf', 'source_file__type_system']
    search_fields = ['summary']
    list_select_related = ['source_file']
    readonly_fields = [f.name for f in ValidationRequest._meta.fields] + ['andamento', 'inicio', 'fim', 'duracao', 'tempo_medio']
    actions = ['cancel_queued']
    change_list_template = "admin/validations/validationrequest/change_list.html"

    def get_urls(self):
        custom = [
            path(
                "validar-data-base/",
                self.admin_site.admin_view(self.validate_data_base_view),
                name="validations_validationrequest_validate_data_base",
            ),
        ]
        return custom + super().get_urls()

    def validate_data_base_view(self, request):
        form = ValidateDataBaseForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            created, active = jobs.enqueue_data_base(
                data["methodology"], data["data_base"], data["uf"] or None, data["type_system"] or None
            )
            month = f"{data['data_base']:%m/%Y}"
            if not created and not active:
                form.add_error(None, f"Não há sintético de composições (SI) de {month} com esses filtros.")
            else:
                text = f"Data-base {month}: {len(created)} pedido(s) de validação na fila."
                if active:
                    text += f" {active} SI já tinha(m) pedido ativo."
                self.message_user(request, f"{text} {WORKER_HINT}", messages.SUCCESS if created else messages.WARNING)
                return redirect(reverse("admin:validations_validationrequest_changelist"))
        context = {
            **self.admin_site.each_context(request),
            "title": "Validar data-base",
            "opts": self.model._meta,
            "form": form,
        }
        return TemplateResponse(request, "admin/validations/validate_data_base.html", context)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Escopo')
    def escopo(self, obj):
        if not obj.codes:
            return 'todas do mês'
        shown = ", ".join(obj.codes[:3])
        return shown + (f" e mais {len(obj.codes) - 3}" if len(obj.codes) > 3 else "")

    @admin.display(description='Andamento')
    def andamento(self, obj):
        return timing.progress(obj)

    @admin.display(description='Entrada na fila', ordering='queued_at')
    def entrada(self, obj):
        return timing.moment(obj.queued_at)

    @admin.display(description='Início', ordering='started_at')
    def inicio(self, obj):
        return timing.moment(obj.started_at)

    @admin.display(description='Fim', ordering='finished_at')
    def fim(self, obj):
        return timing.moment(obj.finished_at)

    @admin.display(description='Duração')
    def duracao(self, obj):
        return timing.duration(timing.wall_time(obj))

    @admin.display(description='Tempo médio por composição')
    def tempo_medio(self, obj):
        avg = timing.average(obj)
        return f'{timing.number(avg, 2)} s' if avg is not None else '-'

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

    list_display = ['codigo', 'source_file', 'status', 'computed_cost', 'reference_cost', 'difference', 'duration', 'message', 'validated_at']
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
