"""
Admin dos arquivos recebidos (todas as fontes) e o título do site. Os
apps de fonte (sicro, indices, anp) têm as telas de envio e acrescentam
filtros e ações às telas uns dos outros por core.admin_extensions.
"""

from django.contrib import admin
from django.utils.html import format_html

from core.models import File

admin.site.site_header = "CATÁLOGO DE PREÇOS"
admin.site.index_title = "API custos"
admin.site.site_title = "Administração"


@admin.register(File)
class FileAdmin(admin.ModelAdmin):
    """Consulta: o envio é feito na tela de cada fonte (SICRO, índices, ANP)."""

    list_display = ['original_name', 'kind', 'file_format', 'tamanho', 'uploaded_at', 'baixar']
    list_filter = ['kind', 'file_format']
    search_fields = ['original_name', 'sha256']
    date_hierarchy = 'uploaded_at'

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    @admin.display(description='Tamanho', ordering='size')
    def tamanho(self, obj):
        return f'{obj.size / 1024:,.0f} KB'.replace(',', '.')

    @admin.display(description='Arquivo')
    def baixar(self, obj):
        return format_html('<a href="{}">baixar</a>', obj.file.url) if obj.file else '-'
