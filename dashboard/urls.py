from django.urls import path

from . import views

app_name = "dashboard"

urlpatterns = [
    path("", views.home, name="home"),
    path("upload/", views.upload_materials, name="upload"),
    path("upload/template/", views.upload_template, name="upload_template"),
]
