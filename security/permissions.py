from rest_framework.permissions import BasePermission


class HasScope(BasePermission):
    """
    Permissão pelos scopes do JWT. Cada app define a sua subclasse com
    `required_scope` (por exemplo, sicro:read).
    """

    required_scope = None
    message = "O token não possui autorização para esta operação."

    def has_permission(self, request, view):
        return self.has_required_scope(request, self.required_scope)

    def has_required_scope(self, request, required_scope):
        if not request.user or not request.user.is_authenticated:
            return False
        if not isinstance(request.auth, dict) or not required_scope:
            return False
        scopes = request.auth.get("scope")
        return isinstance(scopes, list) and required_scope in scopes


def read_scope(app: str) -> type[HasScope]:
    """Permissão de leitura de um app: <app>:read."""
    return type(f"Has{app.capitalize()}ReadScope", (HasScope,), {"required_scope": f"{app}:read"})
