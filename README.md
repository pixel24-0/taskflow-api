<div align="center">

# TaskFlow API — Task Management REST API

**A clean, hand-written JSON API for tasks and projects — Django 5, zero extra dependencies, token auth, filtering, pagination and stats.**

![CI](https://github.com/pixel24-0/taskflow-api/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![Django](https://img.shields.io/badge/Django-5.x-092E20?logo=django&logoColor=white)
![Tests](https://img.shields.io/badge/tests-21%20passing-16a34a)
![License](https://img.shields.io/badge/license-MIT-blue)

</div>

---

## Why this project

Most "todo API" tutorials reach for Django REST Framework on day one. Here the API is written
**by hand on plain Django** — every status code, every validation error and every permission
check is explicit. It is the same pattern used in my larger project
[sabzlearn-fullstack](https://github.com/pixel24-0/sabzlearn-fullstack), extracted into a small
codebase that is easy to read end-to-end in one sitting.

## Features

- **Token auth** — register / login return a bearer token (`Authorization: Token <key>`), logout revokes it
- **Projects & tasks** — full CRUD, owner-scoped (users can never see or touch each other's data)
- **Rich filtering** — by status, priority, project, tag, free-text search, overdue; ordering by due date or priority
- **Pagination** — `?limit=20&offset=0` with a total count
- **Stats endpoint** — counts by status/priority, overdue count, project count
- **Tags** — free-form labels, unique per user, add/remove on any task
- **Validation done right** — explicit field errors with HTTP 400/401/404/405/409
- **Zero dependencies** beyond Django itself; SQLite storage; `.env`-driven settings

## Quick start

```bash
git clone https://github.com/pixel24-0/taskflow-api.git
cd taskflow-api
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## API overview

Base URL: `http://127.0.0.1:8000/api/` — all bodies are JSON.

| Method | Path | Auth | Description |
| --- | --- | --- | --- |
| POST | `/auth/register/` | — | `{username, password}` → `201 {ok, token, user}` |
| POST | `/auth/login/` | — | `{username, password}` → `{ok, token, user}` |
| GET | `/auth/me/` | token | current user |
| POST | `/auth/logout/` | token | revokes the token |
| GET/POST | `/projects/` | token | list (owner-scoped) / create |
| GET/PATCH/DELETE | `/projects/{id}/` | token | read / update / delete |
| GET/POST | `/tasks/` | token | list (filters below) / create |
| GET/PATCH/DELETE | `/tasks/{id}/` | token | read / update / delete |
| POST | `/tasks/{id}/tags/` | token | add a tag `{name}` |
| DELETE | `/tasks/{id}/tags/{name}/` | token | remove a tag |
| GET | `/stats/` | token | aggregate counts |

**Task list filters:** `?status=todo|doing|done` · `?priority=low|medium|high` · `?project={id}` ·
`?tag={name}` · `?q=text` (title+description) · `?overdue=1` · `?order=due|priority` ·
`?limit=20&offset=0`

### Try it with curl

```bash
# register and keep the token
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/auth/register/ \
  -H 'Content-Type: application/json' \
  -d '{"username": "farbod", "password": "secret123"}' | python -c "import sys,json;print(json.load(sys.stdin)['token'])")

# create a task
curl -s -X POST http://127.0.0.1:8000/api/tasks/ \
  -H "Authorization: Token $TOKEN" -H 'Content-Type: application/json' \
  -d '{"title": "Ship the API", "priority": "high", "tags": ["release"], "due_date": "2026-12-01"}'

# filter: everything overdue, ordered by due date
curl -s -H "Authorization: Token $TOKEN" \
  "http://127.0.0.1:8000/api/tasks/?overdue=1&order=due"

# aggregate stats
curl -s -H "Authorization: Token $TOKEN" http://127.0.0.1:8000/api/stats/
```

## Example responses

```json
// POST /api/tasks/  →  201
{
  "ok": true,
  "task": {
    "id": 1, "title": "Ship the API", "description": "",
    "status": "todo", "priority": "high",
    "due_date": "2026-12-01", "overdue": false,
    "project": null, "tags": ["release"],
    "created_at": "2026-11-27T10:00:00.000000Z",
    "updated_at": "2026-11-27T10:00:00.000000Z"
  }
}

// error →  400
{ "ok": false, "errors": ["status must be todo | doing | done"] }
```

## Testing

```bash
python manage.py test    # 21 tests — auth, CRUD, ownership isolation,
                         # filters, ordering, pagination, stats, edge cases
```

CI runs the suite on Python 3.11 and 3.12 for every push and PR.

## Project structure

```
taskflow-api/
├── config/            # settings (env-driven), urls, wsgi
├── tasks/
│   ├── models.py      # Project, Tag, Task, ApiToken
│   ├── views.py       # the whole JSON API, hand-written
│   ├── urls.py
│   ├── admin.py
│   └── tests.py       # 21 tests
├── manage.py
└── requirements.txt   # Django>=5.0 — nothing else
```

## Design notes

- **Why no DRF?** Deliberate: the goal is showing control over the HTTP layer — status codes,
  error contracts and permission scoping, without serializer magic.
- **Token auth + csrf_exempt**: the API is cookie-free, so CSRF does not apply. The pattern is
  documented in the code and must not be reused for cookie-session views.
- **Ownership everywhere**: every query filters by `owner`; foreign IDs are validated against
  the requesting user, which the tests prove with cross-user attempts.
- **Nullable due dates sink to the end** when ordering by due date (`nulls_last`).

## Roadmap

- [ ] Dockerfile + docker-compose
- [ ] OpenAPI schema + interactive docs
- [ ] Rate limiting (the pattern from sabzlearn-fullstack)
- [ ] Webhook notifications on status change

## License

[MIT](LICENSE) — free to use, learn from and build upon.

---

## مستندات فارسی

- **چی هست؟** یک API جیسون کامل برای مدیریت تسک و پروژه — نوشته‌شده روی جنگوی خام بدون DRF تا کنترل کامل روی کدهای وضعیت، خطاها و مجوزها نشان داده شود.
- **امکانات:** احراز هویت توکن، CRUD پروژه و تسک با جداسازی کامل مالکیت، فیلتر و جست‌وجو و مرتب‌سازی، صفحه‌بندی، آمار، تگ‌ها.
- **اجرا:** `pip install -r requirements.txt` سپس `python manage.py migrate && python manage.py runserver`.
- **تست:** `python manage.py test` — ۲۱ تست که همه‌ی مسیرها از جمله مجوز بین کاربران را پوشش می‌دهند.
- **مجوز:** MIT.

---

<div align="center">

**pixel24-0** — Full-Stack Developer (Python · Django · JavaScript)

[![Email](https://img.shields.io/badge/email-syx4000.s%40gmail.com-EA4335?logo=gmail&logoColor=white)](mailto:syx4000.s@gmail.com)
[![GitHub](https://img.shields.io/badge/GitHub-pixel24--0-181717?logo=github&logoColor=white)](https://github.com/pixel24-0)

</div>
