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
    admin_extensions.add_action(SourceFile, minha_acao)   # decorada com @admin.action
    admin_extensions.add_object_tool(SourceFile, "Rótulo", "admin:nome_da_url")  # botão no topo da lista

Os admins do core (ExtensibleAdmin) somam esses itens aos seus na hora
de montar cada tela.
"""

from __future__ import annotations

from collections import defaultdict

from django.contrib import admin

_list_filters: dict[type, list] = defaultdict(list)
_inlines: dict[type, list] = defaultdict(list)
_readonly_fields: dict[type, list] = defaultdict(list)
_actions: dict[type, list] = defaultdict(list)
_object_tools: dict[type, list] = defaultdict(list)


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


def add_action(model: type, action) -> None:
    """`action`: função (modeladmin, request, queryset), decorada com @admin.action."""
    _add(_actions, model, action)


def add_object_tool(model: type, label: str, url_name: str) -> None:
    """Botão no topo da lista do model, ao lado de "Adicionar", que leva a `url_name`."""
    _add(_object_tools, model, (label, url_name))


def object_tools(model: type) -> list[tuple[str, str]]:
    """(rótulo, endereço) dos botões registrados para o model."""
    from django.urls import NoReverseMatch, reverse

    tools = []
    for label, url_name in _object_tools[model]:
        try:
            tools.append((label, reverse(url_name)))
        except NoReverseMatch:
            pass
    return tools


class ExtensibleAdmin(admin.ModelAdmin):
    """ModelAdmin do catálogo que aceita filtros, inlines, campos, ações e botões de outros apps."""

    change_list_template = "admin/core/extensible_change_list.html"

    def changelist_view(self, request, extra_context=None):
        extra_context = {"extension_tools": object_tools(self.model), **(extra_context or {})}
        return super().changelist_view(request, extra_context)

    def get_actions(self, request):
        actions = super().get_actions(request)
        if self.actions is None or "_popup" in request.GET:  # o admin esconde as ações nesses casos
            return actions
        for action in _actions[self.model]:
            description = getattr(action, "short_description", action.__name__.replace("_", " "))
            actions[action.__name__] = (action, action.__name__, description)
        return actions

    def get_list_filter(self, request):
        return [*super().get_list_filter(request), *_list_filters[self.model]]

    def get_inlines(self, request, obj):
        return [*super().get_inlines(request, obj), *_inlines[self.model]]

    def get_readonly_fields(self, request, obj=None):
        return [*super().get_readonly_fields(request, obj), *_readonly_fields[self.model]]


def hide_from_index(model_admin_class):
    """
    Tira a tela do índice do admin; ela continua acessível pelo endereço
    e pelos links (de Arquivos, por exemplo). Uso: decorador da ModelAdmin.
    """

    def get_model_perms(self, request):
        return {}

    model_admin_class.get_model_perms = get_model_perms
    return model_admin_class
