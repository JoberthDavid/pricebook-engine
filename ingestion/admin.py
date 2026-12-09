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
from ingestion.tasks import process_data_base, process_file_in_background


class SourceFileAdmin(admin.ModelAdmin):

    list_display = [ str, 'status']
    order_by = 'data_base'
    date_hierarchy = 'data_base'
    actions = ['process_data_bases', 'process_file',]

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
