"""
Admin dos preços ANP de asfaltos:

- Publicações (planilhas): botão "Enviar planilhas ANP" (.xlsx ou zip),
  a fila com a situação de cada planilha, os problemas e a ação
  Reprocessar;
- Produtos: nome, último mês publicado, grafias e materiais SICRO
  (editáveis);
- Materiais SICRO ↔ produtos ANP: a correspondência (editável);
- Preços e Revisões: só consulta.
"""

from django.contrib import admin, messages
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from anp import jobs
from anp.forms import UploadPricesForm
from anp.models import (
    AsphaltPrice,
    AsphaltPriceRevision,
    AsphaltProduct,
    AsphaltProductAlias,
    PricePublication,
    SicroAsphaltMaterial,
    month_label,
)

WORKER_HINT = "O worker (python manage.py run_worker) lê e grava os preços; acompanhe a situação nesta lista."


class AliasInline(admin.TabularInline):
    model = AsphaltProductAlias
    extra = 1


class SicroInline(admin.TabularInline):
    model = SicroAsphaltMaterial
    extra = 0


@admin.register(AsphaltProduct)
class AsphaltProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'sicro', 'descontinuado', 'precos']
    search_fields = ['name', 'aliases__normalized_label', 'sicro_materials__sicro_code']
    inlines = [AliasInline, SicroInline]

    @admin.display(description='SICRO')
    def sicro(self, obj):
        return ', '.join(m.sicro_code for m in obj.sicro_materials.all())

    @admin.display(description='Descontinuado após', ordering='discontinued_after')
    def descontinuado(self, obj):
        return month_label(obj.discontinued_after) if obj.discontinued_after else ''

    @admin.display(description='Preços')
    def precos(self, obj):
        url = reverse('admin:anp_asphaltprice_changelist') + f'?product__id__exact={obj.pk}'
        return format_html('<a href="{}">{}</a>', url, obj.prices.count())


@admin.register(SicroAsphaltMaterial)
class SicroAsphaltMaterialAdmin(admin.ModelAdmin):
    list_display = ['sicro_code', 'sicro_description', 'sicro_unit', 'product']
    search_fields = ['sicro_code', 'sicro_description', 'product__name']
    list_select_related = ['product']


@admin.register(PricePublication)
class PricePublicationAdmin(admin.ModelAdmin):
    list_display = ['original_name', 'status', 'scope', 'meses', 'values_count', 'missing_count', 'new_values', 'revised_values', 'uploaded_at', 'finished_at']
    list_filter = ['status', 'scope']
    search_fields = ['upload__original_name', 'summary']
    list_select_related = ['upload']
    readonly_fields = ['original_name', 'uploaded_at'] + [f.name for f in PricePublication._meta.fields if f.name != 'issues'] + ['problemas']
    exclude = ['issues']
    actions = ['reprocess']
    change_list_template = "admin/anp/pricepublication/change_list.html"

    def get_urls(self):
        custom = [path("enviar/", self.admin_site.admin_view(self.upload_view), name="anp_pricepublication_upload")]
        return custom + super().get_urls()

    def upload_view(self, request):
        form = UploadPricesForm(request.POST or None, request.FILES or None)
        if request.method == "POST" and form.is_valid():
            uploads = []
            for uploaded in form.cleaned_data["files"]:
                uploads += jobs.store_many(uploaded.name, uploaded.read())
            queued = [u for u in uploads if u.publication]
            if queued:
                self.message_user(request, f"{len(queued)} planilha(s) na fila. {WORKER_HINT}", messages.SUCCESS)
            for upload in uploads:
                if not upload.publication:
                    self.message_user(request, f"{upload.name}: {upload.message}", messages.WARNING)
            if not uploads:
                self.message_user(request, "Nenhuma planilha encontrada nos arquivos enviados.", messages.WARNING)
            return redirect(reverse("admin:anp_pricepublication_changelist"))
        context = {
            **self.admin_site.each_context(request),
            "title": "Enviar planilhas ANP",
            "opts": self.model._meta,
            "form": form,
        }
        return TemplateResponse(request, "admin/anp/upload.html", context)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Meses')
    def meses(self, obj):
        if not obj.first_month:
            return '-'
        return f'{month_label(obj.first_month)} a {month_label(obj.last_month)}'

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
        self.message_user(request, f'{queued} planilha(s) de volta na fila. {WORKER_HINT}')


class ReadOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(AsphaltPrice)
class AsphaltPriceAdmin(ReadOnlyAdmin):
    list_display = ['product', 'scope', 'locality', 'mes', 'price', 'publication']
    list_filter = ['scope', 'locality', 'product']
    date_hierarchy = 'month'
    list_select_related = ['product', 'publication']
    list_per_page = 200

    @admin.display(description='Mês', ordering='month')
    def mes(self, obj):
        return month_label(obj.month)


@admin.register(AsphaltPriceRevision)
class AsphaltPriceRevisionAdmin(ReadOnlyAdmin):
    list_display = ['product', 'scope', 'locality', 'mes', 'old_price', 'new_price', 'publication', 'revised_at']
    list_filter = ['scope', 'product']
    list_select_related = ['product', 'publication']

    @admin.display(description='Mês', ordering='month')
    def mes(self, obj):
        return month_label(obj.month)
