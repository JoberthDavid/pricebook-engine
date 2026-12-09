"""
Admin do SourceFile: upload das planilhas e ação "Processar arquivo".

Movido de core/admin.py. O model continua no core, então no admin ele
aparece na mesma seção de antes. O título do site é definido em
core/admin.py.
"""

from django.contrib import admin, messages
from django.db.models import QuerySet
from django.http import HttpRequest
from django.utils.translation import ngettext

from core.models import SourceFile
from ingestion.tasks import process_file_in_background


class SourceFileAdmin(admin.ModelAdmin):

    list_display = [ str, 'status']
    order_by = 'data_base'
    date_hierarchy = 'data_base'
    actions = ['process_file',]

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


admin.site.register(SourceFile, SourceFileAdmin)
