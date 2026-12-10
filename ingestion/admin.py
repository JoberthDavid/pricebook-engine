"""
Admin do SourceFile: upload das planilhas, envio de uma data-base inteira
("Enviar data-base") e as ações "Processar data-base" e "Processar arquivo".

Nenhuma delas processa na hora: elas colocam os arquivos na fila do banco
(ingestion.jobs), e o worker (`python manage.py run_worker`) faz o
processamento. O andamento aparece em "Processamentos".

Também: o admin da fila e do histórico (Processamentos e Problemas de
processamento) e o filtro "problemas no último processamento" nas telas
do catálogo (itens, composições e valores), acrescentado por
core.admin_extensions.

O SourceFile é do app sicro, então no admin ele aparece na seção SICRO.
O arquivo em si fica no core (Arquivos). O título do site é definido em
core/admin.py.
"""

from django.contrib import admin, messages
from django.db import transaction
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.http import HttpRequest
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.translation import ngettext

from core import admin_extensions, files
from core.models import SICRO as SICRO_FILES
from sicro.models import Composition, GenericItem, MonetaryValue, SourceFile
from ingestion import jobs, upload
from ingestion.forms import DataBaseUploadForm, SourceFileAdminForm
from ingestion.models import IngestionIssue, IngestionRun

WORKER_HINT = "O processamento é feito pelo worker (python manage.py run_worker); acompanhe em Processamentos."


class IngestionRunInline(admin.TabularInline):
    """Histórico de processamento do arquivo (somente leitura)."""

    model = IngestionRun
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ['queued_at', 'started_at', 'finished_at', 'outcome', 'summary', 'problemas']
    readonly_fields = fields
    verbose_name_plural = 'Histórico de processamento'

    def has_add_permission(self, request, obj=None):
        return False

    @admin.display(description='Problemas')
    def problemas(self, obj):
        total = obj.errors + obj.warnings
        if not total:
            return '-'
        url = reverse('admin:ingestion_ingestionissue_changelist') + f'?run__id__exact={obj.pk}'
        return format_html('<a href="{}">{} problema(s)</a>', url, total)


class SourceFileAdmin(admin_extensions.ExtensibleAdmin):

    form = SourceFileAdminForm
    list_display = [ str, 'original_name', 'file_format', 'uploaded_at', 'status', 'last_ingestion']
    list_filter = ['status', 'upload__file_format', 'type_file', 'uf']
    search_fields = ['upload__original_name', 'upload__sha256']
    list_select_related = ['upload']
    readonly_fields = ['original_name', 'sha256', 'file_format', 'uploaded_at']
    inlines = [IngestionRunInline]
    order_by = 'data_base'
    date_hierarchy = 'data_base'
    actions = ['process_data_bases', 'process_file',]
    change_list_template = "admin/sicro/sourcefile/change_list.html"

    # ------------------------------------------------------------------
    # Enviar data-base: vários arquivos num só request (fase 9b)
    # ------------------------------------------------------------------

    def get_urls(self):
        custom = [
            path(
                "enviar-data-base/",
                self.admin_site.admin_view(self.upload_data_base_view),
                name="sicro_sourcefile_upload_data_base",
            ),
        ]
        return custom + super().get_urls()

    def upload_data_base_view(self, request: HttpRequest):
        if not self.has_add_permission(request):
            return redirect(reverse("admin:sicro_sourcefile_changelist"))

        plan = None
        form = DataBaseUploadForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            data = form.cleaned_data
            plan = upload.plan_upload(
                data["files"],
                methodology=data["methodology"],
                uf=data["uf"],
                data_base=data["data_base"],
            )
            if plan.ok:
                # Arquivos e pedidos de processamento na mesma transação:
                # ou tudo é gravado, ou nada.
                with transaction.atomic():
                    created = upload.create_source_files(plan, uf=data["uf"])
                    jobs.enqueue_data_base(data["methodology"], data["data_base"])
                text = ngettext(
                    "%(count)d arquivo enviado para %(base)s e colocado na fila de processamento.",
                    "%(count)d arquivos enviados para %(base)s e colocados na fila de processamento.",
                    len(created),
                ) % {"count": len(created), "base": f"{data['methodology']} {data['uf']} {data['data_base']:%m/%Y}"}
                if plan.ignored:
                    text += " Ignorados: " + "; ".join(f"{name} ({reason})" for name, reason in plan.ignored) + "."
                self.message_user(request, f"{text} {WORKER_HINT}", messages.SUCCESS)
                return redirect(reverse("admin:sicro_sourcefile_changelist"))

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Enviar data-base",
            "form": form,
            "plan": plan,
        }
        return TemplateResponse(request, "admin/sicro/sourcefile/upload_data_base.html", context)

    def save_model(self, request, obj, form, change):
        """O arquivo novo vai para o core; o anterior, se havia, é apagado."""
        content = getattr(form, "content", None)
        previous = obj.upload if change else None
        if content is not None:
            stored = files.store(SICRO_FILES, form.cleaned_data["arquivo"].name, content)
            if not stored.ok:
                raise ValueError(stored.message)
            obj.upload = stored.file
        super().save_model(request, obj, form, change)
        if previous is not None and previous.pk != obj.upload_id:
            previous.delete()

    @admin.display(description='Último processamento')
    def last_ingestion(self, obj: SourceFile):
        run = obj.ingestion_runs.order_by('-pk').first()
        if run is None:
            return '-'
        url = reverse('admin:ingestion_ingestionrun_change', args=[run.pk])
        return format_html('<a href="{}">{}: {}</a>', url, run.get_outcome_display(), run.summary[:120])

    @admin.action(description='Processar arquivo (colocar na fila)')
    def process_file(self, request: HttpRequest, queryset: QuerySet) -> None:
        pending = list(queryset.filter(status=False))
        if not pending:
            self.message_user(request, "Nenhum arquivo pendente entre os selecionados.", messages.WARNING)
            return
        queued = [source_file for source_file in pending if jobs.enqueue_file(source_file) is not None]
        already = len(pending) - len(queued)
        text = ngettext(
            "%(count)d arquivo colocado na fila.", "%(count)d arquivos colocados na fila.", len(queued)
        ) % {"count": len(queued)}
        if already:
            text += f" {already} já estava(m) na fila ou em andamento."
        self.message_user(request, f"{text} {WORKER_HINT}", messages.INFO)

    @admin.action(description='Processar data-base (sintéticos antes do analítico)')
    def process_data_bases(self, request: HttpRequest, queryset: QuerySet) -> None:
        """
        Para cada data-base (metodologia e data) dos arquivos selecionados,
        coloca na fila todos os arquivos pendentes dela. O worker respeita
        a ordem de ingestion.ordering.
        """
        data_bases = sorted(set(queryset.values_list('methodology', 'data_base')))
        if not data_bases:
            self.message_user(request, "Nenhum arquivo selecionado.", messages.WARNING)
            return
        queued = sum(len(jobs.enqueue_data_base(methodology, data_base)) for methodology, data_base in data_bases)
        names = ", ".join(f"{methodology} {data_base:%m/%Y}" for methodology, data_base in data_bases)
        self.message_user(
            request,
            ngettext(
                "Data-base %(names)s: %(count)d arquivo(s) colocado(s) na fila.",
                "Data-bases %(names)s: %(count)d arquivo(s) colocado(s) na fila.",
                len(data_bases),
            ) % {"names": names, "count": queued} + f" {WORKER_HINT}",
            messages.INFO,
        )


