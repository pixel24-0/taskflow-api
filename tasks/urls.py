"""TaskFlow API URL routes."""
from django.urls import path

from . import views

urlpatterns = [
    # auth
    path("auth/register/", views.auth_register, name="auth-register"),
    path("auth/login/", views.auth_login, name="auth-login"),
    path("auth/me/", views.auth_me, name="auth-me"),
    path("auth/logout/", views.auth_logout, name="auth-logout"),
    # projects
    path("projects/", views.projects, name="projects"),
    path("projects/<int:project_id>/", views.project_detail, name="project-detail"),
    # tasks
    path("tasks/", views.tasks, name="tasks"),
    path("tasks/<int:task_id>/", views.task_detail, name="task-detail"),
    path("tasks/<int:task_id>/tags/", views.task_tags, name="task-tags-add"),
    path("tasks/<int:task_id>/tags/<str:tag_name>/", views.task_tags, name="task-tags-remove"),
    # stats
    path("stats/", views.stats, name="stats"),
]
