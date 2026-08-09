from django.urls import path

from . import views

app_name = "materials"

urlpatterns = [
    path("", views.material_list, name="list"),
    path("create/", views.material_create, name="create"),
    path("field-validate/", views.field_validate, name="field_validate"),
    path("tab/<slug:tab_name>/", views.tab_partial, name="tab"),
    path("<str:material_no>/", views.material_detail, name="detail"),
    path("<str:material_no>/edit/", views.material_edit, name="edit"),
    path("<str:material_no>/submit/", views.material_submit, name="submit"),
    path("<str:material_no>/resubmit/", views.material_resubmit, name="resubmit"),
    path("<str:material_no>/delete/", views.material_delete, name="delete"),
]