admin.site.register(SourceFile, SourceFileAdmin)


# ----------------------------------------------------------------------
# Fila e histórico
# ----------------------------------------------------------------------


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


@admin.register(IngestionIssue)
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


@admin.register(IngestionRun)
class IngestionRunAdmin(ReadOnlyAdmin):
    """Fila e histórico: um registro por pedido de processamento de um arquivo."""

    list_display = ['source_file', 'queued_at', 'started_at', 'finished_at', 'outcome', 'compositions', 'skipped_compositions', 'errors', 'warnings', 'problemas']
    list_filter = ['outcome', 'source_file__data_base', 'source_file__uf', 'source_file__type_file']
    search_fields = ['summary']
    list_select_related = ['source_file']
    actions = ['cancel_queued']

    @admin.action(description='Cancelar (só os que ainda estão na fila)')
    def cancel_queued(self, request, queryset):
        cancelled = queryset.filter(outcome=IngestionRun.NA_FILA).update(
            outcome=IngestionRun.CANCELADO, finished_at=timezone.now(), summary='cancelado antes de começar'
        )
        self.message_user(request, f'{cancelled} processamento(s) cancelado(s).')

    @admin.display(description='Problemas')
    def problemas(self, obj):
        total = obj.errors + obj.warnings
        if not total:
            return '-'
        url = reverse('admin:ingestion_ingestionissue_changelist') + f'?run__id__exact={obj.pk}'
        return format_html('<a href="{}">{} problema(s)</a>', url, total)


# ----------------------------------------------------------------------
# Problemas de processamento nas telas do catálogo (core.admin_extensions):
# filtro "com problema" calculado a partir do histórico, sem coluna nova
# nas tabelas do scraper.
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
    url = reverse('admin:ingestion_ingestionissue_changelist') + f'?q={code}'
    return format_html('<ul>{}</ul><a href="{}">ver todos os problemas com {}</a>', rows, url, code)


@admin.display(description='Problemas de processamento')
def item_issues(obj):
    return current_issues_list(obj.code)


@admin.display(description='Problemas de processamento')
def composition_issues(obj):
    return current_issues_list(obj.generic_item.code) if obj.generic_item else '-'


admin_extensions.add_list_filter(GenericItem, IssuesFilter)
admin_extensions.add_list_filter(Composition, CompositionIssuesFilter)
admin_extensions.add_list_filter(MonetaryValue, MonetaryValueIssuesFilter)
admin_extensions.add_readonly_field(GenericItem, item_issues)
admin_extensions.add_readonly_field(Composition, composition_issues)
