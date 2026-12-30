"""FastAPI 登录、令牌轮换、会话管理和账号管理。业务请求仅接受 Bearer。"""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .policy import Principal, Role
from .store import AuthStore, Conflict, Denied, Throttled, USERNAME

ROOT = "/api/v1/auth"
COOKIE = "credit_refresh"
COOKIE_PATH = ROOT + "/refresh"
router = APIRouter(prefix=ROOT, tags=["身份与会话"])
bearer = HTTPBearer(auto_error=False)


def store(request: Request) -> AuthStore:
    return request.app.state.auth


Database = Annotated[AuthStore, Depends(store)]


def current_user(db: Database, credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not credentials:
        raise Denied
    return db.authenticate(credentials.credentials)


def require(permission: str):
    def authorize(user: Principal = Depends(current_user)) -> Principal:
        if not user.can(permission):
            raise HTTPException(403, "没有该操作权限")
        return user

    return authorize


SignedIn = Annotated[Principal, Depends(current_user)]
Admin = Annotated[Principal, Depends(require("users"))]


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(pattern=USERNAME, max_length=64)
    password: SecretStr = Field(min_length=1, max_length=128)


class CreateUser(Login):
    password: SecretStr = Field(min_length=12, max_length=128)
    role: Role = "applicant"


class UserUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Role | None = None
    active: bool | None = None


class ChangePassword(BaseModel):
    model_config = ConfigDict(extra="forbid")
    old_password: SecretStr = Field(min_length=1, max_length=128)
    new_password: SecretStr = Field(min_length=12, max_length=128)


def _same_origin(request: Request):
    origin = request.headers.get("origin")
    if origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        raise HTTPException(403, "来源不匹配")
    if request.url.scheme != "https" and request.url.hostname not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        raise HTTPException(403, "请使用 HTTPS")


def _respond(request: Request, response: Response, tokens):
    payload, refresh, max_age = tokens
    response.set_cookie(
        COOKIE,
        refresh,
        max_age=max_age,
        path=COOKIE_PATH,
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="strict",
    )
    return payload


def _clear(response: Response):
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict")
    return {"ok": True}


@router.post("/login", dependencies=[Depends(_same_origin)])
def login(body: Login, request: Request, response: Response, db: Database):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "请使用 application/json")
    source = request.client.host if request.client else "unknown"
    tokens = db.login(body.username, body.password.get_secret_value(), source)
    return _respond(request, response, tokens)


@router.post("/refresh", dependencies=[Depends(_same_origin)])
def refresh(request: Request, response: Response, db: Database):
    # 自定义头阻止跨站简单请求。前端的会话标识防止切换账号后重试到不同身份。
    if request.headers.get("x-credit-refresh") != "1":
        raise HTTPException(403, "缺少刷新请求头")
    tokens = db.refresh(request.cookies.get(COOKIE, ""), request.headers.get("x-credit-session"))
    return _respond(request, response, tokens)


@router.get("/me")
def me(user: SignedIn):
    return user.public()


@router.post("/logout")
def logout(user: SignedIn, db: Database, response: Response):
    db.revoke(user, user.sid)
    return _clear(response)


@router.post("/logout-all")
def logout_all(user: SignedIn, db: Database, response: Response):
    db.revoke(user, None)
    return _clear(response)


@router.post("/change-password")
def change_password(
    body: ChangePassword, user: SignedIn, db: Database, request: Request, response: Response
):
    source = request.client.host if request.client else "unknown"
    try:
        db.change_password(
            user, body.old_password.get_secret_value(), body.new_password.get_secret_value(), source
        )
    except Denied:
        raise HTTPException(403, "原密码错误或会话已失效") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return _clear(response)


@router.get("/sessions")
def sessions(user: SignedIn, db: Database):
    return db.sessions(user)


@router.delete("/sessions/{sid}")
def revoke(sid: str, user: SignedIn, db: Database, response: Response):
    try:
        db.revoke(user, sid)
    except LookupError:
        raise HTTPException(404, "会话不存在") from None
    return _clear(response) if sid == user.sid else {"ok": True}


@router.get("/users")
def users(user: Admin, db: Database):
    return db.users()


@router.post("/users", status_code=201)
def create_user(body: CreateUser, user: Admin, db: Database):
    try:
        uid = db.create_user(body.username, body.password.get_secret_value(), body.role, actor=user)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {"id": uid, "username": body.username.lower(), "role": body.role}


@router.patch("/users/{uid}")
def update_user(uid: str, body: UserUpdate, user: Admin, db: Database):
    if body.role is None and body.active is None:
        raise HTTPException(422, "请指定角色或启用状态")
    try:
        db.update_user(user, uid, body.role, body.active)
    except LookupError:
        raise HTTPException(404, "账号不存在") from None
    return {"ok": True}


def install(app: FastAPI):
    app.include_router(router)

    @app.exception_handler(Denied)
    async def denied(request, exc):
        return JSONResponse(
            {"detail": "凭据无效或会话已失效"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    @app.exception_handler(Throttled)
    async def limited(request, exc):
        return JSONResponse(
            {"detail": "尝试过多，请 5 分钟后重试"}, status_code=429, headers={"Retry-After": "300"}
        )

    @app.exception_handler(Conflict)
    async def conflict(request, exc):
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        if request.url.path.startswith(ROOT):
            return JSONResponse({"detail": "请检查用户名、密码长度或角色等字段"}, status_code=422)
        return await request_validation_exception_handler(request, exc)
