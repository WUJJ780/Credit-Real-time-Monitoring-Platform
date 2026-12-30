"""服务端权限表。JWT 不携带角色，使用数据库中的实时权限。"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

Role = Literal["applicant", "analyst", "auditor", "admin"]
_SELF = {"read", "submit", "supplement", "chat"}
_REVIEW = {"read", "read_all", "internal", "stats"}
_OPERATIONS = _SELF | _REVIEW | {"batch", "demo"}
PERMISSIONS = {
    "applicant": _SELF,
    "analyst": _OPERATIONS,
    "auditor": _REVIEW,
    "admin": _OPERATIONS | {"users"},
}


@dataclass(frozen=True)
class Principal:
    user_id: str
    username: str
    role: str
    sid: str

    def can(self, permission: str) -> bool:
        return permission in PERMISSIONS.get(self.role, ())

    @property
    def read_scope(self) -> str | None:
        return None if self.can("read_all") else self.user_id

    def public(self) -> dict:
        return {
            "id": self.user_id,
            "username": self.username,
            "role": self.role,
            "permissions": sorted(PERMISSIONS[self.role]),
            "session_id": self.sid,
        }


def visible_payload(payload: Mapping[str, Any], user: Principal) -> dict:
    """详情、列表和 SSE 使用同一套签出字段。禁止泄露内部风控信号和异常。"""
    result = dict(payload)
    if result.get("error"):
        result["error"] = "处理失败，请联系工作人员"
    if user.can("internal"):
        return result
    result.pop("audit_events", None)
    if result.get("final_decision"):
        safe = (
            "application_id",
            "decision",
            "final_amount",
            "final_rate",
            "term_months",
            "supplement_notice",
            "decided_at",
        )
        result["final_decision"] = {k: v for k, v in result["final_decision"].items() if k in safe}
    return result
