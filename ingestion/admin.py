"""
Admin do SourceFile: upload das planilhas, envio de uma data-base inteira
("Enviar data-base") e as ações "Processar data-base" e "Processar arquivo".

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
from django.utils.translation import ngettext

from django.utils.html import format_html

from core.models import IngestionRun, SourceFile
from ingestion import upload
from ingestion.forms import DataBaseUploadForm
from ingestion.tasks import process_data_base, process_file_in_background


class IngestionRunInline(admin.TabularInline):
    """Histórico de processamento do arquivo (somente leitura)."""

    model = IngestionRun
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ['started_at', 'finished_at', 'outcome', 'summary', 'problemas']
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

    list_display = [ str, 'status', 'last_ingestion']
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
                with transaction.atomic():
                    created = upload.create_source_files(plan, uf=data["uf"])
                    methodology, data_base = data["methodology"], data["data_base"].isoformat()
                    transaction.on_commit(lambda: process_data_base.delay(methodology, data_base))
                text = ngettext(
                    "%(count)d arquivo enviado para %(base)s; a data-base está em processamento.",
                    "%(count)d arquivos enviados para %(base)s; a data-base está em processamento.",
                    len(created),
                ) % {"count": len(created), "base": f"{data['methodology']} {data['uf']} {data['data_base']:%m/%Y}"}
                if plan.ignored:
                    text += " Ignorados: " + "; ".join(f"{name} ({reason})" for name, reason in plan.ignored) + "."
                self.message_user(request, text, messages.SUCCESS)
                return redirect(reverse("admin:core_sourcefile_changelist"))

        context = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Enviar data-base",
            "form": form,
            "plan": plan,
        }
        return TemplateResponse(request, "admin/core/sourcefile/upload_data_base.html", context)

    @admin.display(description='Último processamento')
    def last_ingestion(self, obj: SourceFile):
        run = obj.ingestion_runs.order_by('-pk').first()
        if run is None:
            return '-'
        url = reverse('admin:core_ingestionrun_change', args=[run.pk])
        return format_html('<a href="{}">{}: {}</a>', url, run.get_outcome_display(), run.summary[:120])

    def select_object(self, queryset: QuerySet) -> SourceFile:
        return queryset.filter(status=False).first()
            
    def success_message_about_file_processing( self, request: HttpRequest, queryset: QuerySet) -> None:
        self.message_user( 
            request, 
            ngettext(
                "O arquivo selecionado está em processamento.",
                "Apenas um arquivo está em processamento de todos os selecionados.",
                len(queryset),
                ),
                messages.INFO )

    def warning_message_about_file_processing( self, request: HttpRequest, queryset: QuerySet) -> None:
        self.message_user( 
            request, 
            ngettext(
                "O arquivo selecionado não foi processado.",
                "Os arquivos selecionados não foram processados.", 
                len(queryset),
                ),
                messages.WARNING )

    @admin.action(description='Processar arquivo')
    def process_file(self, request: HttpRequest, queryset: QuerySet) -> None:
        selected_object = self.select_object(queryset)

        if selected_object is None:
            self.message_user(
                request,
                "Nenhum arquivo pendente foi encontrado para processamento.",
                messages.WARNING,
            )
            return

        try:
            process_file_in_background.delay(selected_object.id)

            self.success_message_about_file_processing(
                request,
                queryset,
            )

        except Exception as error:
            self.message_user(
                request,
                f"Erro ao enviar o arquivo para processamento: {error}",
                messages.ERROR,
            )

    @admin.action(description='Processar data-base (sintéticos antes do analítico)')
    def process_data_bases(self, request: HttpRequest, queryset: QuerySet) -> None:
        """
        Para cada data-base (metodologia e data) dos arquivos selecionados,
        enfileira o processamento de todos os arquivos pendentes dela, na
        ordem de ingestion.ordering.
        """
        data_bases = sorted(set(queryset.values_list('methodology', 'data_base')))
        if not data_bases:
            self.message_user(request, "Nenhum arquivo selecionado.", messages.WARNING)
            return
        try:
            for methodology, data_base in data_bases:
                process_data_base.delay(methodology, data_base.isoformat())
        except Exception as error:
            self.message_user(
                request,
                f"Erro ao enviar a data-base para processamento: {error}",
                messages.ERROR,
            )
            return
        names = ", ".join(f"{methodology} {data_base:%m/%Y}" for methodology, data_base in data_bases)
        self.message_user(
            request,
            ngettext(
                "Data-base em processamento: %(names)s.",
                "Data-bases em processamento: %(names)s.",
                len(data_bases),
            ) % {"names": names},
            messages.INFO,
        )


admin.site.register(SourceFile, SourceFileAdmin)
