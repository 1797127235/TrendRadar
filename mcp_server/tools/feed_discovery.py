"""
RSS/RSSHub 订阅源发现工具

根据用户输入的网站 URL 或自然语言描述，自动发现可用的 RSS 订阅地址，
并支持一键添加到 TrendRadar 配置。
"""

import re
import urllib.parse
from typing import Dict, List, Optional, TypedDict

import requests

from ..services.config_writer import get_writer
from ..utils.errors import MCPError


class FeedCandidate(TypedDict):
    """发现的候选订阅源"""
    source_type: str
    name: str
    url: str
    feed_id: str
    confidence: str  # high / medium / low
    note: str


class DiscoveryResult(TypedDict):
    """发现结果"""
    success: bool
    source: str
    candidates: List[FeedCandidate]
    added: Optional[Dict]
    error: Optional[Dict]


class FeedDiscoveryTools:
    """RSS/RSSHub 订阅源发现工具类"""

    # RSSHub 基础地址，默认读取环境变量，回退到本地部署地址
    DEFAULT_RSSHUB_BASE = "http://38.246.112.19:1200"

    # 请求超时（秒）
    REQUEST_TIMEOUT = 15

    # 模拟浏览器请求头
    DEFAULT_HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": (
            "text/html,application/xhtml+xml,application/xml,"
            "application/rss+xml,application/atom+xml;q=0.9,*/*;q=0.8"
        ),
    }

    def __init__(self, project_root: Optional[str] = None, rsshub_base: Optional[str] = None):
        self.project_root = project_root
        self.rsshub_base = (rsshub_base or self.DEFAULT_RSSHUB_BASE).rstrip("/")
        self._writer = None

    @property
    def writer(self):
        """配置写入器（延迟初始化）"""
        if self._writer is None and self.project_root:
            self._writer = get_writer(str(self.project_root))
        return self._writer

    # ------------------------------------------------------------------
    # 公共入口
    # ------------------------------------------------------------------

    def discover_feed(
        self,
        source: str,
        auto_add: bool = False,
        feed_name: Optional[str] = None,
        feed_id: Optional[str] = None,
    ) -> DiscoveryResult:
        """
        根据输入发现 RSS/RSSHub 订阅源。

        Args:
            source: 网站 URL 或自然语言描述，如：
                - https://space.bilibili.com/208259/video
                - twitter user DIYgod
                - 36kr
            auto_add: 是否自动将第一个高置信度候选添加到 TrendRadar
            feed_name: 自动添加时使用的显示名称（可选）
            feed_id: 自动添加时使用的 ID（可选）

        Returns:
            DiscoveryResult 结构
        """
        if not source or not source.strip():
            return self._error_result(source, "输入不能为空")

        source = source.strip()
        candidates: List[FeedCandidate] = []

        # 1. 如果输入是 URL，先尝试页面内 RSS 自动发现
        if self._is_url(source):
            candidates.extend(self._discover_native_rss(source))
            candidates.extend(self._match_rsshub_by_url(source))
        else:
            # 2. 自然语言输入，尝试 RSSHub 路由匹配
            candidates.extend(self._match_rsshub_by_text(source))

        # 去重（按 URL）
        seen_urls = set()
        unique_candidates = []
        for c in candidates:
            if c["url"] not in seen_urls:
                seen_urls.add(c["url"])
                unique_candidates.append(c)

        # 按置信度排序
        order = {"high": 0, "medium": 1, "low": 2}
        unique_candidates.sort(key=lambda x: order.get(x["confidence"], 3))

        added = None
        if auto_add and unique_candidates:
            best = unique_candidates[0]
            try:
                added = self._add_feed(
                    feed_id=feed_id or best["feed_id"],
                    name=feed_name or best["name"],
                    url=best["url"],
                )
            except Exception as e:
                return self._error_result(
                    source, f"自动添加失败: {str(e)}", candidates=unique_candidates
                )

        return DiscoveryResult(
            success=True,
            source=source,
            candidates=unique_candidates,
            added=added,
            error=None,
        )

    # ------------------------------------------------------------------
    # 原生 RSS 发现
    # ------------------------------------------------------------------

    def _discover_native_rss(self, url: str) -> List[FeedCandidate]:
        """从网页 HTML 中发现 <link rel="alternate"> 类型的 RSS 地址。"""
        candidates = []
        try:
            resp = requests.get(
                url, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT, allow_redirects=True
            )
            resp.raise_for_status()
        except Exception as e:
            return candidates

        base_url = resp.url
        content_type = resp.headers.get("Content-Type", "").lower()
        page_title = self._extract_page_title(resp.text) or self._site_name_from_url(base_url)

        # 如果直接访问的就是 feed
        if "rss" in content_type or "atom" in content_type or "xml" in content_type:
            if self._looks_like_feed(resp.text):
                feed_id = self._slugify(page_title)
                candidates.append(
                    FeedCandidate(
                        source_type="native_rss",
                        name=page_title,
                        url=base_url,
                        feed_id=feed_id,
                        confidence="high",
                        note="URL 直接返回 RSS/Atom feed",
                    )
                )
                return candidates

        # 从 HTML 中解析 link 标签
        found = self._extract_feed_links(resp.text, base_url)
        for idx, feed_url in enumerate(found):
            # 多个 feed 时，用索引区分
            name = page_title if len(found) == 1 else f"{page_title} feed {idx + 1}"
            feed_id = self._slugify(name)
            candidates.append(
                FeedCandidate(
                    source_type="native_rss",
                    name=name,
                    url=feed_url,
                    feed_id=feed_id,
                    confidence="high",
                    note="从页面 <link rel='alternate'> 中发现",
                )
            )

        # 尝试常见 feed 路径
        seen = set(c["url"] for c in candidates)
        common_paths = ["/feed", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml", "/rss", "/feeds"]
        parsed = urllib.parse.urlparse(base_url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        for path in common_paths:
            feed_url = urllib.parse.urljoin(origin + "/", path.lstrip("/"))
            if feed_url in seen:
                continue
            if self._probe_feed_url(feed_url):
                name = f"{page_title} ({path.strip('/').replace('.', '-')})"
                feed_id = self._slugify(name)
                candidates.append(
                    FeedCandidate(
                        source_type="native_rss",
                        name=name,
                        url=feed_url,
                        feed_id=feed_id,
                        confidence="medium",
                        note=f"探测到常见 feed 路径 {path}",
                    )
                )

        return candidates

    # ------------------------------------------------------------------
    # RSSHub URL 模式匹配
    # ------------------------------------------------------------------

    def _match_rsshub_by_url(self, url: str) -> List[FeedCandidate]:
        """根据 URL 匹配已知的 RSSHub 路由。"""
        candidates = []
        patterns = self._rsshub_patterns()

        for p in patterns:
            match = p["regex"].search(url)
            if match:
                route = p["route_template"].format(**match.groupdict())
                feed_url = f"{self.rsshub_base}{route}"
                name = p["name_template"].format(**match.groupdict())
                feed_id = self._slugify(name)
                candidates.append(
                    FeedCandidate(
                        source_type="rsshub",
                        name=name,
                        url=feed_url,
                        feed_id=feed_id,
                        confidence=p.get("confidence", "medium"),
                        note=f"URL 匹配 RSSHub 路由: {route}",
                    )
                )

        return candidates

    def _match_rsshub_by_text(self, text: str) -> List[FeedCandidate]:
        """根据自然语言匹配已知的 RSSHub 路由。"""
        candidates = []
        text_lower = text.lower().replace("，", ",").replace(" ", "")
        patterns = self._rsshub_patterns()

        for p in patterns:
            if "text_regex" not in p:
                continue
            match = p["text_regex"].search(text_lower)
            if match:
                route = p["route_template"].format(**match.groupdict())
                feed_url = f"{self.rsshub_base}{route}"
                name = p["name_template"].format(**match.groupdict())
                feed_id = self._slugify(name)
                candidates.append(
                    FeedCandidate(
                        source_type="rsshub",
                        name=name,
                        url=feed_url,
                        feed_id=feed_id,
                        confidence=p.get("confidence", "medium"),
                        note=f"文本匹配 RSSHub 路由: {route}",
                    )
                )

        return candidates

    def _rsshub_patterns(self) -> List[Dict]:
        """定义已知的 RSSHub 路由匹配规则。"""
        return [
            {
                "name": "bilibili_user_video",
                "regex": re.compile(r"space\.bilibili\.com/(?P<uid>\d+)(?:/video)?", re.I),
                "text_regex": re.compile(r"bilibili(?:用户|user)?(?:视频|video)?(?P<uid>\d+)", re.I),
                "route_template": "/bilibili/user/video/{uid}",
                "name_template": "Bilibili用户{uid}视频",
                "confidence": "high",
            },
            {
                "name": "bilibili_user_dynamic",
                "regex": re.compile(r"space\.bilibili\.com/(?P<uid>\d+)/dynamic", re.I),
                "text_regex": re.compile(r"bilibili(?:用户|user)?(?:动态|dynamic)?(?P<uid>\d+)", re.I),
                "route_template": "/bilibili/user/dynamic/{uid}",
                "name_template": "Bilibili用户{uid}动态",
                "confidence": "high",
            },
            {
                "name": "twitter_user",
                "regex": re.compile(r"(?:twitter\.com|x\.com)/(?P<username>[\w.]+)(?:/|$)", re.I),
                "text_regex": re.compile(r"twitter(?:用户|user)?(?P<username>[\w.]+)", re.I),
                "route_template": "/twitter/user/{username}",
                "name_template": "Twitter {username}",
                "confidence": "high",
            },
            {
                "name": "weibo_user",
                "regex": re.compile(r"weibo\.com/u/?(?P<uid>\d+)", re.I),
                "text_regex": re.compile(r"(?:微博|weibo)(?:用户|user)?(?P<uid>\d+)", re.I),
                "route_template": "/weibo/user/{uid}",
                "name_template": "微博用户{uid}",
                "confidence": "high",
            },
            {
                "name": "zhihu_people",
                "regex": re.compile(r"zhihu\.com/people/(?P<id>[^/?#]+)", re.I),
                "text_regex": re.compile(r"(?:知乎|zhihu)(?:用户|user)?(?P<id>[^/?#\s]+)", re.I),
                "route_template": "/zhihu/people/activities/{id}",
                "name_template": "知乎{id}",
                "confidence": "high",
            },
            {
                "name": "github_release",
                "regex": re.compile(r"github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/releases", re.I),
                "text_regex": re.compile(r"github(?:发布|release|releases)?(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)", re.I),
                "route_template": "/github/release/{owner}/{repo}",
                "name_template": "GitHub {owner}/{repo} Releases",
                "confidence": "high",
            },
            {
                "name": "github_commits",
                "regex": re.compile(r"github\.com/(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)/commits", re.I),
                "text_regex": re.compile(r"github(?:提交|commits)(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+)", re.I),
                "route_template": "/github/commits/{owner}/{repo}",
                "name_template": "GitHub {owner}/{repo} Commits",
                "confidence": "high",
            },
            {
                "name": "youtube_handle",
                "regex": re.compile(r"youtube\.com/@(?P<handle>[\w.-]+)", re.I),
                "text_regex": re.compile(r"youtube(?:频道|channel)?@(?P<handle>[\w.-]+)", re.I),
                "route_template": "/youtube/@{handle}",
                "name_template": "YouTube @{handle}",
                "confidence": "high",
            },
            {
                "name": "youtube_channel",
                "regex": re.compile(r"youtube\.com/channel/(?P<id>[^/?#]+)", re.I),
                "text_regex": re.compile(r"youtube(?:频道|channel)?(?P<id>[^/?#\s]+)", re.I),
                "route_template": "/youtube/channel/{id}",
                "name_template": "YouTube Channel {id}",
                "confidence": "high",
            },
            {
                "name": "36kr_newsflashes",
                "regex": re.compile(r"36kr\.com", re.I),
                "text_regex": re.compile(r"(?:36kr|36氪)(?:快讯|newsflashes)?", re.I),
                "route_template": "/36kr/newsflashes",
                "name_template": "36氪快讯",
                "confidence": "medium",
            },
            {
                "name": "sspai_index",
                "regex": re.compile(r"sspai\.com", re.I),
                "text_regex": re.compile(r"(?:sspai|少数派)(?:首页|index)?", re.I),
                "route_template": "/sspai/index",
                "name_template": "少数派首页",
                "confidence": "medium",
            },
            {
                "name": "hellogithub",
                "regex": re.compile(r"hellogithub\.com", re.I),
                "text_regex": re.compile(r"hellogithub", re.I),
                "route_template": "/hellogithub/volume",
                "name_template": "HelloGitHub",
                "confidence": "medium",
            },
            {
                "name": "yicai_brief",
                "regex": re.compile(r"yicai\.com", re.I),
                "text_regex": re.compile(r"(?:yicai|第一财经)(?:简报|brief)?", re.I),
                "route_template": "/yicai/brief",
                "name_template": "第一财经简报",
                "confidence": "medium",
            },
        ]

    # ------------------------------------------------------------------
    # 辅助方法
    # ------------------------------------------------------------------

    def _is_url(self, text: str) -> bool:
        """判断输入是否是 URL。"""
        return bool(re.match(r"^https?://", text.strip(), re.I))

    def _extract_feed_links(self, html: str, base_url: str) -> List[str]:
        """从 HTML 中提取 RSS/Atom feed 链接。"""
        found = []
        # 匹配 <link rel="alternate" type="application/rss+xml" href="...">
        pattern = re.compile(
            r'<link[^>]*rel=["\']alternate["\'][^>]*type=["\'](application/rss\+xml|application/atom\+xml|application/feed\+json)["\'][^>]*href=["\']([^"\']+)["\']',
            re.I | re.S,
        )
        for match in pattern.finditer(html):
            href = match.group(2)
            abs_url = urllib.parse.urljoin(base_url, href)
            found.append(abs_url)

        # 再匹配属性顺序不同的情况
        pattern2 = re.compile(
            r'<link[^>]*type=["\'](application/rss\+xml|application/atom\+xml|application/feed\+json)["\'][^>]*rel=["\']alternate["\'][^>]*href=["\']([^"\']+)["\']',
            re.I | re.S,
        )
        for match in pattern2.finditer(html):
            href = match.group(2)
            abs_url = urllib.parse.urljoin(base_url, href)
            if abs_url not in found:
                found.append(abs_url)

        return found

    def _probe_feed_url(self, url: str) -> bool:
        """探测 URL 是否是有效的 feed。"""
        try:
            resp = requests.get(
                url, headers=self.DEFAULT_HEADERS, timeout=self.REQUEST_TIMEOUT, allow_redirects=True
            )
            if resp.status_code != 200:
                return False
            return self._looks_like_feed(resp.text)
        except Exception:
            return False

    def _looks_like_feed(self, text: str) -> bool:
        """根据内容判断是否是 RSS/Atom feed。"""
        text = text.strip()
        if text.startswith("<?xml"):
            return any(tag in text[:2000] for tag in ["<rss", "<feed", "<channel", "<item"])
        if text.startswith("{"):
            return '"version"' in text[:1000] and ("feed" in text[:500].lower() or "items" in text[:500].lower())
        return False

    def _extract_page_title(self, html: str) -> Optional[str]:
        """从 HTML 中提取 <title> 标签内容。"""
        match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
        if match:
            title = match.group(1)
            # 简单处理 HTML 实体
            title = re.sub(r"<[^>]+>", "", title)
            title = title.replace("&nbsp;", " ").replace("&amp;", "&")
            title = title.strip()
            if title:
                return title
        return None

    def _site_name_from_url(self, url: str) -> str:
        """从 URL 提取站点名称。"""
        parsed = urllib.parse.urlparse(url)
        netloc = parsed.netloc
        # 去掉 www. 前缀和常见 TLD
        name = re.sub(r"^www\.", "", netloc)
        name = re.sub(r"\.(com|cn|net|org|io|app|dev|co\.\w+|me|info|cc)$", "", name, flags=re.I)
        return name or "site"

    def _slugify(self, text: str) -> str:
        """将中文/英文文本转换为安全的 feed_id。"""
        text = text.strip()
        # 先尝试保留字母数字
        slug = re.sub(r"[^\w\u4e00-\u9fa5.-]", "-", text)
        slug = re.sub(r"-+", "-", slug).strip("-")
        if not slug:
            slug = "feed"
        # 限制长度
        if len(slug) > 50:
            slug = slug[:50]
        return slug.lower()

    def _slugify_from_url(self, url: str) -> str:
        """从 URL 生成 feed_id。"""
        parsed = urllib.parse.urlparse(url)
        path = parsed.path.strip("/").replace("/", "-")
        if not path:
            path = parsed.netloc.replace(".", "-")
        return self._slugify(path)

    def _add_feed(self, feed_id: str, name: str, url: str) -> Dict:
        """调用 config_writer 添加 feed。"""
        if self.writer is None:
            raise RuntimeError("未提供 project_root，无法自动添加 feed")
        return self.writer.add_rss_feed(feed_id, name, url, enabled=True, max_age_days=None)

    def _error_result(
        self, source: str, message: str, candidates: Optional[List[FeedCandidate]] = None
    ) -> DiscoveryResult:
        return DiscoveryResult(
            success=False,
            source=source,
            candidates=candidates or [],
            added=None,
            error={"code": "DISCOVERY_ERROR", "message": message},
        )
