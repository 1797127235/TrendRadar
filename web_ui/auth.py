# coding=utf-8
"""
Web UI 鉴权：密码登录 + JWT。

密码来自环境变量 ``WEB_UI_PASSWORD``。如果未设置，Web UI 启动时会拒绝所有登录
（安全默认：配置里有 API Key / webhook 等敏感信息，绝不裸奔）。

JWT secret 来自 ``WEB_UI_JWT_SECRET``，未设置时进程启动随机生成（重启后旧 token 失效）。
"""

from __future__ import annotations

import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import jwt

# 单进程内的固定密钥（重启后失效）。生产建议显式设置 WEB_UI_JWT_SECRET。
_JWT_SECRET: str = os.environ.get("WEB_UI_JWT_SECRET") or secrets.token_hex(32)
_JWT_ALG = "HS256"
_TOKEN_TTL_MINUTES = 60 * 24 * 7  # 7 天


def get_password() -> Optional[str]:
    """返回配置的登录密码。未设置返回 None。"""
    return os.environ.get("WEB_UI_PASSWORD") or None


def is_auth_enabled() -> bool:
    """鉴权是否就绪（密码已设置）。"""
    return get_password() is not None


def verify_password(password: str) -> bool:
    """校验密码。使用 secrets.compare_digest 防时序攻击。"""
    expected = get_password()
    if expected is None:
        return False
    return secrets.compare_digest(password, expected)


def create_token(subject: str = "trendradar-web") -> str:
    """签发 JWT。"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=_TOKEN_TTL_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, _JWT_SECRET, algorithm=_JWT_ALG)


def decode_token(token: str) -> Optional[dict]:
    """校验并解码 JWT。失败返回 None。"""
    try:
        return jwt.decode(token, _JWT_SECRET, algorithms=[_JWT_ALG])
    except jwt.PyJWTError:
        return None
