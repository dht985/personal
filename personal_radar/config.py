"""自用版配置加载与路径管理。"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from radar.config import Config as FetcherConfig


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _read_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as fh:
        return tomllib.load(fh)


@dataclass
class PersonalConfig:
    root: Path
    settings: dict[str, Any]
    rules: dict[str, Any]

    @property
    def catalog_path(self) -> Path:
        return self.root / self.settings["paths"]["catalog"]

    @property
    def display_candidates_path(self) -> Path:
        return self.root / self.settings["paths"]["display_candidates"]

    @property
    def data_dir(self) -> Path:
        return self.root / self.settings["paths"]["data"]

    @property
    def raw_dir(self) -> Path:
        return self.root / self.settings["paths"]["raw"]

    @property
    def db_path(self) -> Path:
        return self.root / self.settings["paths"]["db"]

    @property
    def output_dir(self) -> Path:
        return self.root / self.settings["paths"]["output"]

    @property
    def latest_json_path(self) -> Path:
        return self.root / self.settings["paths"]["latest_json"]

    @property
    def digest_path(self) -> Path:
        return self.root / self.settings["paths"]["digest"]

    @property
    def dashboard_path(self) -> Path:
        return self.root / self.settings["paths"]["dashboard"]

    def ensure_dirs(self) -> None:
        for path in (self.data_dir, self.raw_dir, self.output_dir):
            path.mkdir(parents=True, exist_ok=True)

    def fetcher_config(self) -> FetcherConfig:
        """构造现有抓取器所需的最小配置，不读取展示版业务配置。"""
        return FetcherConfig(
            root=self.root,
            settings={
                "paths": {
                    "data": self.settings["paths"]["data"],
                    "raw": self.settings["paths"]["raw"],
                    # Fetcher 只依赖 raw_dir；其余路径仅用于类型完整。
                    "outbox": self.settings["paths"]["output"],
                    "catalog": self.settings["paths"]["catalog"],
                    "catalog_prev": self.settings["paths"]["catalog"],
                    "candidates": self.settings["paths"]["latest_json"],
                    "db": self.settings["paths"]["db"],
                    "szcp": self.settings["paths"]["catalog"],
                    "szcp_college": self.settings["paths"]["catalog"],
                },
                "http": self.settings["http"],
                "search": self.settings["search"],
            },
            sources=[],
            keywords={},
            scoring={},
        )


def load_personal_config(root: Path | None = None) -> PersonalConfig:
    root = (root or PROJECT_ROOT).resolve()
    config_dir = root / "config"
    return PersonalConfig(
        root=root,
        settings=_read_toml(config_dir / "personal_settings.toml"),
        rules=_read_toml(config_dir / "personal_rules.toml"),
    )

