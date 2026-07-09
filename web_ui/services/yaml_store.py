# coding=utf-8
"""
config.yaml 的保注释读写层。

核心原则：
    - 用 ruamel.yaml 的 round-trip 模式（``YAML(typ='rt')``），保留所有注释、
      引号、空行、键顺序。
    - 读出来的 ``CommentedMap`` 是可变的，可直接增删改键值。
    - 写入时走 :mod:`web_ui.services.atomic_io` 做原子替换。

对外只暴露几个高层函数，避免路由层直接接触 ruamel 的内部类型。
"""

from __future__ import annotations

import io
import threading
from pathlib import Path
from typing import Any, Optional, Union

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from . import atomic_io

PathLike = Union[str, Path]

# 单例：ruamel 的 YAML 对象可安全复用（它本身无状态，只是保存配置）。
_yaml = YAML(typ="rt")
_yaml.preserve_quotes = True
_yaml.indent(mapping=2, sequence=4, offset=2)
_yaml.width = 4096  # 避免长字符串（如正则词表）被自动折行

# 进程级写锁：Web UI 是单进程多协程，同一份 config.yaml 的读改写必须串行，
# 否则两个并发请求可能互相覆盖。
_write_lock = threading.RLock()


class ConfigStore:
    """config.yaml 的读写封装。

    每次 ``update`` 都会重新从磁盘读取最新内容、套用修改函数、再原子写回，
    以最大程度减少并发覆盖窗口（"读-改-写" 串行）。
    """

    def __init__(self, config_path: PathLike):
        self.path = Path(config_path)

    # ---- 读 ----

    def read(self) -> CommentedMap:
        """读取并返回完整的 config.yaml（保留注释的可变结构）。

        文件不存在时返回一个空的 CommentedMap，方便首次初始化。
        """
        if not self.path.exists():
            return CommentedMap()
        with self.path.open("r", encoding="utf-8") as f:
            data = _yaml.load(f)
        return data if data is not None else CommentedMap()

    def get(self, *keys: str, default: Any = None) -> Any:
        """按路径取值，任一层缺失则返回 default。"""
        data = self.read()
        node: Any = data
        for k in keys:
            if isinstance(node, dict) and k in node:
                node = node[k]
            else:
                return default
        return _to_plain(node)

    def read_plain(self) -> dict:
        """返回纯 dict / list 结构（剥离 ruamel 类型），用于给前端。"""
        return _to_plain(self.read())

    # ---- 写 ----

    def update(self, mutator) -> dict:
        """读-改-写 一步完成。

        Args:
            mutator: ``callable(CommentedMap) -> None``，原地修改传入的 data。
                     返回值会被忽略。

        Returns:
            写入后的纯 dict 快照。
        """
        with _write_lock:
            data = self.read()
            mutator(data)
            buf = io.StringIO()
            _yaml.dump(data, buf)
            atomic_io.atomic_write_text(self.path, buf.getvalue(), backup=True)
            return _to_plain(data)

    def write_raw(self, content: str) -> None:
        """直接写入整份 YAML 文本（用于"原始编辑"场景）。

        会先尝试用 ruamel 解析校验，解析失败抛 ValueError。
        """
        try:
            _yaml.load(io.StringIO(content))
        except Exception as e:  # noqa: BLE001 - ruamel 抛各种异常类型
            raise ValueError(f"YAML 解析失败: {e}") from e
        with _write_lock:
            atomic_io.atomic_write_text(self.path, content, backup=True)

    # ---- 辅助 ----

    def exists(self) -> bool:
        return self.path.exists()


# ---------------------------------------------------------------------------
# CommentedMap / CommentedSeq 上的增删辅助函数
# ---------------------------------------------------------------------------


def ensure_map(parent: Any, key: str) -> CommentedMap:
    """确保 parent[key] 是一个 CommentedMap（不存在则创建）。"""
    if key not in parent or not isinstance(parent[key], dict):
        parent[key] = CommentedMap()
    return parent[key]


def ensure_seq(parent: Any, key: str) -> CommentedSeq:
    """确保 parent[key] 是一个 CommentedSeq（不存在则创建）。"""
    if key not in parent or not isinstance(parent[key], list):
        parent[key] = CommentedSeq()
    return parent[key]


def new_entry(**fields: Any) -> CommentedMap:
    """构造一个新的列表元素（CommentedMap），保持键顺序。"""
    entry = CommentedMap()
    for k, v in fields.items():
        entry[k] = v
    return entry


# ---------------------------------------------------------------------------
# 工具：把 ruamel 结构转成纯 Python（给前端 JSON 序列化用）
# ---------------------------------------------------------------------------


def _to_plain(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _to_plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_to_plain(v) for v in node]
    return node


# ---------------------------------------------------------------------------
# 全局单例（按 config_path 缓存），供路由层直接引用
# ---------------------------------------------------------------------------

_stores: dict[str, ConfigStore] = {}
_stores_lock = threading.Lock()


def get_store(config_path: PathLike) -> ConfigStore:
    key = str(Path(config_path).resolve())
    with _stores_lock:
        if key not in _stores:
            _stores[key] = ConfigStore(config_path)
        return _stores[key]


def _default_config_path() -> str:
    import os

    return os.environ.get("CONFIG_PATH", "config/config.yaml")


def get_default_store() -> ConfigStore:
    return get_store(_default_config_path())
