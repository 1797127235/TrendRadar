# coding=utf-8
"""
配置写入服务。

为 MCP 的配置管理 tool 提供写入能力。与现有的只读 ``parse_yaml_config`` /
``parse_frequency_words`` 对称。

设计要点：
    - ``config.yaml`` 用 ruamel.yaml round-trip 模式，保留所有注释 / 引号 / 键顺序。
    - ``frequency_words.txt`` 用**行式编辑**（追加 / 删除整个词组块），不整体重构，
      保留文件顶部的语法教学注释和组间横幅。
    - 所有写入走原子写（tmp + ``os.replace``），杜绝读到半个文件。
    - 写后 ``touch`` 文件 mtime，触发现有 mtime 缓存自动失效
      （parser_service / validators 里的 ``current_mtime != cached_mtime`` 检查）。
"""

from __future__ import annotations

import io
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Callable, List, Optional

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from ..utils.errors import ConfigurationError, FileParseError

# 进程级写锁：MCP 是单进程多协程，同一份配置文件的读改写必须串行。
_write_lock = threading.RLock()

# 复用的 ruamel 实例（与 web_ui 配置一致：保引号、缩进风格）
_yaml = YAML(typ="rt")
_yaml.preserve_quotes = True
_yaml.indent(mapping=2, sequence=4, offset=2)
_yaml.width = 4096


# ---------------------------------------------------------------------------
# 原子写
# ---------------------------------------------------------------------------


