"""
TaskFlow API test-suite — talks to the API exactly like a real client.

Run: python manage.py test
"""

from datetime import date, timedelta

from django.test import TestCase

from tasks.models import Project, Task


class BaseCase(TestCase):
    """Shared helpers — register two users and keep their tokens."""

    def setUp(self):
        self.alice_token = self._register("alice", "pass1234")
        self.bob_token = self._register("bob", "pass5678")

    def _register(self, username, password):
        res = self.client.post(
            "/api/auth/register/",
            data=f'{{"username": "{username}", "password": "{password}"}}',
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 201, res.content)
        return res.json()["token"]

    def _auth(self, token):
        return {"HTTP_AUTHORIZATION": f"Token {token}"}

    def _post(self, path, body, token):
        import json

        return self.client.post(path, data=json.dumps(body), content_type="application/json", **self._auth(token))

    def _patch(self, path, body, token):
        import json

        return self.client.patch(path, data=json.dumps(body), content_type="application/json", **self._auth(token))


class AuthTests(BaseCase):
    def test_register_login_me_logout(self):
        res = self.client.post(
            "/api/auth/login/",
            data='{"username": "alice", "password": "pass1234"}',
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        token = res.json()["token"]

        res = self.client.get("/api/auth/me/", **self._auth(token))
        self.assertEqual(res.json()["user"]["username"], "alice")

        res = self.client.post("/api/auth/logout/", **self._auth(token))
        self.assertTrue(res.json()["ok"])
        res = self.client.get("/api/auth/me/", **self._auth(token))
        self.assertEqual(res.status_code, 401)  # token deleted

    def test_duplicate_username_conflict(self):
        res = self._post("/api/auth/register/", {"username": "alice", "password": "whatever1"}, self.alice_token)
        self.assertEqual(res.status_code, 409)

    def test_weak_credentials_rejected(self):
        res = self._post("/api/auth/register/", {"username": "x!", "password": "123"}, self.alice_token)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(len(res.json()["errors"]), 2)

    def test_wrong_password_401(self):
        res = self.client.post(
            "/api/auth/login/", data='{"username": "alice", "password": "nope-nope"}', content_type="application/json"
        )
        self.assertEqual(res.status_code, 401)

    def test_protected_endpoints_require_token(self):
        for path in ["/api/tasks/", "/api/projects/", "/api/stats/", "/api/auth/me/"]:
            self.assertEqual(self.client.get(path).status_code, 401, path)

    def test_bad_token_401(self):
        res = self.client.get("/api/tasks/", **self._auth("deadbeef" * 5))
        self.assertEqual(res.status_code, 401)


class ProjectTests(BaseCase):
    def test_project_crud_and_isolation(self):
        res = self._post("/api/projects/", {"name": "Website", "description": "v2 rewrite"}, self.alice_token)
        self.assertEqual(res.status_code, 201)
        project_id = res.json()["project"]["id"]

        # bob cannot see or patch alice's project
        self.assertEqual(self.client.get(f"/api/projects/{project_id}/", **self._auth(self.bob_token)).status_code, 404)
        res = self._patch(f"/api/projects/{project_id}/", {"name": "Hacked"}, self.bob_token)
        self.assertEqual(res.status_code, 404)

        res = self._patch(f"/api/projects/{project_id}/", {"name": "Website v2"}, self.alice_token)
        self.assertEqual(res.json()["project"]["name"], "Website v2")

        res = self.client.get("/api/projects/", **self._auth(self.alice_token))
        self.assertEqual(res.json()["count"], 1)

        res = self.client.delete(f"/api/projects/{project_id}/", **self._auth(self.alice_token))
        self.assertTrue(res.json()["ok"])
        self.assertFalse(Project.objects.exists())

    def test_empty_name_rejected(self):
        res = self._post("/api/projects/", {"name": "   "}, self.alice_token)
        self.assertEqual(res.status_code, 400)


class TaskTests(BaseCase):
    def _make_task(self, **overrides):
        body = {"title": "Write docs", "priority": "high", "tags": ["docs", "v1"]}
        body.update(overrides)
        return self._post("/api/tasks/", body, self.alice_token)

    def test_create_and_read(self):
        res = self._make_task()
        self.assertEqual(res.status_code, 201)
        task = res.json()["task"]
        self.assertEqual(task["status"], "todo")
        self.assertEqual(sorted(task["tags"]), ["docs", "v1"])

        res = self.client.get(f"/api/tasks/{task['id']}/", **self._auth(self.alice_token))
        self.assertEqual(res.json()["task"]["title"], "Write docs")

    def test_validation_errors(self):
        res = self._post("/api/tasks/", {"title": "", "status": "nope", "priority": "ultra"}, self.alice_token)
        self.assertEqual(res.status_code, 400)
        errors = res.json()["errors"]
        self.assertEqual(len(errors), 3)

        res = self._post("/api/tasks/", {"title": "ok", "due_date": "31-12-2026"}, self.alice_token)
        self.assertIn("due_date", res.json()["errors"][0])

    def test_update_flow(self):
        task_id = self._make_task().json()["task"]["id"]
        res = self._patch(f"/api/tasks/{task_id}/", {"status": "done", "priority": "low"}, self.alice_token)
        self.assertEqual(res.json()["task"]["status"], "done")
        self.assertEqual(res.json()["task"]["priority"], "low")

        # invalid status stays 400 and value unchanged
        res = self._patch(f"/api/tasks/{task_id}/", {"status": "weird"}, self.alice_token)
        self.assertEqual(res.status_code, 400)

    def test_delete_and_404(self):
        task_id = self._make_task().json()["task"]["id"]
        self.client.delete(f"/api/tasks/{task_id}/", **self._auth(self.alice_token))
        res = self.client.get(f"/api/tasks/{task_id}/", **self._auth(self.alice_token))
        self.assertEqual(res.status_code, 404)

    def test_ownership_isolation(self):
        task_id = self._make_task().json()["task"]["id"]
        # bob cannot read / patch / delete alice's task
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}/", **self._auth(self.bob_token)).status_code, 404)
        res = self._patch(f"/api/tasks/{task_id}/", {"title": "stolen"}, self.bob_token)
        self.assertEqual(res.status_code, 404)
        res = self.client.delete(f"/api/tasks/{task_id}/", **self._auth(self.bob_token))
        self.assertEqual(res.status_code, 404)
        # and bob's list is empty
        res = self.client.get("/api/tasks/", **self._auth(self.bob_token))
        self.assertEqual(res.json()["total"], 0)

    def test_tag_endpoints(self):
        task_id = self._make_task().json()["task"]["id"]
        res = self._post(f"/api/tasks/{task_id}/tags/", {"name": "urgent"}, self.alice_token)
        self.assertIn("urgent", res.json()["task"]["tags"])

        res = self.client.delete(f"/api/tasks/{task_id}/tags/urgent/", **self._auth(self.alice_token))
        self.assertNotIn("urgent", res.json()["task"]["tags"])

        res = self.client.get(f"/api/tasks/{task_id}/tags/", **self._auth(self.alice_token))
        self.assertEqual(res.status_code, 405)  # GET not allowed on the tag route

    def test_project_link_and_orphan_cleanup(self):
        project_id = self._post("/api/projects/", {"name": "P"}, self.alice_token).json()["project"]["id"]
        task_id = self._make_task(project_id=project_id).json()["task"]["id"]
        res = self.client.get(f"/api/tasks/{task_id}/", **self._auth(self.alice_token))
        self.assertEqual(res.json()["task"]["project"]["name"], "P")

        # deleting the project keeps the task but nulls the link (SET_NULL)
        self.client.delete(f"/api/projects/{project_id}/", **self._auth(self.alice_token))
        res = self.client.get(f"/api/tasks/{task_id}/", **self._auth(self.alice_token))
        self.assertIsNone(res.json()["task"]["project"])

    def test_unknown_project_rejected(self):
        res = self._make_task(project_id=9999)
        self.assertEqual(res.status_code, 400)
        self.assertIn("project_id", res.json()["errors"][0])


