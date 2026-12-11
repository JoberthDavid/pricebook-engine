"""
Admin do SourceFile: as ações "Processar data-base" e "Processar arquivo".
O envio dos relatórios é feito em Arquivos › "Enviar arquivos" (core.uploads;
o SICRO se registra em ingestion.sources).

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
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.http import HttpRequest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join
from django.utils.translation import ngettext

from core import admin_extensions
from sicro.models import Composition, GenericItem, MonetaryValue, SourceFile
from ingestion import jobs, quantities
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

    list_display = [ str, 'original_name', 'file_format', 'uploaded_at', 'status', 'last_ingestion']
    list_filter = ['status', 'upload__file_format', 'type_file', 'uf']
    search_fields = ['upload__original_name', 'upload__sha256']
    list_select_related = ['upload']
    readonly_fields = ['original_name', 'sha256', 'file_format', 'uploaded_at']
    inlines = [IngestionRunInline]
    order_by = 'data_base'
    date_hierarchy = 'data_base'
    actions = ['process_data_bases', 'process_file', 'retry_missing_quantities']
    change_list_template = "admin/sicro/sourcefile/change_list.html"

    def has_add_permission(self, request):
        """O envio é feito em Arquivos › "Enviar arquivos" (core)."""
        return False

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

    @admin.action(description='Recalcular composições ignoradas por quantidade em branco (custo total ÷ custo unitário)')
    def retry_missing_quantities(self, request: HttpRequest, queryset: QuerySet) -> None:
        """
        Analítico em PDF: põe na fila de novo, com a quantidade em branco
        (fora equipamentos) calculada pelo custo da linha. Ver ingestion.quantities.
        """
        for source_file in queryset:
            problem = quantities.eligible(source_file)
            if problem:
                self.message_user(request, f"{source_file}: {problem}.", messages.WARNING)
                continue
            found = quantities.candidates(source_file)
            if not found.compositions:
                extra = ""
                if found.equipment_only:
                    extra = (
                        f" ({len(found.equipment_only)} composição(ões) ignorada(s) por quantidade em branco "
                        "de equipamento, que não é recalculada)"
                    )
                self.message_user(
                    request,
                    f"{source_file}: nenhuma composição ignorada por quantidade em branco fora de equipamentos "
                    f"no último processamento{extra}.",
                    messages.INFO,
                )
                continue
            run = quantities.retry(source_file)
            if run is None:
                self.message_user(request, f"{source_file}: já está na fila ou em andamento.", messages.WARNING)
                continue
            codes = ", ".join(sorted(found.compositions)[:15])
            more = "…" if len(found.compositions) > 15 else ""
            self.message_user(
                request,
                (
                    f"{source_file}: {len(found.compositions)} composição(ões) ({found.lines} linha(s)) com quantidade "
                    f"em branco: {codes}{more}. Arquivo na fila para recalcular pelo custo da linha; o resultado "
                    f"(gravadas ou ainda ignoradas, com o motivo) fica em Processamentos. {WORKER_HINT}"
                ),
                messages.INFO,
            )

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
    list_filter = ['outcome', 'derive_missing_quantity', 'source_file__data_base', 'source_file__uf', 'source_file__type_file']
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
