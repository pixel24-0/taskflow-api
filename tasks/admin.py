"""TaskFlow admin — quick Django-admin access to all models."""
from django.contrib import admin

from .models import ApiToken, Project, Tag, Task


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ["title", "owner", "status", "priority", "due_date", "project"]
    list_filter = ["status", "priority"]
    search_fields = ["title", "description"]


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ["name", "owner", "created_at"]
    search_fields = ["name"]


admin.site.register(Tag)
admin.site.register(ApiToken)
