from django.urls import path

from accounts import views

urlpatterns = [
    path("", views.home, name="home"),
    path("account/", views.account, name="account"),
    path("users/", views.user_list, name="user_list"),
    path("users/<uuid:pk>/", views.user_edit, name="user_edit"),
    path("users/<uuid:pk>/avatar/<slug:key>/", views.avatar, name="avatar"),
    path("users/<uuid:pk>/remove-avatar/", views.avatar_remove, name="avatar_remove"),
    path("your-picture/", views.avatar_set, name="avatar_set"),
    path("roles/", views.role_list, name="role_list"),
    path("roles/new/", views.role_edit, name="role_new"),
    path("roles/<uuid:pk>/", views.role_edit, name="role_edit"),
    path("roles/<uuid:pk>/delete/", views.role_delete, name="role_delete"),
    path("groups/", views.group_mappings, name="group_mappings"),
    path("groups/<uuid:pk>/delete/", views.group_mapping_delete, name="group_mapping_delete"),
    path("audit/", views.audit_log, name="audit_log"),
]
