"""离线集成回归。每次使用临时密钥、数据库和内存风控流水线。"""

import os
import secrets
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

import server
from credit_risk_system.agents.rag_agent import RAGAgent
from credit_risk_system.auth.api import COOKIE, ROOT
from credit_risk_system.auth.store import AuthStore, Conflict, Denied, MAX_TTL, initialize
from credit_risk_system.config.settings import settings
from credit_risk_system.core.async_pipeline import AsyncRiskPipeline
from main import build_demo_cases

URL = "https://test.local"
APPS = "/api/v1/applications"
CHAT = "/api/v1/chat"
REFRESH = {"X-Credit-Refresh": "1"}


def bearer(payload):
    return {"Authorization": "Bearer " + payload["access_token"]}


class AuthTests(unittest.TestCase):
    directory: Path
    password: str
    template: bytes

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.directory = Path(temp.name)
        cls.password = secrets.token_urlsafe(20)
        initialize(cls.directory)
        db = AuthStore(cls.directory)
        for name, role in [
            ("alice", "applicant"),
            ("bob", "applicant"),
            ("staff", "analyst"),
            ("audit", "auditor"),
            ("admin", "admin"),
        ]:
            db.create_user(name, cls.password, role)
        cls.template = db.path.read_bytes()

    def setUp(self):
        (self.directory / "auth.sqlite3").write_bytes(self.template)
        overrides: dict[str, Any] = {k: False for k in dir(settings) if k.endswith("_ENABLED")}
        overrides.update(
            LLM_API_KEY="",
            BAIDU_OCR_API_KEY="",
            BAILIAN_API_KEY="",
            DATA_DIR=self.directory,
            OUTPUT_DIR=self.directory,
        )
        pipe = AsyncRiskPipeline()
        for item in (
            patch.dict(os.environ, AUTH_DIR=str(self.directory)),
            patch.multiple(settings, **overrides),
            patch.multiple(server, pipeline=pipe, rag_agent=RAGAgent(pipe)),
        ):
            item.start()
            self.addCleanup(item.stop)
        ctx = TestClient(server.app, base_url=URL)
        self.client = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        self.db = server.app.state.auth

    def login(self, name="alice"):
        response = self.client.post(
            ROOT + "/login", json={"username": name, "password": self.password}
        )
        self.assertEqual(response.status_code, 200, response.status_code)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("refresh_token", response.json())
        for attr in ("HttpOnly", "SameSite=strict", "Secure", "Path=" + ROOT):
            self.assertIn(attr, response.headers["set-cookie"])
        return response.json()

    def assert_access(self, payload, status):
        response = self.client.get(ROOT + "/me", headers=bearer(payload))
        self.assertEqual(response.status_code, status)

    def test_protected_routes_and_public_health(self):
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        for method, url in [
            ("POST", APPS),
            ("POST", APPS + "/batch"),
            ("GET", APPS),
            ("GET", APPS + "/TEST001"),
            ("GET", APPS + "/TEST001/events"),
            ("POST", APPS + "/TEST001/supplement"),
            ("POST", "/api/v1/demo"),
            ("GET", "/api/v1/stats"),
            ("POST", CHAT),
            ("GET", CHAT + "/history/one"),
            ("GET", ROOT + "/users"),
            ("GET", ROOT + "/sessions"),
            ("GET", ROOT + "/me"),
            ("POST", ROOT + "/logout"),
            ("POST", ROOT + "/change-password"),
        ]:
            with self.subTest(url=url, method=method):
                response = self.client.request(method, url)
                self.assertEqual(response.status_code, 401)
                self.assertEqual(response.headers["www-authenticate"], "Bearer")

    def test_password_safety_and_login_throttle(self):
        bad = {"username": "alice", "password": "temporary-wrong-password"}
        for _ in range(5):
            self.assertEqual(self.client.post(ROOT + "/login", json=bad).status_code, 401)
        self.assertEqual(self.client.post(ROOT + "/login", json=bad).status_code, 429)
        invalid = self.client.post(ROOT + "/login", json={**bad, "role": "admin"})
        self.assertEqual(invalid.status_code, 422)
        self.assertNotIn(bad["password"], invalid.text)
        self.login("bob")
        with self.db.db() as db:
            self.assertTrue(
                db.execute("SELECT password_hash FROM users").fetchone()[0].startswith("$argon2id$")
            )
        contents = self.db.path.read_bytes()
        self.assertNotIn(self.password.encode(), contents)
        self.assertNotIn(self.client.cookies[COOKIE].encode(), contents)

    def test_cookie_is_not_bearer_and_refresh_checks_origin(self):
        payload = self.login()
        self.assertEqual(self.client.get(APPS).status_code, 401)
        self.assertEqual(self.client.post(ROOT + "/refresh").status_code, 403)
        for headers, code in [
            ({**REFRESH, "Origin": "https://external.invalid"}, 403),
            ({**REFRESH, "X-Credit-Session": "another-session"}, 401),
        ]:
            self.assertEqual(self.client.post(ROOT + "/refresh", headers=headers).status_code, code)
        self.assertEqual(self.client.post(ROOT + "/refresh", headers=REFRESH).status_code, 200)
        self.assert_access(payload, 200)

    def test_rotation_reuse_revokes_only_one_session(self):
        other = self.login()
        initial = self.login()
        used = self.client.cookies[COOKIE]
        refreshed = self.client.post(ROOT + "/refresh", headers=REFRESH)
        self.assertEqual(refreshed.status_code, 200)
        self.assertNotEqual(self.client.cookies[COOKIE], used)
        self.assert_access(refreshed.json(), 200)
        with self.assertRaises(Denied):
            self.db.refresh(used)
        self.assert_access(initial, 401)
        self.assert_access(refreshed.json(), 401)
        self.assertEqual(self.client.post(ROOT + "/refresh", headers=REFRESH).status_code, 401)
        self.assert_access(other, 200)

    def test_concurrent_rotation_is_atomic(self):
        self.login()
        cookie = self.client.cookies[COOKIE]

        def rotate(_):
            try:
                return self.db.refresh(cookie)[0]
            except Denied:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            successful = [x for x in pool.map(rotate, range(2)) if x]
        self.assertEqual(len(successful), 1)
        self.assert_access(successful[0], 401)

    def test_expired_access_idle_and_absolute_lifetime(self):
        with patch("credit_risk_system.auth.store.ACCESS_TTL", 0):
            expired = self.login()
        self.assert_access(expired, 401)
        fresh = self.client.post(ROOT + "/refresh", headers=REFRESH).json()
        self.assert_access(fresh, 200)
        with self.db.db(write=True) as db:
            db.execute("UPDATE sessions SET expires=0")
        self.assert_access(fresh, 401)
        self.assertEqual(self.client.post(ROOT + "/refresh", headers=REFRESH).status_code, 401)
        self.login()
        with self.db.db(write=True) as db:
            db.execute("UPDATE sessions SET created=?", (int(time.time()) - MAX_TTL + 60,))
        limited = self.client.post(ROOT + "/refresh", headers=REFRESH).json()
        self.assertLessEqual(limited["expires_in"], 60)
        self.assertGreater(limited["expires_in"], 0)

    def test_restart_keeps_identity_and_revocation(self):
        payload = self.login()
        new = AuthStore(self.directory)
        user = new.authenticate(payload["access_token"])
        new.revoke(user, user.sid)
        self.assert_access(payload, 401)
        self.assertEqual(self.client.post(ROOT + "/refresh", headers=REFRESH).status_code, 401)
        with self.assertRaises(FileExistsError):
            initialize(self.directory)

    def test_targeted_logout_and_logout_all(self):
        first, second, other = self.login(), self.login(), self.login("bob")
        path = ROOT + "/sessions/" + first["user"]["session_id"]
        self.assertEqual(self.client.delete(path, headers=bearer(other)).status_code, 404)
        self.assertEqual(len(self.client.get(ROOT + "/sessions", headers=bearer(second)).json()), 2)
        self.assertEqual(self.client.delete(path, headers=bearer(second)).status_code, 200)
        self.assert_access(first, 401)
        self.assert_access(second, 200)
        third = self.login()
        self.assertEqual(
            self.client.post(ROOT + "/logout-all", headers=bearer(third)).status_code, 200
        )
        self.assertNotIn(COOKIE, self.client.cookies)
        self.assert_access(second, 401)
        self.assert_access(third, 401)
        self.assert_access(other, 200)

    def test_single_logout(self):
        first, second = self.login(), self.login()
        self.assertEqual(
            self.client.post(ROOT + "/logout", headers=bearer(second)).status_code, 200
        )
        self.assertNotIn(COOKIE, self.client.cookies)
        self.assert_access(first, 200)
        self.assert_access(second, 401)

    def test_password_revokes_sessions(self):
        first, second = self.login(), self.login()
        new = secrets.token_urlsafe(24)
        change = ROOT + "/change-password"
        body = {"old_password": self.password, "new_password": new}
        self.assertEqual(
            self.client.post(
                change, json={**body, "old_password": "wrong"}, headers=bearer(first)
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(change, json=body, headers=bearer(second)).status_code, 200
        )
        self.assert_access(first, 401)
        self.assert_access(second, 401)
        for password, status in [(self.password, 401), (new, 200)]:
            self.assertEqual(
                self.client.post(
                    ROOT + "/login", json={"username": "alice", "password": password}
                ).status_code,
                status,
            )

    def test_admin_role_change_and_disable(self):
        admin, alice = self.login("admin"), self.login()
        users = ROOT + "/users"
        headers = bearer(admin)
        body = {"username": "newuser", "password": self.password}
        self.assertEqual(self.client.post(users, headers=bearer(alice), json=body).status_code, 403)
        self.assertEqual(self.client.post(users, headers=headers, json=body).status_code, 201)
        self.assertEqual(self.client.post(users, headers=headers, json=body).status_code, 409)
        self.assertNotIn("password", self.client.get(users, headers=headers).text)
        self.assertEqual(
            self.client.patch(
                users + "/" + admin["user"]["id"], headers=headers, json={"active": False}
            ).status_code,
            409,
        )
        url = users + "/" + alice["user"]["id"]
        self.assertEqual(
            self.client.patch(url, headers=headers, json={"role": "analyst"}).status_code, 200
        )
        self.assert_access(alice, 401)
        self.assertEqual(self.client.post(ROOT + "/refresh", headers=REFRESH).status_code, 401)
        staff = self.login()
        self.assertEqual(staff["user"]["role"], "analyst")
        self.assertEqual(
            self.client.patch(url, headers=headers, json={"active": False}).status_code, 200
        )
        self.assert_access(staff, 401)
        self.assertEqual(
            self.client.post(
                ROOT + "/login", json={"username": "alice", "password": self.password}
            ).status_code,
            401,
        )

    def test_roles(self):
        alice, staff, audit = [bearer(self.login(name)) for name in ("alice", "staff", "audit")]
        for h in (alice, audit):
            self.assertEqual(self.client.post(APPS + "/batch", headers=h, json=[]).status_code, 403)
            self.assertEqual(self.client.post("/api/v1/demo", headers=h).status_code, 403)
        self.assertEqual(self.client.post(APPS, headers=audit).status_code, 403)
        self.assertEqual(self.client.post(CHAT, headers=audit).status_code, 403)
        self.assertEqual(self.client.get("/api/v1/stats", headers=alice).status_code, 403)
        for h in (staff, audit):
            self.assertEqual(self.client.get("/api/v1/stats", headers=h).status_code, 200)
            self.assertEqual(self.client.get(ROOT + "/users", headers=h).status_code, 403)

    def test_scoped_application_history_events_and_supplement(self):
        alice, bob, audit = [bearer(self.login(name)) for name in ("alice", "bob", "audit")]
        data = build_demo_cases()["supplement"].model_dump(mode="json")
        data["application_id"] = "TEST1001"
        data["owner_id"] = "untrusted"
        item = APPS + "/TEST1001"
        self.assertEqual(self.client.post(APPS, headers=alice, json=data).status_code, 202)
        stream = self.client.get(item + "/events", headers=alice)
        self.assertIn("completed", stream.text)
        self.assertNotIn("fraud_score", stream.text)
        self.assertIn("fraud_score", self.client.get(item + "/events", headers=audit).text)
        self.assertNotIn("audit_events", self.client.get(item, headers=alice).json())
        self.assertIn("audit_events", self.client.get(item, headers=audit).json())
        self.assertEqual(self.client.post(APPS, headers=alice, json=data).status_code, 202)
        self.assertEqual(self.client.post(APPS, headers=bob, json=data).status_code, 409)
        for path in (item, item + "/events"):
            self.assertEqual(self.client.get(path, headers=bob).status_code, 404)
        self.assertEqual(
            self.client.post(item + "/supplement", headers=bob, json={"documents": []}).status_code,
            404,
        )
        self.assertEqual(self.client.get(APPS, headers=bob).json()["total"], 0)
        self.client.post(APPS, headers=bob, json={**data, "application_id": "TEST1002"})
        result = self.client.get(APPS + "?limit=1", headers=alice).json()
        self.assertEqual(result["total"], 1)
        self.assertEqual(result["applications"][0]["application_id"], "TEST1001")
        self.assertNotIn("fraud_tags", result["applications"][0]["final_decision"])
        self.assertEqual(self.client.get(APPS, headers=audit).json()["total"], 2)

        def chat(headers, message):
            return self.client.post(
                CHAT, headers=headers, json={"session_id": "shared", "message": message}
            ).json()["reply"]

        self.assertIn("收入证明", chat(alice, "补件 TEST1001"))
        self.assertEqual(
            self.client.get(CHAT + "/history/shared", headers=bob).json()["history"], []
        )
        self.assertIn("未找到", chat(bob, "查询进度 TEST1001"))
        self.assertIn("未找到", chat(bob, "补件 TEST1001"))
        self.assertIn("补件办理完成", chat(alice, "已上传收入证明"))
        self.assertEqual(
            self.client.post(
                item + "/supplement", headers=alice, json={"documents": []}
            ).status_code,
            409,
        )

    def test_batch_ownership_rollback(self):
        alice = bearer(self.login())
        staff = bearer(self.login("staff"))
        data = build_demo_cases()["normal"].model_dump(mode="json")
        data["application_id"] = "TEST2001"
        another = {**data, "application_id": "TEST2002"}
        self.assertEqual(self.client.post(APPS, headers=alice, json=data).status_code, 202)
        self.assertEqual(
            self.client.post(APPS + "/batch", headers=staff, json=[another, data]).status_code, 409
        )
        self.assertEqual(self.client.post(APPS, headers=alice, json=another).status_code, 202)
        self.assertEqual(self.client.get(APPS, headers=alice).json()["total"], 2)

    def test_reservation_survives_restart(self):
        alice = self.db.authenticate(self.login()["access_token"])
        bob = self.db.authenticate(self.login("bob")["access_token"])
        self.db.reserve(alice, ["HISTORY01"])
        reopened = AuthStore(self.directory)
        reopened.reserve(alice, ["HISTORY01"])
        with self.assertRaises(Conflict):
            reopened.reserve(bob, ["history01"])

    def test_demo_ids_are_independent_and_idempotent(self):
        path = "/api/v1/demo?cases=supplement"
        admin, staff = bearer(self.login("admin")), bearer(self.login("staff"))

        def demo(headers):
            response = self.client.post(path, headers=headers)
            self.assertEqual(response.status_code, 202)
            return response.json()["application_ids"][0]

        first = demo(admin)
        self.assertEqual(first, demo(admin))
        second = demo(staff)
        self.assertNotEqual(first, second)
        for headers, app_id in [(admin, first), (staff, second)]:
            self.assertIn(
                "completed", self.client.get(APPS + "/" + app_id + "/events", headers=headers).text
            )
            reply = self.client.post(
                CHAT, headers=headers, json={"session_id": "s1", "message": "补件 " + app_id}
            ).json()["reply"]
            self.assertIn("收入证明", reply)

    def test_stream_rechecks_revocation_before_next_event(self):
        import asyncio
        from fastapi.security import HTTPAuthorizationCredentials

        payload = self.login()
        token = payload["access_token"]
        user = self.db.authenticate(token)
        credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        application = build_demo_cases()["normal"]
        application.application_id = "STREAM123"

        async def run():
            await server.pipeline.submit(application, owner_id=user.user_id)
            await server.pipeline.wait(application.application_id, owner_id=user.user_id)
            stream = await server.stream_events(
                application.application_id, self.db, user, credentials
            )
            iterator = aiter(stream.body_iterator)
            self.assertIn("submitted", await anext(iterator))
            self.db.revoke(user, user.sid)
            with self.assertRaises(StopAsyncIteration):
                await anext(iterator)

        asyncio.run(run())

    def test_direct_supplement_preserves_owner(self):
        alice = bearer(self.login())
        data = build_demo_cases()["supplement"].model_dump(mode="json")
        data["application_id"] = "DIRECT101"
        path = APPS + "/DIRECT101"
        self.client.post(APPS, headers=alice, json=data)
        self.assertIn("SUPPLEMENT", self.client.get(path + "/events", headers=alice).text)
        docs = build_demo_cases()["normal"].model_dump(mode="json")["documents"]
        response = self.client.post(path + "/supplement", json={"documents": docs}, headers=alice)
        self.assertEqual(response.status_code, 202)
        self.assertIn("completed", self.client.get(path + "/events", headers=alice).text)
        self.assertEqual(self.client.get(path, headers=bearer(self.login("bob"))).status_code, 404)

    def test_offline_key_rotation(self):
        payload = self.login()
        previous = self.db.public_key.public_bytes_raw()
        self.db.rotate_key_offline()
        updated = AuthStore(self.directory)
        self.assertNotEqual(previous, updated.public_key.public_bytes_raw())
        with self.assertRaises(Denied):
            updated.authenticate(payload["access_token"])
        with self.assertRaises(Denied):
            updated.refresh(self.client.cookies[COOKIE])
        fresh = updated.login("alice", self.password, "local")[0]
        self.assertEqual(updated.authenticate(fresh["access_token"]).user_id, payload["user"]["id"])
