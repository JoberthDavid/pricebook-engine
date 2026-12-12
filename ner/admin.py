from django.contrib import admin

from ner.models import PluviometricStation


@admin.register(PluviometricStation)
class PluviometricStationAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "municipality", "state", "operator", "nere", "nd")
    list_filter = ("state", "operator")
    search_fields = ("code", "name", "municipality")
