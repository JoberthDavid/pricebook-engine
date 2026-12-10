"""
Admin dos índices de reajustamento:

- Publicações (PDFs): botão "Enviar índices" (PDFs ou um zip), a fila
  com a situação de cada PDF, os problemas encontrados e a ação
  Reprocessar (depois de cadastrar uma grafia nova, por exemplo);
- Séries: nome, base, último mês publicado, e as grafias (editáveis);
- Valores e Revisões: só consulta.
"""

from django.contrib import admin, messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from indices import jobs
from indices.forms import UploadIndicesForm
from indices.models import (
    AdjustmentIndex,
    AdjustmentIndexAlias,
    AdjustmentIndexRevision,
    AdjustmentIndexValue,
    IndexPublication,
    month_label,
)

WORKER_HINT = "O worker (python manage.py run_worker) lê e grava os índices; acompanhe a situação nesta lista."


class AliasInline(admin.TabularInline):
    model = AdjustmentIndexAlias
    extra = 1


@admin.register(AdjustmentIndex)
class AdjustmentIndexAdmin(admin.ModelAdmin):
    list_display = ['name', 'base', 'primeiro', 'ultimo', 'descontinuada', 'valores']
    list_filter = ['base_date']
    search_fields = ['name', 'aliases__normalized_label']
    inlines = [AliasInline]

    @admin.display(description='Base', ordering='base_date')
    def base(self, obj):
        return f'{month_label(obj.base_date)} = 100'

    @admin.display(description='Primeiro mês')
    def primeiro(self, obj):
        first = obj.values.order_by('month').values_list('month', flat=True).first()
        return month_label(first)

    @admin.display(description='Último mês')
    def ultimo(self, obj):
        last = obj.values.order_by('-month').values_list('month', flat=True).first()
        return month_label(last)

    @admin.display(description='Descontinuada após', ordering='discontinued_after')
    def descontinuada(self, obj):
        return month_label(obj.discontinued_after) if obj.discontinued_after else ''

    @admin.display(description='Valores')
    def valores(self, obj):
        url = reverse('admin:indices_adjustmentindexvalue_changelist') + f'?index__id__exact={obj.pk}'
        return format_html('<a href="{}">{}</a>', url, obj.values.count())


@admin.register(IndexPublication)
class IndexPublicationAdmin(admin.ModelAdmin):
    list_display = ['original_name', 'status', 'meses', 'values_count', 'new_values', 'revised_values', 'avisos', 'uploaded_at', 'finished_at']
    list_filter = ['status']
    search_fields = ['upload__original_name', 'summary']
    list_select_related = ['upload']
    readonly_fields = ['original_name', 'uploaded_at'] + [f.name for f in IndexPublication._meta.fields if f.name != 'issues'] + ['problemas']
    exclude = ['issues']
    actions = ['reprocess']
    change_list_template = "admin/indices/indexpublication/change_list.html"

    def get_urls(self):
        custom = [
            path("enviar/", self.admin_site.admin_view(self.upload_view), name="indices_indexpublication_upload"),
        ]
        return custom + super().get_urls()

    def upload_view(self, request):
        form = UploadIndicesForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            uploads = []
            for uploaded in form.cleaned_data["files"]:
                uploads += jobs.store_many(uploaded.name, uploaded.read())
            queued = [u for u in uploads if u.publication]
            refused = [u for u in uploads if not u.publication]
            if queued:
                self.message_user(request, f"{len(queued)} PDF(s) na fila. {WORKER_HINT}", messages.SUCCESS)
            for upload in refused:
                self.message_user(request, f"{upload.name}: {upload.message}", messages.WARNING)
            if not uploads:
                self.message_user(request, "Nenhum PDF encontrado nos arquivos enviados.", messages.WARNING)
            return redirect(reverse("admin:indices_indexpublication_changelist"))
        context = {
            **self.admin_site.each_context(request),
            "title": "Enviar índices",
            "opts": self.model._meta,
            "form": form,
        }
        return TemplateResponse(request, "admin/indices/upload.html", context)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Meses')
    def meses(self, obj):
        if not obj.first_month:
            return '-'
        return f'{month_label(obj.first_month)} a {month_label(obj.last_month)}'

    @admin.display(description='Avisos')
    def avisos(self, obj):
        return sum(1 for issue in obj.issues if issue.get('severity') == 'warning') or ''

    @admin.display(description='Problemas')
    def problemas(self, obj):
        if not obj.issues:
            return '-'
        rows = format_html_join(
            '',
            '<tr><td>{}</td><td>{}</td><td>{}</td></tr>',
            (
                ('erro' if issue.get('severity') == 'error' else 'aviso', issue.get('origin', ''), issue.get('message', ''))
                for issue in obj.issues
            ),
        )
        return format_html('<table><tr><th>Tipo</th><th>Onde</th><th>Mensagem</th></tr>{}</table>', rows)

    @admin.action(description='Reprocessar')
    def reprocess(self, request, queryset):
        queued = sum(1 for publication in queryset if jobs.enqueue(publication))
        self.message_user(request, f'{queued} PDF(s) de volta na fila. {WORKER_HINT}')


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AdjustmentIndexValue)
class AdjustmentIndexValueAdmin(ReadOnlyAdmin):
    list_display = ['index', 'mes', 'value', 'publication']
    list_filter = ['index__base_date', 'index']
    date_hierarchy = 'month'
    list_select_related = ['index', 'publication']
    list_per_page = 200

    @admin.display(description='Mês', ordering='month')
    def mes(self, obj):
        return month_label(obj.month)


@admin.register(AdjustmentIndexRevision)
class AdjustmentIndexRevisionAdmin(ReadOnlyAdmin):
    list_display = ['index', 'mes', 'old_value', 'new_value', 'publication', 'revised_at']
    list_filter = ['index']
    list_select_related = ['index', 'publication']

    @admin.display(description='Mês', ordering='month')
    def mes(self, obj):
        return month_label(obj.month)
