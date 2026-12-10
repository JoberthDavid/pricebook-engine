"""
Admin do catálogo do scraper. Outros apps acrescentam filtros, inlines e
campos a estas telas por core.admin_extensions (o ingestion, os problemas
de processamento; o validations, a validação das composições).
"""

from django.contrib import admin

from core.admin_extensions import ExtensibleAdmin
from core.models import (
    AuxiliaryActivityItem,
    Composition,
    EquipmentItem,
    GenericDescription,
    GenericItem,
    MaterialItem,
    MonetaryValue,
    TransportItem,
    Unit,
    WorkmanItem,
)

admin.site.site_header = "CATÁLOGO DE PREÇOS"
admin.site.index_title = "API custos"
admin.site.site_title = "Administração"


class UnitAdmin(ExtensibleAdmin):

    order_by = ['unit',]
    list_filter = ['dimensional',]


class CompositionAdmin(ExtensibleAdmin):

    order_by = ['composition_group','source_files',]
    list_filter = ['composition_group']
    search_fields = ['generic_item__code', 'generic_description__description']


class EquipmentItemAdmin(ExtensibleAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class WorkmanItemAdmin(ExtensibleAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class MaterialItemAdmin(ExtensibleAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class AuxiliaryActivitytemAdmin(ExtensibleAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class TransportItemAdmin(ExtensibleAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description', 'input_group']
    list_filter = [ 'source_files', 'input_group']


class GenericItemAdmin(ExtensibleAdmin):

    order_by = 'code'
    list_display = [ 'code',]
    search_fields = ['code',]
    list_filter = [ 'source_files', ]


class GenericDescriptionAdmin(ExtensibleAdmin):

    order_by = 'generic_items'
    list_display = [ 'description' ]
    search_fields = [ 'generic_items__code', 'description',]
    list_filter = [ 'source_files',]


class MonetaryValueAdmin(ExtensibleAdmin):

    order_by = 'generic_item'
    list_display = [ 'generic_item', 'monetary_value', 'unit','type_system']
    search_fields = [ 'generic_item__code',]
    list_filter = [ 'type_system', 'classification', 'source_file', 'unit__dimensional']


admin.site.register(MonetaryValue, MonetaryValueAdmin)
admin.site.register(GenericDescription, GenericDescriptionAdmin)
admin.site.register(GenericItem, GenericItemAdmin)
admin.site.register(Unit, UnitAdmin)
admin.site.register(Composition, CompositionAdmin)
admin.site.register(EquipmentItem, EquipmentItemAdmin)
admin.site.register(WorkmanItem, WorkmanItemAdmin)
admin.site.register(MaterialItem, MaterialItemAdmin)
admin.site.register(AuxiliaryActivityItem, AuxiliaryActivitytemAdmin)
admin.site.register(TransportItem, TransportItemAdmin)
