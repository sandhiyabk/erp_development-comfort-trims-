from django.urls import path

from . import views

app_name = "approvals"

urlpatterns = [
    path("", views.approvals_list, name="list"),
    path("<str:material_no>/approve/", views.approve, name="approve"),
    path("<str:material_no>/reject/", views.reject, name="reject"),
]
