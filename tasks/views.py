"""
TaskFlow JSON API — hand-written views, no DRF.

Auth model: POST /api/auth/register and /api/auth/login return a bearer
token (Authorization: Token <key>). The API is therefore cookie-free and
csrf_exempt is correct here — do NOT reuse this pattern for cookie-based
views.
"""

import json
import secrets
from datetime import date
from functools import wraps

from django.contrib.auth import authenticate
from django.contrib.auth.models import User
from django.db.models import Count, F, Q
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import Project, Tag, Task

# ---------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------


def _json_body(request):
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
        return body if isinstance(body, dict) else {}
    except (ValueError, UnicodeDecodeError):
        return {}


def _bad(errors, status=400):
    return JsonResponse({"ok": False, "errors": errors}, status=status)


def _ok(payload, status=200):
    return JsonResponse({"ok": True, **payload}, status=status)


def _current_user(request):
    """Resolve Authorization: Token <key> → User, or None."""
    header = request.headers.get("Authorization", "")
    if not header.startswith("Token "):
        return None
    key = header[6:].strip()
    if not key:
        return None
    return User.objects.filter(auth_tokens__key=key).first()


def _login_required(view):
    """Wrap a view so it only runs for valid token-authenticated users."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        user = _current_user(request)
        if user is None:
            return _bad(["authentication required — send Authorization: Token <key>"], 401)
        request.taskflow_user = user
        return view(request, *args, **kwargs)

    return csrf_exempt(wrapper)


def _serialize_task(task):
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "status": task.status,
        "priority": task.priority,
        "due_date": task.due_date.isoformat() if task.due_date else None,
        "overdue": bool(task.due_date and task.due_date < date.today() and task.status != Task.STATUS_DONE),
        "project": {"id": task.project.id, "name": task.project.name} if task.project else None,
        "tags": [t.name for t in task.tags.all()],
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat(),
    }


def _serialize_project(project):
    return {
        "id": project.id,
        "name": project.name,
        "description": project.description,
        "task_count": project.tasks.count(),
        "created_at": project.created_at.isoformat(),
    }


VALID_STATUS = {Task.STATUS_TODO, Task.STATUS_DOING, Task.STATUS_DONE}
VALID_PRIORITY = {Task.PRIORITY_LOW, Task.PRIORITY_MED, Task.PRIORITY_HIGH}


def _parse_date(value, errors, field):
    from datetime import datetime

    if not value:
        return None
    try:
        return datetime.strptime(str(value), "%Y-%m-%d").date()
    except ValueError:
        errors.append(f"{field} must be YYYY-MM-DD")
        return None


# ---------------------------------------------------------------------
# auth
# ---------------------------------------------------------------------


def _issue_token(user):
    """One token per login; older tokens of the same user stay valid."""
    from .models import ApiToken

    return ApiToken.objects.create(user=user, key=secrets.token_hex(20)).key


@csrf_exempt
@require_POST
def auth_register(request):
    body = _json_body(request)
    username = (body.get("username") or "").strip()
    password = body.get("password") or ""
    errors = []
    if not (3 <= len(username) <= 30) or not username.replace("_", "").isalnum():
        errors.append("username must be 3-30 chars (letters, digits, underscore)")
    if len(password) < 6:
        errors.append("password must be at least 6 characters")
    if errors:
        return _bad(errors)
    if User.objects.filter(username__iexact=username).exists():
        return _bad(["username already taken"], 409)
    user = User.objects.create_user(username=username, password=password)
    token = _issue_token(user)
    return _ok({"token": token, "user": {"id": user.id, "username": user.username}}, 201)


@csrf_exempt
@require_POST
def auth_login(request):
    body = _json_body(request)
    user = authenticate(username=(body.get("username") or "").strip(), password=body.get("password") or "")
    if user is None:
        return _bad(["invalid username or password"], 401)
    return _ok({"token": _issue_token(user), "user": {"id": user.id, "username": user.username}})


@_login_required
@require_GET
def auth_me(request):
    return _ok({"user": {"id": request.taskflow_user.id, "username": request.taskflow_user.username}})


@_login_required
@require_POST
def auth_logout(request):
    from .models import ApiToken

    header = request.headers.get("Authorization", "")
    ApiToken.objects.filter(key=header[6:].strip(), user=request.taskflow_user).delete()
    return _ok({"detail": "logged out"})


# ---------------------------------------------------------------------
# projects
# ---------------------------------------------------------------------


@_login_required
@require_http_methods(["GET", "POST"])
def projects(request):
    if request.method == "POST":
        body = _json_body(request)
        name = (body.get("name") or "").strip()
        if not name:
            return _bad(["name is required"])
        project = Project.objects.create(
            name=name, description=(body.get("description") or "").strip(), owner=request.taskflow_user
        )
        return _ok({"project": _serialize_project(project)}, 201)
    data = [_serialize_project(p) for p in Project.objects.filter(owner=request.taskflow_user)]
    return _ok({"projects": data, "count": len(data)})


@_login_required
@require_http_methods(["GET", "PATCH", "DELETE"])
def project_detail(request, project_id):
    project = Project.objects.filter(id=project_id, owner=request.taskflow_user).first()
    if project is None:
        return _bad(["project not found"], 404)

    if request.method == "GET":
        return _ok({"project": _serialize_project(project)})

    if request.method == "PATCH":
        body = _json_body(request)
        if "name" in body:
            name = (body.get("name") or "").strip()
            if not name:
                return _bad(["name cannot be empty"])
            project.name = name
        if "description" in body:
            project.description = (body.get("description") or "").strip()
        project.save()
        return _ok({"project": _serialize_project(project)})

    project.delete()
    return _ok({"detail": "project deleted"})


# ---------------------------------------------------------------------
# tasks
# ---------------------------------------------------------------------


@_login_required
@require_http_methods(["GET", "POST"])
def tasks(request):
    user = request.taskflow_user

    if request.method == "POST":
        body = _json_body(request)
        errors = []
        title = (body.get("title") or "").strip()
        if not title or len(title) > 120:
            errors.append("title is required (max 120 chars)")
        status = body.get("status") or Task.STATUS_TODO
        priority = body.get("priority") or Task.PRIORITY_MED
        if status not in VALID_STATUS:
            errors.append("status must be todo | doing | done")
        if priority not in VALID_PRIORITY:
            errors.append("priority must be low | medium | high")
        due = _parse_date(body.get("due_date"), errors, "due_date")

        project = None
        if body.get("project_id"):
            project = Project.objects.filter(id=body["project_id"], owner=user).first()
            if project is None:
                errors.append("project_id does not exist for this user")
        if errors:
            return _bad(errors)

        task = Task.objects.create(
            owner=user,
            title=title,
            description=(body.get("description") or "").strip(),
            status=status,
            priority=priority,
            due_date=due,
            project=project,
        )
        for name in body.get("tags") or []:
            tag, _ = Tag.objects.get_or_create(name=str(name).strip()[:30], owner=user)
            task.tags.add(tag)
        return _ok({"task": _serialize_task(task)}, 201)

    # GET — filter + search + paginate
    qs = Task.objects.filter(owner=user).prefetch_related("tags").select_related("project")

    params = request.GET
    status = params.get("status")
    priority = params.get("priority")
    project_id = params.get("project")
    search = params.get("q")
    overdue = params.get("overdue")
    tag = params.get("tag")

    if status:
        if status not in VALID_STATUS:
            return _bad(["status must be todo | doing | done"])
        qs = qs.filter(status=status)
    if priority:
        if priority not in VALID_PRIORITY:
            return _bad(["priority must be low | medium | high"])
        qs = qs.filter(priority=priority)
    if project_id:
        qs = qs.filter(project__id=project_id, owner=user)
    if search:
        qs = qs.filter(Q(title__icontains=search) | Q(description__icontains=search))
    if overdue in ("1", "true"):
        qs = qs.filter(due_date__lt=date.today()).exclude(status=Task.STATUS_DONE)
    if tag:
        qs = qs.filter(tags__name=tag)

    if params.get("order") == "due":
        # tasks without a due date sink to the end of the list
        qs = qs.order_by(F("due_date").asc(nulls_last=True), "-priority")
    elif params.get("order") == "priority":
        qs = qs.order_by("-priority", "due_date")

    total = qs.count()
    try:
        limit = min(max(int(params.get("limit", 20)), 1), 100)
        offset = max(int(params.get("offset", 0)), 0)
    except ValueError:
        return _bad(["limit and offset must be integers"])
    items = [_serialize_task(t) for t in qs[offset : offset + limit]]
    return _ok({"tasks": items, "count": len(items), "total": total, "limit": limit, "offset": offset})


@_login_required
@require_http_methods(["GET", "PATCH", "DELETE"])
def task_detail(request, task_id):
    task = Task.objects.filter(id=task_id, owner=request.taskflow_user).first()
    if task is None:
        return _bad(["task not found"], 404)

    if request.method == "GET":
        return _ok({"task": _serialize_task(task)})

    if request.method == "PATCH":
        body = _json_body(request)
        errors = []
        if "title" in body:
            title = (body.get("title") or "").strip()
            if not title or len(title) > 120:
                errors.append("title is required (max 120 chars)")
            else:
                task.title = title
        if "description" in body:
            task.description = (body.get("description") or "").strip()
        if "status" in body:
            if body["status"] not in VALID_STATUS:
                errors.append("status must be todo | doing | done")
            else:
                task.status = body["status"]
        if "priority" in body:
            if body["priority"] not in VALID_PRIORITY:
                errors.append("priority must be low | medium | high")
            else:
                task.priority = body["priority"]
        if "due_date" in body:
            task.due_date = _parse_date(body.get("due_date"), errors, "due_date")
        if "project_id" in body:
            if body["project_id"] is None:
                task.project = None
            else:
                project = Project.objects.filter(id=body["project_id"], owner=request.taskflow_user).first()
                if project is None:
                    errors.append("project_id does not exist for this user")
                else:
                    task.project = project
        if errors:
            return _bad(errors)
        task.save()
        return _ok({"task": _serialize_task(task)})

    task.delete()
    return _ok({"detail": "task deleted"})


@_login_required
@require_http_methods(["POST", "DELETE"])
def task_tags(request, task_id, tag_name=None):
    task = Task.objects.filter(id=task_id, owner=request.taskflow_user).first()
    if task is None:
        return _bad(["task not found"], 404)

    if request.method == "POST":
        body = _json_body(request)
        name = ((body.get("name") or "") or "").strip()
        if not name or len(name) > 30:
            return _bad(["tag name is required (max 30 chars)"])
        tag, _ = Tag.objects.get_or_create(name=name, owner=request.taskflow_user)
        task.tags.add(tag)
        return _ok({"task": _serialize_task(task)})

    # DELETE /api/tasks/<id>/tags/<name>/
    tag = Tag.objects.filter(name=tag_name, owner=request.taskflow_user).first()
    if tag is None:
        return _bad(["tag not found"], 404)
    task.tags.remove(tag)
    return _ok({"task": _serialize_task(task)})


# ---------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------


@_login_required
@require_GET
def stats(request):
    user = request.taskflow_user
    by_status = dict(Task.objects.filter(owner=user).values_list("status").annotate(n=Count("id")))
    by_priority = dict(Task.objects.filter(owner=user).values_list("priority").annotate(n=Count("id")))
    overdue = Task.objects.filter(owner=user, due_date__lt=date.today()).exclude(status=Task.STATUS_DONE).count()
    return _ok({
        "stats": {
            "total": sum(by_status.values()),
            "by_status": {s: by_status.get(s, 0) for s in VALID_STATUS},
            "by_priority": {p: by_priority.get(p, 0) for p in VALID_PRIORITY},
            "overdue": overdue,
            "projects": Project.objects.filter(owner=user).count(),
        }
    })
