"""Root URL configuration for pumppath project."""

from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('routing.urls')),
]
