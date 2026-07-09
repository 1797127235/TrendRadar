"""
配置管理工具

实现配置查询和管理功能。
"""

from typing import Dict, Optional, Any, TypedDict, List

from ..services.data_service import DataService
from ..services.config_writer import get_writer
from ..utils.validators import validate_config_section
from ..utils.errors import MCPError


class ErrorInfo(TypedDict, total=False):
    """错误信息结构"""
    code: str
    message: str
    suggestion: str


class ConfigResult(TypedDict):
    """配置查询结果 - success 字段必需，其他字段可选"""
    success: bool
    config: Optional[Dict[str, Any]]
    section: Optional[str]
    error: Optional[ErrorInfo]


class OpResult(TypedDict):
    """写操作结果"""
    success: bool
    data: Optional[Dict[str, Any]]
    error: Optional[ErrorInfo]


class ConfigManagementTools:
    """配置管理工具类"""

    def __init__(self, project_root: str = None):
        """
        初始化配置管理工具

        Args:
            project_root: 项目根目录
        """
        self.data_service = DataService(project_root)
        self._writer = None  # 延迟初始化，需要时才创建

    @property
    def writer(self):
        """配置写入器（延迟初始化）"""
        if self._writer is None:
            # project_root 从 data_service.parser 继承
            self._writer = get_writer(str(self.data_service.parser.project_root))
        return self._writer

    def get_current_config(self, section: Optional[str] = None) -> ConfigResult:
        """
        获取当前系统配置

        Args:
            section: 配置节 - all/crawler/push/keywords/weights，默认all

        Returns:
            配置字典
        """
        try:
            section = validate_config_section(section)
            config = self.data_service.get_current_config(section=section)
            return ConfigResult(
                success=True, config=config, section=section, error=None
            )
        except MCPError as e:
            return ConfigResult(success=False, config=None, section=None, error=e.to_dict())
        except Exception as e:
            return ConfigResult(
                success=False, config=None, section=None,
                error={"code": "INTERNAL_ERROR", "message": str(e), "suggestion": "请查看服务日志获取详细信息"}
            )

    # ===================================================================
    # 关键词管理
    # ===================================================================

    def list_keywords(self) -> OpResult:
        """列出所有关注关键词组。"""
        try:
            config = self.data_service.get_current_config(section="keywords")
            return OpResult(success=True, data=config, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def add_keyword(self, group_name: str, words: List[str]) -> OpResult:
        """添加一个关注关键词组。

        Args:
            group_name: 词组名称（将作为 [别名] 写入）
            words: 关键词列表
        """
        try:
            result = self.writer.add_word_group(group_name, words)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def remove_keyword(self, group_name: str) -> OpResult:
        """删除一个关注关键词组（按组别名匹配）。"""
        try:
            result = self.writer.remove_word_group(group_name)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def add_global_filter(self, word: str) -> OpResult:
        """添加一个全局过滤词（包含该词的新闻会被排除）。"""
        try:
            result = self.writer.add_global_filter(word)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def remove_global_filter(self, word: str) -> OpResult:
        """删除一个全局过滤词。"""
        try:
            result = self.writer.remove_global_filter(word)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    # ===================================================================
    # RSS 订阅源管理
    # ===================================================================

    def list_rss_feeds(self) -> OpResult:
        """列出所有 RSS 订阅源。"""
        try:
            # 直接读 config.yaml 的 rss.feeds
            from ..services.parser_service import ParserService
            data = self.data_service.parser.parse_yaml_config()
            rss = data.get("rss", {}) or {}
            feeds = []
            for f in rss.get("feeds", []) or []:
                feeds.append({
                    "id": f.get("id", ""),
                    "name": f.get("name", ""),
                    "url": f.get("url", ""),
                    "enabled": f.get("enabled", True),
                    "max_age_days": f.get("max_age_days"),
                })
            return OpResult(success=True, data={"feeds": feeds, "total": len(feeds),
                                                "rss_enabled": rss.get("enabled", False)}, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def add_rss_feed(self, feed_id: str, name: str, url: str,
                     enabled: bool = True, max_age_days: Optional[int] = None) -> OpResult:
        """新增/更新一个 RSS 订阅源。"""
        try:
            if not feed_id.strip() or not name.strip() or not url.strip():
                from ..utils.errors import InvalidParameterError
                raise InvalidParameterError("id、name、url 均不能为空")
            result = self.writer.add_rss_feed(feed_id, name, url, enabled=enabled, max_age_days=max_age_days)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def remove_rss_feed(self, feed_id: str) -> OpResult:
        """删除一个 RSS 订阅源。"""
        try:
            result = self.writer.remove_rss_feed(feed_id)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def toggle_rss_feed(self, feed_id: str, enabled: bool) -> OpResult:
        """启用或禁用一个 RSS 订阅源。"""
        try:
            result = self.writer.toggle_rss_feed(feed_id, enabled)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    # ===================================================================
    # 热榜平台管理
    # ===================================================================

    def list_platforms(self) -> OpResult:
        """列出所有热榜平台及启用状态。"""
        try:
            data = self.data_service.parser.parse_yaml_config()
            platforms = data.get("platforms", {}) or {}
            sources = []
            for s in platforms.get("sources", []) or []:
                sources.append({
                    "id": s.get("id", ""),
                    "name": s.get("name", ""),
                    "expected_domain": s.get("expected_domain"),
                    "enabled": s.get("enabled", True),
                })
            return OpResult(success=True, data={"platforms": sources, "total": len(sources),
                                                "crawler_enabled": platforms.get("enabled", True)}, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})

    def toggle_platform(self, platform_id: str, enabled: bool) -> OpResult:
        """启用或禁用一个热榜平台。"""
        try:
            result = self.writer.toggle_platform(platform_id, enabled)
            return OpResult(success=True, data=result, error=None)
        except MCPError as e:
            return OpResult(success=False, data=None, error=e.to_dict())
        except Exception as e:
            return OpResult(success=False, data=None,
                            error={"code": "INTERNAL_ERROR", "message": str(e)})
