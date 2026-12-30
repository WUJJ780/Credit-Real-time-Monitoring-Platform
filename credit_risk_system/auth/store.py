"""SQLite 会话库。每次操作独立连接，写事务先取锁再检查，跨线程也只可轮换一次。"""

import hashlib
import logging
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore
from uuid import uuid4

import jwt
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

from credit_risk_system.config.settings import settings
from .policy import PERMISSIONS, Principal

logger = logging.getLogger(__name__)
ISSUER = "credit-risk-workbench"
AUDIENCE = "credit-risk-api"
ACCESS_TTL = 10 * 60
IDLE_TTL = 7 * 86400
MAX_TTL = 30 * 86400
USERNAME = r"^[a-zA-Z0-9_][a-zA-Z0-9_.-]{2,63}$"
HASHER = PasswordHasher(type=Type.ID, time_cost=3, memory_cost=65536, parallelism=2)
# 限制同时运行的 Argon2 数量，避免每个并发请求都占用 64 MiB 内存。
_HASH_SLOTS = BoundedSemaphore(4)
_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL, role TEXT NOT NULL, active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS sessions (
    sid TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id),
    created INTEGER NOT NULL, expires INTEGER NOT NULL, revoked INTEGER
);
CREATE INDEX IF NOT EXISTS user_sessions ON sessions(user_id);
CREATE TABLE IF NOT EXISTS refresh_tokens (
    digest BLOB PRIMARY KEY, sid TEXT NOT NULL REFERENCES sessions(sid) ON DELETE CASCADE,
    used INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS session_tokens ON refresh_tokens(sid);
CREATE TABLE IF NOT EXISTS attempts (
    nonce TEXT PRIMARY KEY, username TEXT NOT NULL, source TEXT NOT NULL, ts INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS attempts_time ON attempts(ts);
CREATE TABLE IF NOT EXISTS owners (
    application_id TEXT PRIMARY KEY COLLATE NOCASE, user_id TEXT NOT NULL REFERENCES users(id)
);
"""


class Denied(Exception):
    """无效凭据或已失效的会话。"""


class Throttled(Exception):
    pass


class Conflict(Exception):
    pass


def _digest(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _verify(encoded: str, password: str) -> bool:
    try:
        with _HASH_SLOTS:
            return HASHER.verify(encoded, password)
    except VerificationError:
        return False


def _password_hash(password: str) -> str:
    if not 12 <= len(password) <= 128 or not password.strip():
        raise ValueError("密码长度需为 12～128 位且不能全为空白")
    with _HASH_SLOTS:
        return HASHER.hash(password)


def auth_directory() -> Path:
    return Path(os.getenv("AUTH_DIR") or settings.DATA_DIR / "auth").resolve()


def _write_new_key(path: Path):
    key = Ed25519PrivateKey.generate().private_bytes(
        Encoding.Raw, PrivateFormat.Raw, NoEncryption()
    )
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as out:
        out.write(key)


def initialize(directory: Path) -> None:
    """仅由初始化命令创建密钥。绝不覆盖已有密钥。"""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (directory / "auth.sqlite3").exists():
        raise FileExistsError("发现已有账号库，请恢复相应密钥")
    _write_new_key(directory / "signing.key")


class AuthStore:
    def __init__(self, directory: Path):
        self.path = directory / "auth.sqlite3"
        try:
            self.key = Ed25519PrivateKey.from_private_bytes(
                (directory / "signing.key").read_bytes()
            )
        except FileNotFoundError as exc:
            raise RuntimeError("请先运行 python -m credit_risk_system.auth init admin") from exc
        self.public_key = self.key.public_key()
        self.dummy = HASHER.hash(secrets.token_urlsafe(32))
        with self.db() as db:
            db.executescript(_SCHEMA)

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                if write:
                    db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    def rotate_key_offline(self):
        """停服维护。先撤销全部会话，再替换文件。下次启动加载新密钥。"""
        pending = self.path.parent / "signing.key.new"
        _write_new_key(pending)
        try:
            with self.db(write=True) as db:
                db.execute("DELETE FROM sessions")
            os.replace(pending, self.path.parent / "signing.key")
        finally:
            pending.unlink(missing_ok=True)
        logger.info("已离线轮换签名密钥并撤销所有会话")

    def create_user(
        self, username: str, password: str, role: str, *, actor: Principal | None = None
    ) -> str:
        if not re.fullmatch(USERNAME, username) or role not in PERMISSIONS:
            raise ValueError("用户名或角色不合法")
        encoded = _password_hash(password)
        uid = uuid4().hex
        with self.db(write=True) as db:
            if actor is not None:
                self._admin(db, actor)
            try:
                db.execute(
                    "INSERT INTO users(id,username,password_hash,role) VALUES(?,?,?,?)",
                    (uid, username.lower(), encoded, role),
                )
            except sqlite3.IntegrityError as exc:
                raise Conflict("账号已存在") from exc
        logger.info(
            "创建账号 actor=%s uid=%s role=%s", actor.user_id if actor else "cli", uid, role
        )
        return uid

    def users(self) -> list:
        with self.db() as db:
            return [
                dict(row)
                for row in db.execute("SELECT id,username,role,active FROM users ORDER BY username")
            ]

    def update_user(self, actor: Principal, uid: str, role: str | None, active: bool | None):
        if uid == actor.user_id or (role is not None and role not in PERMISSIONS):
            raise Conflict("禁止修改自身权限或设置无效角色")
        with self.db(write=True) as db:
            self._admin(db, actor)
            result = db.execute(
                "UPDATE users SET role=COALESCE(?,role), active=COALESCE(?,active) WHERE id=?",
                (role, active, uid),
            )
            if not result.rowcount:
                raise LookupError
            db.execute("UPDATE sessions SET revoked=? WHERE user_id=?", (int(time.time()), uid))
        logger.info(
            "更新账号并撤销会话 actor=%s uid=%s role=%s active=%s", actor.user_id, uid, role, active
        )

    def change_password(self, user: Principal, old: str, new: str, source: str):
        nonce = self._attempt(user.username, source)
        with self.db() as db:
            row = db.execute(
                "SELECT password_hash FROM users WHERE id=?", (user.user_id,)
            ).fetchone()
        if not row or not _verify(row[0], old):
            raise Denied
        with self.db(write=True) as db:
            db.execute("DELETE FROM attempts WHERE nonce=?", (nonce,))
        if old == new:
            raise ValueError("新旧密码不能相同")
        encoded = _password_hash(new)
        with self.db(write=True) as db:
            if self._principal(db, user.sid, int(time.time())) != user:
                raise Denied
            db.execute("UPDATE users SET password_hash=? WHERE id=?", (encoded, user.user_id))
            db.execute(
                "UPDATE sessions SET revoked=? WHERE user_id=?", (int(time.time()), user.user_id)
            )
        logger.info("修改密码并撤销会话 uid=%s", user.user_id)

    def _attempt(self, username: str, source: str):
        now = int(time.time())
        nonce = uuid4().hex
        # 在耗时密码校验前占用尝试额度，避免并发请求穿透限制。
        with self.db(write=True) as db:
            db.execute("DELETE FROM attempts WHERE ts<=?", (now - 300,))
            if (
                db.execute(
                    "SELECT count(*) FROM attempts WHERE username=?", (username,)
                ).fetchone()[0]
                >= 5
                or db.execute("SELECT count(*) FROM attempts WHERE source=?", (source,)).fetchone()[
                    0
                ]
                >= 25
            ):
                raise Throttled
            db.execute("INSERT INTO attempts VALUES(?,?,?,?)", (nonce, username, source, now))
        return nonce

    def login(self, username: str, password: str, source: str):
        username = username.lower()
        nonce = self._attempt(username, source)
        with self.db() as db:
            row = db.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
        if (
            not _verify(row["password_hash"] if row else self.dummy, password)
            or not row
            or not row["active"]
        ):
            logger.warning("登录失败 source=%s", source)
            raise Denied
        with self.db(write=True) as db:
            # 哈希校验期间密码/角色/状态可能已更改。
            current = db.execute("SELECT * FROM users WHERE id=?", (row["id"],)).fetchone()
            if current != row:
                raise Denied
            now = int(time.time())
            db.execute("DELETE FROM attempts WHERE nonce=?", (nonce,))
            db.execute("DELETE FROM sessions WHERE expires<=? OR revoked IS NOT NULL", (now,))
            user = Principal(row["id"], username, row["role"], uuid4().hex)
            db.execute(
                "INSERT INTO sessions(sid,user_id,created,expires) VALUES(?,?,?,?)",
                (user.sid, user.user_id, now, now + IDLE_TTL),
            )
            tokens = self._issue(db, user, now, now + IDLE_TTL)
        logger.info("登录成功 uid=%s", user.user_id)
        return tokens

    def _issue(self, db, user, now, expires):
        refresh = secrets.token_urlsafe(48)
        db.execute(
            "INSERT INTO refresh_tokens(digest,sid) VALUES(?,?)", (_digest(refresh), user.sid)
        )
        end = min(now + ACCESS_TTL, expires)
        access = jwt.encode(
            {
                "iss": ISSUER,
                "aud": AUDIENCE,
                "sub": user.user_id,
                "sid": user.sid,
                "jti": uuid4().hex,
                "iat": now,
                "nbf": now,
                "exp": end,
                "token_use": "access",
            },
            self.key,
            algorithm="EdDSA",
            headers={"typ": "at+jwt"},
        )
        return (
            {
                "access_token": access,
                "token_type": "Bearer",
                "expires_in": end - now,
                "user": user.public(),
            },
            refresh,
            expires - now,
        )

    def refresh(self, token: str, expected_sid: str | None = None):
        if len(token) != 64:
            raise Denied
        digest = _digest(token)
        with self.db(write=True) as db:
            now = int(time.time())
            row = db.execute(
                "SELECT sid,used,created FROM refresh_tokens JOIN sessions USING(sid) "
                "WHERE digest=?",
                (digest,),
            ).fetchone()
            if not row:
                raise Denied
            sid = row["sid"]
            user = self._principal(db, sid, now)
            if not row["used"]:
                if expected_sid is not None and expected_sid != sid:
                    raise Denied
                end = min(now + IDLE_TTL, row["created"] + MAX_TTL)
                if end <= now:
                    raise Denied
                db.execute("UPDATE refresh_tokens SET used=1 WHERE digest=?", (digest,))
                db.execute("UPDATE sessions SET expires=? WHERE sid=?", (end, sid))
                return self._issue(db, user, now, end)
            # 先提交整条会话的撤销，再在事务外抛异常，防止撤销回滚。
            db.execute("UPDATE sessions SET revoked=? WHERE sid=?", (now, sid))
        logger.warning("刷新凭据重复使用，撤销该登录会话 uid=%s", user.user_id)
        raise Denied

    @staticmethod
    def _principal(db, sid, now) -> Principal:
        row = db.execute(
            "SELECT u.id, u.username, u.role FROM sessions s JOIN users u ON u.id=s.user_id "
            "WHERE s.sid=? AND s.revoked IS NULL AND s.expires>? AND s.created>? AND u.active=1",
            (sid, now, now - MAX_TTL),
        ).fetchone()
        if not row or row["role"] not in PERMISSIONS:
            raise Denied
        return Principal(row["id"], row["username"], row["role"], sid)

    def _admin(self, db, actor):
        if self._principal(db, actor.sid, int(time.time())) != actor or not actor.can("users"):
            raise Denied

    def authenticate(self, access: str) -> Principal:
        if len(access) > 4096:
            raise Denied
        try:
            data = jwt.decode_complete(
                access,
                self.public_key,
                algorithms=["EdDSA"],
                issuer=ISSUER,
                audience=AUDIENCE,
                options={"require": ["exp", "iat", "nbf", "sub", "sid", "jti", "token_use"]},
            )
        except (jwt.InvalidTokenError, TypeError, ValueError) as exc:
            raise Denied from exc
        claims = data["payload"]
        if (
            data["header"].get("typ") != "at+jwt"
            or claims["token_use"] != "access"
            or not isinstance(claims["sid"], str)
        ):
            raise Denied
        with self.db() as db:
            user = self._principal(db, claims["sid"], int(time.time()))
        if user.user_id != claims["sub"]:
            raise Denied
        return user

    def sessions(self, user: Principal) -> list:
        with self.db() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT sid,created,expires FROM sessions WHERE user_id=? AND revoked IS NULL "
                    "AND expires>? ORDER BY created DESC",
                    (user.user_id, int(time.time())),
                )
            ]

    def revoke(self, user: Principal, sid: str | None):
        with self.db(write=True) as db:
            result = db.execute(
                "UPDATE sessions SET revoked=? WHERE user_id=? AND (? IS NULL OR sid=?)",
                (int(time.time()), user.user_id, sid, sid),
            )
            if not result.rowcount:
                raise LookupError
        logger.info("注销 uid=%s all=%s", user.user_id, sid is None)

    def reserve(self, user: Principal, ids: list[str]):
        """持久绑定单号，进程重启或流水线淘汰记录后仍不能转移至其他用户。"""
        with self.db(write=True) as db:
            if self._principal(db, user.sid, int(time.time())) != user or not user.can("submit"):
                raise Denied
            for app_id in ids:
                db.execute("INSERT OR IGNORE INTO owners VALUES(?,?)", (app_id, user.user_id))
                owner = db.execute(
                    "SELECT user_id FROM owners WHERE application_id=?", (app_id,)
                ).fetchone()
                if owner[0] != user.user_id:
                    raise Conflict("申请单号不可用，请更换单号")