def _atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """原子写入文本：写到同目录临时文件，fsync，再 os.replace。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="") as f:
            f.write(content)
            f.flush()
            try:
                os.fsync(f.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _touch(path: Path) -> None:
    """更新文件 mtime 到当前时间，触发缓存失效。"""
    try:
        # os.utime 设 None = 当前时间
        os.utime(path, None)
    except OSError:
        pass


# ---------------------------------------------------------------------------
# config.yaml 保注释读改写
# ---------------------------------------------------------------------------


class ConfigWriter:
    """config.yaml 与 frequency_words.txt 的写入封装。

    每个 project_root 对应一个实例（与 ParserService 一致）。
    """

    def __init__(self, project_root: Optional[str] = None):
        if project_root:
            self.project_root = Path(project_root)
        else:
            # 与 parser_service 默认逻辑一致：三级上溯到仓库根
            self.project_root = Path(__file__).resolve().parent.parent.parent
        self.config_path = self.project_root / "config" / "config.yaml"
        self.freq_path = self.project_root / "config" / "frequency_words.txt"

    # ---- config.yaml ----

    def _read_yaml(self) -> CommentedMap:
        """读取 config.yaml 为 CommentedMap（保留注释）。文件缺失返回空 map。"""
        if not self.config_path.exists():
            return CommentedMap()
        with self.config_path.open("r", encoding="utf-8") as f:
            data = _yaml.load(f)
        return data if data is not None else CommentedMap()

    def update_yaml(self, mutator: Callable[[CommentedMap], None]) -> dict:
        """读-改-写 config.yaml。

        Args:
            mutator: ``callable(CommentedMap) -> None``，原地修改。

        Returns:
            写入后的纯 dict 快照。
        """
        with _write_lock:
            data = self._read_yaml()
            mutator(data)
            buf = io.StringIO()
            _yaml.dump(data, buf)
            _atomic_write_text(self.config_path, buf.getvalue())
            _touch(self.config_path)
            return _to_plain(data)

    # ---- RSS 订阅源 ----

    def add_rss_feed(self, feed_id: str, name: str, url: str,
                     enabled: bool = True, max_age_days: Optional[int] = None) -> dict:
        """新增/更新一个 RSS 订阅源（按 id 匹配）。返回操作摘要。"""
        existed = False

        def mutate(data: CommentedMap):
            nonlocal existed
            rss = _ensure_map(data, "rss")
            feeds = _ensure_seq(rss, "feeds")
            for entry in feeds:
                if entry.get("id") == feed_id:
                    entry["name"] = name
                    entry["url"] = url
                    entry["enabled"] = enabled
                    if max_age_days is None:
                        if "max_age_days" in entry:
                            del entry["max_age_days"]
                    else:
                        entry["max_age_days"] = max_age_days
                    existed = True
                    return
            # 新增
            new = CommentedMap()
            new["id"] = feed_id
            new["name"] = name
            new["url"] = url
            new["enabled"] = enabled
            if max_age_days is not None:
                new["max_age_days"] = max_age_days
            feeds.append(new)

        self.update_yaml(mutate)
        return {"action": "updated" if existed else "added", "id": feed_id, "name": name, "url": url}

    def remove_rss_feed(self, feed_id: str) -> dict:
        """删除一个 RSS 订阅源。找不到抛 ConfigurationError。"""
        removed = False

        def mutate(data: CommentedMap):
            nonlocal removed
            rss = data.get("rss")
            if not isinstance(rss, dict):
                return
            feeds = rss.get("feeds")
            if not isinstance(feeds, list):
                return
            for i, entry in enumerate(feeds):
                if entry.get("id") == feed_id:
                    del feeds[i]
                    removed = True
                    return

        self.update_yaml(mutate)
        if not removed:
            raise ConfigurationError(f"未找到 RSS 订阅源 id={feed_id}",
                                      suggestion="用 list_rss_feeds 查看现有订阅源")
        return {"action": "removed", "id": feed_id}

    def toggle_rss_feed(self, feed_id: str, enabled: bool) -> dict:
        """启用/禁用一个 RSS 订阅源。"""
        found = False

        def mutate(data: CommentedMap):
            nonlocal found
            rss = data.get("rss")
            if not isinstance(rss, dict):
                return
            for entry in rss.get("feeds", []) or []:
                if entry.get("id") == feed_id:
                    entry["enabled"] = enabled
                    found = True
                    return

        self.update_yaml(mutate)
        if not found:
            raise ConfigurationError(f"未找到 RSS 订阅源 id={feed_id}")
        return {"action": "toggled", "id": feed_id, "enabled": enabled}

    # ---- 热榜平台 ----

    def toggle_platform(self, platform_id: str, enabled: bool) -> dict:
        """启用/禁用一个热榜平台。"""
        found = False

        def mutate(data: CommentedMap):
            nonlocal found
            platforms = data.get("platforms")
            if not isinstance(platforms, dict):
                return
            for entry in platforms.get("sources", []) or []:
                if entry.get("id") == platform_id:
                    entry["enabled"] = enabled
                    found = True
                    return

        self.update_yaml(mutate)
        if not found:
            raise ConfigurationError(f"未找到热榜平台 id={platform_id}",
                                      suggestion="用 list_platforms 查看现有平台")
        return {"action": "toggled", "id": platform_id, "enabled": enabled}

    # ---- frequency_words.txt（行式编辑，保留原文）----

    def _read_freq_lines(self) -> List[str]:
        if not self.freq_path.exists():
            return []
        return self.freq_path.read_text(encoding="utf-8").splitlines()

    def add_word_group(self, group_name: str, words: List[str]) -> dict:
        """在 frequency_words.txt 末尾追加一个词组。

        保留文件原有全部内容（注释 / 横幅 / 现有词组）。新词组格式：
            [group_name]
            word1
            word2
        """
        if not group_name.strip():
            raise ConfigurationError("词组名不能为空")
        words = [w.strip() for w in words if w and w.strip()]
        if not words:
            raise ConfigurationError("词组至少需要一个关键词")

        with _write_lock:
            lines = self._read_freq_lines()
            # 拼新词组
            block = [f"[{group_name.strip()}]"]
            block.extend(words)
            # 与前面用空行分隔
            if lines and lines[-1].strip() != "":
                lines.append("")
            lines.extend(block)
            content = "\n".join(lines) + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "added", "group": group_name, "words": words}

    def remove_word_group(self, group_name: str) -> dict:
        """删除一个词组块。

        匹配规则（按优先级）：
            1. 块首行是 ``[别名]`` 且别名 == group_name
            2. 块首词 == group_name（无别名的单行组）
        找不到抛 ConfigurationError，不误删。
        """
        with _write_lock:
            lines = self._read_freq_lines()
            # 把行分成"块"（空行分隔），记录每块在 lines 里的起止索引
            new_lines: List[str] = []
            removed_block: Optional[List[str]] = None
            i = 0
            n = len(lines)
            while i < n:
                # 收集一个块（连续非空行）
                block_start = i
                while i < n and lines[i].strip() != "":
                    i += 1
                block = lines[block_start:i]
                # 收集块后的空行（保留分隔）
                blanks_start = i
                while i < n and lines[i].strip() == "":
                    i += 1
                blanks = lines[blanks_start:i]

                if _block_matches(block, group_name):
                    removed_block = block
                    # 删除块，但保留其后的空行（避免破坏后续块的分隔）
                    new_lines.extend(blanks)
                else:
                    new_lines.extend(block)
                    new_lines.extend(blanks)

            if removed_block is None:
                raise ConfigurationError(f"未找到词组 '{group_name}'",
                                          suggestion="用 list_keywords 查看现有词组")

            # 清理首尾多余空行
            content = "\n".join(new_lines).strip("\n") + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "removed", "group": group_name, "removed_lines": removed_block}

    def add_global_filter(self, word: str) -> dict:
        """在 [GLOBAL_FILTER] 区追加一个全局过滤词。"""
        word = word.strip()
        if not word:
            raise ConfigurationError("过滤词不能为空")
        with _write_lock:
            lines = self._read_freq_lines()
            # 找 [GLOBAL_FILTER] 标记位置
            gfi = None
            for idx, ln in enumerate(lines):
                if ln.strip() == "[GLOBAL_FILTER]":
                    gfi = idx
                    break
            if gfi is None:
                raise ConfigurationError("frequency_words.txt 缺少 [GLOBAL_FILTER] 区标记")
            # 在标记后、下一个空行/标记前插入
            insert_at = gfi + 1
            # 跳过已有词
            while insert_at < len(lines) and lines[insert_at].strip() != "" \
                    and not lines[insert_at].strip().startswith("["):
                # 已存在则不重复加
                if lines[insert_at].strip() == word:
                    return {"action": "exists", "word": word}
                insert_at += 1
            lines.insert(insert_at, word)
            content = "\n".join(lines) + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "added", "word": word}

    def remove_global_filter(self, word: str) -> dict:
        """从 [GLOBAL_FILTER] 区删除一个全局过滤词。"""
        word = word.strip()
        with _write_lock:
            lines = self._read_freq_lines()
            removed = False
            # 只在 GLOBAL_FILTER 区内删（标记后到下一个标记/空块前）
            in_global = False
            new_lines: List[str] = []
            for ln in lines:
                stripped = ln.strip()
                if stripped == "[GLOBAL_FILTER]":
                    in_global = True
                    new_lines.append(ln)
                    continue
                if stripped.startswith("[") and stripped.endswith("]") and stripped != "[GLOBAL_FILTER]":
                    in_global = False
                    new_lines.append(ln)
                    continue
                if in_global and stripped == word:
                    removed = True
                    continue  # 跳过（删除）
                new_lines.append(ln)
            if not removed:
                raise ConfigurationError(f"[GLOBAL_FILTER] 区未找到过滤词 '{word}'")
            content = "\n".join(new_lines) + "\n"
            _atomic_write_text(self.freq_path, content)
            _touch(self.freq_path)
        return {"action": "removed", "word": word}


# ---------------------------------------------------------------------------
# 辅助
# ---------------------------------------------------------------------------


def _ensure_map(parent: Any, key: str) -> CommentedMap:
    if not isinstance(parent.get(key), dict):
        parent[key] = CommentedMap()
    return parent[key]


def _ensure_seq(parent: Any, key: str) -> CommentedSeq:
    if not isinstance(parent.get(key), list):
        parent[key] = CommentedSeq()
    return parent[key]


def _to_plain(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _to_plain(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_to_plain(v) for v in node]
    return node


def _block_matches(block: List[str], name: str) -> bool:
    """判断一个词组块是否匹配给定的组名。

    匹配规则：块首有效行是 [别名] 且别名 == name，或块首词 == name。
    """
    # 跳过块首的纯注释行
    for ln in block:
        stripped = ln.strip()
        if not stripped or stripped.startswith("#"):
            continue
        # 第一个有效行
        if stripped.startswith("[") and stripped.endswith("]"):
            return stripped[1:-1].strip() == name
        return stripped == name
    return False


# ---------------------------------------------------------------------------
# 全局单例（按 project_root 缓存）
# ---------------------------------------------------------------------------

_writers: dict[str, ConfigWriter] = {}
_writers_lock = threading.Lock()


def get_writer(project_root: Optional[str] = None) -> ConfigWriter:
    key = str(Path(project_root).resolve()) if project_root else "__default__"
    with _writers_lock:
        if key not in _writers:
            _writers[key] = ConfigWriter(project_root)
        return _writers[key]
