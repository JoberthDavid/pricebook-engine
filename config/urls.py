"""
URL configuration for the pricebook-engine project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/4.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter

from accounts.sso import manifold_login
from anp.urls import router as anp_router
from indices.urls import router as indices_router
from sicro.urls import router as sicro_router
from validations.urls import router as validations_router

# Cada app define as suas rotas (sicro, validations, indices, anp); aqui
# elas são montadas na raiz, num roteador só, para que a página inicial
# da API (/) liste todas. As URLs não mudam.
api = DefaultRouter()
for app_router in (validations_router, indices_router, anp_router, sicro_router):
    api.registry.extend(app_router.registry)

urlpatterns = [
    # Login integrado: o admin do Manifold envia o token para cá (app accounts).
    path('admin/sso/', manifold_login, name='manifold_login'),
    path('admin/', admin.site.urls),
    path('', include(api.urls)),
]
