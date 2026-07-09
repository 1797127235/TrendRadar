# coding=utf-8
"""订阅源、平台、关键词的请求/响应模型。"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


# ---------------------------------------------------------------------------
# RSS 订阅源
# ---------------------------------------------------------------------------


class Feed(BaseModel):
    id: str = Field(..., min_length=1, description="唯一标识")
    name: str = Field(..., min_length=1, description="显示名称")
    url: str = Field(..., min_length=1, description="订阅地址")
    enabled: bool = True
    max_age_days: Optional[int] = Field(None, ge=0, description="单源新鲜度覆盖；None=继承全局，0=禁用过滤")

    @field_validator("id", "name", "url")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("不能为空")
        return v.strip()

    @field_validator("max_age_days")
    @classmethod
    def _max_age(cls, v):
        if v is not None and v < 0:
            raise ValueError("max_age_days 不能为负")
        return v


class FeedListResponse(BaseModel):
    enabled: bool
    freshness_filter: dict
    feeds: List[Feed]


class ReorderRequest(BaseModel):
    ids: List[str] = Field(..., description="按新顺序排列的 id 列表")


# ---------------------------------------------------------------------------
# 热榜平台
# ---------------------------------------------------------------------------


class Platform(BaseModel):
    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    expected_domain: Optional[str] = None
    enabled: bool = True

    @field_validator("id", "name")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("不能为空")
        return v.strip()


class PlatformListResponse(BaseModel):
    enabled: bool
    api_url: str
    sources: List[Platform]


# ---------------------------------------------------------------------------
# 关键词
# ---------------------------------------------------------------------------


class KeywordWord(BaseModel):
    type: str = Field("normal", description="normal/required/filter")
    text: str = Field("", description="词或正则 pattern")
    is_regex: bool = False
    display: Optional[str] = None

    @field_validator("type")
    @classmethod
    def _valid_type(cls, v: str) -> str:
        if v not in ("normal", "required", "filter"):
            raise ValueError("type 必须是 normal/required/filter")
        return v

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("词不能为空")
        return v


class KeywordGroup(BaseModel):
    alias: Optional[str] = None
    max_count: int = Field(0, ge=0)
    leading_comments: List[str] = Field(default_factory=list)
    words: List[KeywordWord] = Field(default_factory=list)


class KeywordsResponse(BaseModel):
    header: str
    global_filters: List[str]
    groups: List[KeywordGroup]


class KeywordsUpdateRequest(BaseModel):
    global_filters: List[str]
    groups: List[KeywordGroup]
