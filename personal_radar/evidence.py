"""自用版证据模型：每条判断都保留来源、时间和原文片段。"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime
from urllib.parse import urlsplit


COMMUNITY_HOSTS = (
    "zhihu.com",
    "tieba.baidu.com",
    "csdn.net",
    "jianshu.com",
    "xiaohongshu.com",
    "bilibili.com",
    "weibo.com",
    "douban.com",
    "mp.weixin.qq.com",
)


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def host_of(url: str) -> str:
    return urlsplit(url or "").netloc.lower()


def is_community_url(url: str) -> bool:
    host = host_of(url)
    return any(host == item or host.endswith("." + item) for item in COMMUNITY_HOSTS)


def classify_source_type(
    url: str,
    *,
    fallback: str = "organizer_official",
) -> str:
    """按域名粗分来源，避免把外校校内赛当成云南大学适用规则。"""
    host = host_of(url)
    if not host:
        return fallback
    if is_community_url(url):
        return "community"
    if host == "ynu.edu.cn" or host.endswith(".ynu.edu.cn"):
        return "ynu_official"
    if host.endswith(".gov.cn"):
        return "government_official"
    if host.endswith(".edu.cn"):
        return "other_university"
    return "organizer_official"


@dataclass
class Evidence:
    competition_no: int
    kind: str
    title: str
    url: str
    snippet: str
    source_type: str
    fetched_at: str
    published_at: str | None = None
    query: str = ""
    strength: int = 1

    def as_dict(self) -> dict:
        return asdict(self)

    @property
    def authoritative(self) -> bool:
        """只有官方正文或带原文的展示版快照才参与制度性判断。"""
        if self.source_type in {"ynu_official", "government_official"}:
            return self.kind == "detail_page" or self.strength >= 3
        if self.source_type == "organizer_official":
            return self.kind == "detail_page"
        return False

    @property
    def fingerprint(self) -> str:
        payload = "\0".join(
            [
                str(self.competition_no),
                self.kind,
                self.url,
                self.title,
                self.snippet[:1200],
            ]
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def source_priority(source_type: str) -> int:
    return {
        "ynu_official": 6,
        "government_official": 5,
        "organizer_official": 4,
        "other_university": 2,
        "official_detail": 5,
        "official_page": 4,
        "display_snapshot": 3,
        "search_snippet": 2,
        "community": 2,
        "catalog": 4,
    }.get(source_type, 1)