class FilterPaginationStatsTests(BaseCase):
    def _seed(self):
        """3 tasks for alice with mixed attributes + 1 for bob."""
        today = date.today()
        self._post("/api/projects/", {"name": "Infra"}, self.alice_token)
        pid = self.client.get("/api/projects/", **self._auth(self.alice_token)).json()["projects"][0]["id"]

        self._post("/api/tasks/", {"title": "old bug", "status": "doing", "priority": "high",
                                   "due_date": (today - timedelta(days=2)).isoformat()}, self.alice_token)
        self._post("/api/tasks/", {"title": "feature x", "status": "todo", "project_id": pid,
                                   "due_date": (today + timedelta(days=3)).isoformat()}, self.alice_token)
        self._post("/api/tasks/", {"title": "write tests", "status": "done", "tags": ["qa"]}, self.alice_token)
        self._post("/api/tasks/", {"title": "bob thing", "status": "todo"}, self.bob_token)

    def test_filters(self):
        self._seed()
        get = lambda q: self.client.get(f"/api/tasks/{q}", **self._auth(self.alice_token)).json()

        self.assertEqual(get("?status=done")["total"], 1)
        self.assertEqual(get("?priority=high")["total"], 1)
        self.assertEqual(get("?q=bug")["total"], 1)
        self.assertEqual(get("?tag=qa")["total"], 1)
        self.assertEqual(get("?overdue=1")["total"], 1)  # doing+past-due only

        project_id = get("?q=feature")["tasks"][0]["project"]["id"]
        self.assertEqual(get(f"?project={project_id}")["total"], 1)

        # combined filters — done tasks are medium priority, so nothing matches
        self.assertEqual(get("?status=done&priority=high")["total"], 0)

    def test_ordering_and_pagination(self):
        self._seed()
        get = lambda q: self.client.get(f"/api/tasks/{q}", **self._auth(self.alice_token)).json()

        data = get("?order=due&limit=2")
        self.assertEqual(data["count"], 2)
        self.assertEqual(data["total"], 3)
        due_dates = [t["due_date"] for t in data["tasks"]]
        self.assertEqual(due_dates, sorted(d for d in due_dates if d))

        page2 = get("?order=due&limit=2&offset=2")
        self.assertEqual(page2["count"], 1)

        res = self.client.get("/api/tasks/?limit=abc", **self._auth(self.alice_token))
        self.assertEqual(res.status_code, 400)

    def test_stats(self):
        self._seed()
        data = self.client.get("/api/stats/", **self._auth(self.alice_token)).json()["stats"]
        self.assertEqual(data["total"], 3)
        self.assertEqual(data["by_status"], {"todo": 1, "doing": 1, "done": 1})
        self.assertEqual(data["by_priority"]["high"], 1)
        self.assertEqual(data["overdue"], 1)
        self.assertEqual(data["projects"], 1)

    def test_invalid_json_body(self):
        res = self.client.post("/api/tasks/", data="not-json{", content_type="application/json",
                               **self._auth(self.alice_token))
        self.assertEqual(res.status_code, 400)

    def test_method_not_allowed(self):
        res = self.client.put("/api/tasks/", **self._auth(self.alice_token))
        self.assertEqual(res.status_code, 405)
