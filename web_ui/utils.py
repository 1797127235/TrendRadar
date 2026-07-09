# coding=utf-8
"""工具函数。"""

from __future__ import annotations

from typing import Optional


def mask_sensitive(value: Optional[str], visible: int = 4) -> str:
    """掩码敏感字段。

    保留前 ``visible`` 个字符，其余用 ``***`` 替代。空值返回空字符串。
    用于在 API 响应里隐藏 webhook/token/api_key 的真实值。

    Args:
        value: 原始值
        visible: 保留前几个字符明文（默认 4）

    Returns:
        掩码后的字符串。例如 ``sk-abc...`` -> ``sk-a***``
    """
    if not value:
        return ""
    if len(value) <= visible:
        return "***"
    return value[:visible] + "***"


def is_masked(value: str) -> bool:
    """判断一个值是否是掩码后的（以 *** 结尾）。前端回传掩码值时不应覆盖真实值。"""
    if not value:
        return False
    return value.endswith("***") and value != "***"
