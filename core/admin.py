"""
Admin dos arquivos recebidos, de todas as fontes, e o título do site.

Arquivos › "Enviar arquivos" é a tela única de envio: escolhe-se a fonte
(SICRO, índices DNIT, preços ANP) e os arquivos vão para o app dela
(core.uploads), que grava e põe na fila. A lista mostra a situação do
processamento de cada arquivo, com link para o detalhe, e tem a ação
Reprocessar.
"""

from django.contrib import admin, messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from core import uploads
from core.forms import UploadForm
from core.models import File

admin.site.site_header = "CATÁLOGO DE PREÇOS"
admin.site.index_title = "API custos"
admin.site.site_title = "Administração"

WORKER_HINT = "O processamento é feito pelo worker (python manage.py run_worker); acompanhe a situação nesta lista."


@admin.register(File)
class FileAdmin(admin.ModelAdmin):

    list_display = ['original_name', 'kind', 'situacao', 'file_format', 'tamanho', 'uploaded_at', 'baixar']
    list_filter = ['kind', 'file_format']
    search_fields = ['original_name', 'sha256']
    date_hierarchy = 'uploaded_at'
    actions = ['reprocess']
    change_list_template = "admin/core/file/change_list.html"

    def get_urls(self):
        custom = [path("enviar/", self.admin_site.admin_view(self.upload_view), name="core_file_upload")]
        return custom + super().get_urls()

    def upload_view(self, request):
        form = UploadForm(request.POST or None, request.FILES or None)
        outcome = None
        if request.method == "POST" and form.is_valid():
            received = [(f.name, f.read()) for f in form.cleaned_data["files"]]
            outcome = uploads.receive(form.cleaned_data["kind"], received)
            if outcome.queued:
                self.message_user(
                    request, f"{len(outcome.queued)} arquivo(s) gravado(s) e na fila. {WORKER_HINT}", messages.SUCCESS
                )
            if outcome.queued and not outcome.refused:
                for name, reason in outcome.ignored:
                    self.message_user(request, f"Ignorado: {name} ({reason})", messages.INFO)
                return redirect(reverse("admin:core_file_changelist"))
            form = UploadForm(initial={"kind": form.cleaned_data["kind"]})
        context = {
            **self.admin_site.each_context(request),
            "title": "Enviar arquivos",
            "opts": self.model._meta,
            "form": form,
            "outcome": outcome,
            "sources": uploads.sources().values(),
        }
        return TemplateResponse(request, "admin/core/file/upload.html", context)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Processamento')
    def situacao(self, obj):
        status = uploads.status(obj)
        if status is None:
            return '-'
        text = f'{status.state}: {status.detail[:120]}' if status.detail else status.state
        return format_html('<a href="{}">{}</a>', status.url, text) if status.url else text

    @admin.display(description='Tamanho', ordering='size')
    def tamanho(self, obj):
        return f'{obj.size / 1024:,.0f} KB'.replace(',', '.')

    @admin.display(description='Arquivo')
    def baixar(self, obj):
        return format_html('<a href="{}">baixar</a>', obj.file.url) if obj.file else '-'

    @admin.action(description='Reprocessar (colocar na fila de novo)')
    def reprocess(self, request, queryset):
        queued = sum(1 for record in queryset if uploads.reprocess(record))
        skipped = queryset.count() - queued
        text = f'{queued} arquivo(s) na fila.'
        if skipped:
            text += f' {skipped} já estava(m) na fila ou não pode(m) ser reprocessado(s).'
        self.message_user(request, f'{text} {WORKER_HINT}' if queued else text)

