from typing import Any
from django.contrib import admin
from core.models import Unit, Composition, EquipmentItem, WorkmanItem, MaterialItem, AuxiliaryActivityItem, TransportItem, GenericItem, GenericDescription, MonetaryValue


from core.usefuls.choices import *


admin.site.site_header = "SICRO"
admin.site.index_title = "API custos"
admin.site.site_title = "Administração"


class UnitAdmin(admin.ModelAdmin):

    order_by = ['unit',]
    list_filter = ['dimensional',]

class CompositionAdmin(admin.ModelAdmin):

    order_by = ['composition_group','source_files',]
    list_filter = ['composition_group',]
    search_fields = ['generic_item__code', 'generic_description__description']


class EquipmentItemAdmin(admin.ModelAdmin):
    
    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]
    

class WorkmanItemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class MaterialItemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class AuxiliaryActivitytemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description',]
    list_filter = [ 'source_files', ]


class TransportItemAdmin(admin.ModelAdmin):

    search_fields = ['composition__generic_item__code', 'generic_description__description', 'input_group']
    list_filter = [ 'source_files', 'input_group']


class GenericItemAdmin(admin.ModelAdmin):

    order_by = 'code'
    list_display = [ 'code',]
    search_fields = ['code',]
    list_filter = [ 'source_files', ]


class GenericDescriptionAdmin(admin.ModelAdmin):

    order_by = 'generic_items'
    list_display = [ 'description' ]
    search_fields = [ 'generic_items__code', 'description',]
    list_filter = [ 'source_files',]


class MonetaryValueAdmin(admin.ModelAdmin):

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