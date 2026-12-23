"""
Admin dos preços ANP de asfaltos:

- Publicações (planilhas): a situação de cada planilha e os problemas.
  Fora do índice do admin: o envio e a lista dos arquivos ficam em
  Arquivos (core), que leva a esta tela pela coluna Processamento;
- Produtos: nome, último mês publicado, grafias e materiais SICRO
  (editáveis);
- Materiais SICRO ↔ produtos ANP: a correspondência (editável);
- Preços e Revisões: só consulta;
- Alíquotas de ICMS: grafo origem → destino (27 × 27 UFs), editável na
  lista ou na matriz (UC-11);
- Origens (refinarias e distribuidoras): cadastro um a um ou importação
  de shapefile em .zip (UC18).
"""

from decimal import Decimal, InvalidOperation

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html, format_html_join

from core import admin_extensions
from anp import icms_reference, jobs, shapefile_import
from anp.forms import ShapefileMappingForm, ShapefileUploadForm
from anp.models import (
    AsphaltPrice,
    AsphaltPriceRevision,
    AsphaltProduct,
    AsphaltProductAlias,
    AsphaltOrigin,
    IcmsRate,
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


@admin_extensions.hide_from_index
@admin.register(PricePublication)
class PricePublicationAdmin(admin.ModelAdmin):
    list_display = ['original_name', 'status', 'scope', 'meses', 'values_count', 'missing_count', 'new_values', 'revised_values', 'uploaded_at', 'finished_at']
    list_filter = ['status', 'scope']
    search_fields = ['upload__original_name', 'summary']
    list_select_related = ['upload']
    readonly_fields = ['original_name', 'uploaded_at'] + [f.name for f in PricePublication._meta.fields if f.name != 'issues'] + ['problemas']
    exclude = ['issues']
    actions = ['reprocess']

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


@admin.register(IcmsRate)
class IcmsRateAdmin(admin.ModelAdmin):
    """Grafo do ICMS: uma aresta por par de UFs (criadas pela migration).

    Só a alíquota e a fonte mudam: na lista (filtros por origem e destino)
    ou na matriz, que mostra o grafo como a tabela de referência (origem nas
    linhas, destino nas colunas, alíquota interna na diagonal).
    """

    list_display = ['origin_uf', 'destination_uf', 'tipo', 'rate', 'notes', 'updated_at']
    list_editable = ['rate', 'notes']
    list_filter = ['origin_uf', 'destination_uf']
    list_per_page = 100
    readonly_fields = ['origin_uf', 'destination_uf', 'updated_at']
    fields = ['origin_uf', 'destination_uf', 'rate', 'notes', 'updated_at']
    change_list_template = 'admin/anp/icmsrate/change_list.html'

    @admin.display(description='Operação')
    def tipo(self, obj):
        return 'Interna' if obj.internal else 'Interestadual'

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        custom = [
            path('matriz/', self.admin_site.admin_view(self.matrix_view), name='anp_icmsrate_matrix'),
        ]
        return custom + super().get_urls()

    def matrix_view(self, request):
        if not self.has_view_permission(request):
            raise PermissionDenied
        editable = self.has_change_permission(request)
        edges = {(edge.origin_uf, edge.destination_uf): edge for edge in IcmsRate.objects.all()}
        ufs = icms_reference.UFS
        errors = []
        if request.method == 'POST':
            if not editable:
                raise PermissionDenied
            changed = []
            for (origin, destination), edge in edges.items():
                key = f'r_{origin}_{destination}'
                if key not in request.POST:
                    continue
                text = request.POST[key].strip().replace(',', '.')
                try:
                    value = Decimal(text) if text else None
                except InvalidOperation:
                    value = None
                    errors.append(f'{origin} → {destination}: "{request.POST[key]}" não é número.')
                    continue
                if value is not None and not (0 <= value <= 100):
                    errors.append(f'{origin} → {destination}: a alíquota vai de 0 a 100.')
                    continue
                if value != edge.rate:
                    edge.rate = value
                    changed.append(edge)
            if not errors:
                for edge in changed:
                    edge.save(update_fields=['rate', 'updated_at'])
                messages.success(request, f'{len(changed)} alíquota(s) alterada(s).')
                return redirect('admin:anp_icmsrate_matrix')
        rows = [
            {
                'origin': origin,
                'cells': [
                    {
                        'destination': destination,
                        'edge': edges.get((origin, destination)),
                        'name': f'r_{origin}_{destination}',
                        'internal': origin == destination,
                    }
                    for destination in ufs
                ],
            }
            for origin in ufs
        ]
        context = {
            **self.admin_site.each_context(request),
            'opts': self.model._meta,
            'title': 'ICMS: matriz origem × destino',
            'ufs': ufs,
            'rows': rows,
            'editable': editable,
            'errors': errors,
        }
        return TemplateResponse(request, 'admin/anp/icmsrate/matrix.html', context)


@admin.register(AsphaltOrigin)
class AsphaltOriginAdmin(admin.ModelAdmin):
    """Refinarias e distribuidoras: a UF dá o preço da ANP e o ICMS (UC-11).

    Cadastro um a um ou pelo botão "Importar shapefile" (UC18): envio do
    .zip, escolha das colunas com a prévia e gravação numa transação.
    """

    list_display = ['name', 'code', 'kind', 'municipality', 'uf', 'coordenadas', 'materiais', 'source', 'active']
    list_filter = ['kind', 'source', 'uf', 'active']
    list_editable = ['active']
    search_fields = ['name', 'code', 'company', 'municipality']
    filter_horizontal = ['materials']
    fields = [
        'name', 'kind', 'code', 'company', 'municipality', 'uf', ('latitude', 'longitude'),
        'materials', 'active', 'source', 'notes',
    ]
    readonly_fields = ['source']
    change_list_template = 'admin/anp/asphaltorigin/change_list.html'

    SESSION_KEY = 'anp_shapefile_import'

    @admin.display(description='Coordenadas')
    def coordenadas(self, obj):
        if obj.latitude is None or obj.longitude is None:
            return '—'
        return f'{obj.latitude}, {obj.longitude}'

    def get_urls(self):
        custom = [
            path(
                'importar-shapefile/',
                self.admin_site.admin_view(self.import_shapefile_view),
                name='anp_asphaltorigin_import_shapefile',
            ),
        ]
        return custom + super().get_urls()

    def import_shapefile_view(self, request):
        if not self.has_add_permission(request) or not self.has_change_permission(request):
            raise PermissionDenied
        stored = request.session.get(self.SESSION_KEY)
        data = shapefile_import.ShapefileData.from_session(stored) if stored else None
        upload_form = ShapefileUploadForm()
        mapping_form = None

        if request.method == 'POST' and request.POST.get('step') == 'upload':
            upload_form = ShapefileUploadForm(request.POST, request.FILES)
            if upload_form.is_valid():
                file = upload_form.cleaned_data['file']
                try:
                    data = shapefile_import.read_zip(file, filename=file.name)
                except shapefile_import.ShapefileError as exc:
                    upload_form.add_error('file', str(exc))
                    data = None
                else:
                    request.session[self.SESSION_KEY] = data.to_session()
            else:
                data = None
            if data is None:
                request.session.pop(self.SESSION_KEY, None)
        elif request.method == 'POST' and request.POST.get('step') == 'import' and data is not None:
            mapping_form = ShapefileMappingForm(request.POST, fields=data.fields)
            if mapping_form.is_valid():
                try:
                    summary = shapefile_import.import_origins(
                        data,
                        mapping_form.mapping(),
                        kind=mapping_form.cleaned_data['kind'],
                        title_case=mapping_form.cleaned_data['title_case'],
                        deactivate_missing=mapping_form.cleaned_data['deactivate_missing'],
                    )
                except shapefile_import.ShapefileError as exc:
                    mapping_form.add_error(None, str(exc))
                else:
                    request.session.pop(self.SESSION_KEY, None)
                    self._report(request, data, summary)
                    return redirect('admin:anp_asphaltorigin_changelist')
        elif request.method == 'POST' and request.POST.get('step') == 'cancel':
            request.session.pop(self.SESSION_KEY, None)
            return redirect('admin:anp_asphaltorigin_changelist')

        preview = []
        if data is not None:
            if mapping_form is None:
                suggestion = shapefile_import.suggest_mapping(data.fields)
                mapping_form = ShapefileMappingForm(
                    initial={
                        'kind': shapefile_import.suggest_kind(data.filename),
                        'title_case': True,
                        **{f'col_{target}': column for target, column in suggestion.items()},
                    },
                    fields=data.fields,
                )
            preview = [
                [row['attrs'].get(name, '') for name in data.fields] + [row['lat'], row['lon']]
                for row in data.rows[:10]
            ]
        context = {
            **self.admin_site.each_context(request),
            'title': 'Importar origens de shapefile',
            'opts': self.model._meta,
            'upload_form': upload_form,
            'mapping_form': mapping_form,
            'data': data,
            'preview': preview,
        }
        return TemplateResponse(request, 'admin/anp/asphaltorigin/import_shapefile.html', context)

    def _report(self, request, data, summary):
        text = (
            f'{data.filename}: {len(summary.created)} origem(ns) nova(s), '
            f'{len(summary.updated)} atualizada(s), {len(summary.skipped)} linha(s) ignorada(s)'
        )
        if summary.deactivated:
            text += f', {len(summary.deactivated)} desativada(s) por não estarem no arquivo'
        self.message_user(request, f'{text}.', messages.SUCCESS if summary.created or summary.updated else messages.WARNING)
        for reason in summary.skipped[:20]:
            self.message_user(request, f'Ignorada — {reason}', messages.WARNING)
        if len(summary.skipped) > 20:
            self.message_user(request, f'... e mais {len(summary.skipped) - 20} linha(s) ignorada(s).', messages.WARNING)
        if summary.deactivated:
            self.message_user(request, 'Desativadas: ' + '; '.join(summary.deactivated), messages.INFO)

    def get_queryset(self, request):
        return super().get_queryset(request).prefetch_related('materials')

    @admin.display(description='Materiais')
    def materiais(self, obj):
        codes = [material.sicro_code for material in obj.materials.all()]
        return ', '.join(codes) if codes else 'todos'
