"""
Admin do SourceFile: upload das planilhas, envio de uma data-base inteira
("Enviar data-base") e as ações "Processar data-base" e "Processar arquivo".

Nenhuma delas processa na hora: elas colocam os arquivos na fila do banco
(ingestion.jobs), e o worker (`python manage.py run_worker`) faz o
processamento. O andamento aparece em "Processamentos".

Movido de core/admin.py. O model continua no core, então no admin ele
aparece na mesma seção de antes. O título do site é definido em
core/admin.py.
"""

from django.contrib import admin, messages
from django.db import transaction
from django.db.models import QuerySet
from django.http import HttpRequest
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html
from django.utils.translation import ngettext

from core.models import IngestionRun, SourceFile
from ingestion import jobs, upload
from ingestion.forms import DataBaseUploadForm, SourceFileAdminForm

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
        url = reverse('admin:core_ingestionissue_changelist') + f'?run__id__exact={obj.pk}'
        return format_html('<a href="{}">{} problema(s)</a>', url, total)


class SourceFileAdmin(admin.ModelAdmin):

    form = SourceFileAdminForm
    list_display = [ str, 'original_name', 'file_format', 'uploaded_at', 'status', 'last_ingestion']
    list_filter = ['status', 'file_format', 'type_file', 'uf']
    search_fields = ['original_name', 'sha256']
    readonly_fields = ['original_name', 'sha256', 'file_format', 'uploaded_at']
    inlines = [IngestionRunInline]
    order_by = 'data_base'
    date_hierarchy = 'data_base'
    actions = ['process_data_bases', 'process_file',]
    change_list_template = "admin/core/sourcefile/change_list.html"

    # ------------------------------------------------------------------
    # Enviar data-base: vários arquivos num só request (fase 9b)
    # ------------------------------------------------------------------

    def get_urls(self):
        custom = [
            path(
                "enviar-data-base/",
                self.admin_site.admin_view(self.upload_data_base_view),
                name="core_sourcefile_upload_data_base",
            ),
        ]
        return custom + super().get_urls()

    def upload_data_base_view(self, request: HttpRequest):
        if not self.has_add_permission(request):
            return redirect(reverse("admin:core_sourcefile_changelist"))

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
                return redirect(reverse("admin:core_sourcefile_changelist"))

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Enviar data-base",
            "form": form,
            "plan": plan,
        }
        return TemplateResponse(request, "admin/core/sourcefile/upload_data_base.html", context)

    def save_model(self, request, obj, form, change):
        for name, value in getattr(form, "details", {}).items():
            setattr(obj, name, value)
        super().save_model(request, obj, form, change)

    @admin.display(description='Último processamento')
    def last_ingestion(self, obj: SourceFile):
        run = obj.ingestion_runs.order_by('-pk').first()
        if run is None:
            return '-'
        url = reverse('admin:core_ingestionrun_change', args=[run.pk])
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
