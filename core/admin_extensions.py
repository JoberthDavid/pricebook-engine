"""
Pontos de extensão do admin do catálogo.

O core não pode depender dos outros apps (regra de arquitetura), mas
alguns deles mostram informação própria nas telas do catálogo: o
ingestion acrescenta o filtro "problemas no último processamento", e o
validations, o filtro e o histórico de validação nas composições. Eles
se registram aqui, no admin.py de cada um:

    from core import admin_extensions
    admin_extensions.add_list_filter(Composition, MeuFiltro)
    admin_extensions.add_inline(Composition, MeuInline)
    admin_extensions.add_readonly_field(Composition, minha_funcao)

Os admins do core (ExtensibleAdmin) somam esses itens aos seus na hora
de montar cada tela.
"""

from __future__ import annotations

from collections import defaultdict

from django.contrib import admin

_list_filters: dict[type, list] = defaultdict(list)
_inlines: dict[type, list] = defaultdict(list)
_readonly_fields: dict[type, list] = defaultdict(list)


def _add(registry: dict, model: type, item) -> None:
    if item not in registry[model]:
        registry[model].append(item)


def add_list_filter(model: type, list_filter) -> None:
    _add(_list_filters, model, list_filter)


def add_inline(model: type, inline: type) -> None:
    _add(_inlines, model, inline)


def add_readonly_field(model: type, field) -> None:
    """`field`: nome de atributo ou função (obj) -> valor, decorada com @admin.display."""
    _add(_readonly_fields, model, field)


class ExtensibleAdmin(admin.ModelAdmin):
    """ModelAdmin do catálogo que aceita filtros, inlines e campos de outros apps."""

    def get_list_filter(self, request):
        return [*super().get_list_filter(request), *_list_filters[self.model]]

    def get_inlines(self, request, obj):
        return [*super().get_inlines(request, obj), *_inlines[self.model]]

    def get_readonly_fields(self, request, obj=None):
        return [*super().get_readonly_fields(request, obj), *_readonly_fields[self.model]]
