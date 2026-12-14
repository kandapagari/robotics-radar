from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


def find_project_root(start: Path | None = None) -> Path:
    env_root = os.environ.get("RADAR_PROJECT_ROOT")
    if env_root:
        return Path(env_root).expanduser().resolve()
    cur = (start or Path.cwd()).resolve()
    for candidate in [cur, *cur.parents]:
        if (candidate / "config" / "bottlenecks.yaml").exists():
            return candidate
    # Fallback to package parent (src/robotics_radar/config.py -> repo root)
    pkg_root = Path(__file__).resolve().parents[2]
    if (pkg_root / "config" / "bottlenecks.yaml").exists():
        return pkg_root
    raise FileNotFoundError(
        "Could not locate robotics-radar project root containing config/bottlenecks.yaml. "
        "Run from the project directory or set RADAR_PROJECT_ROOT."
    )


@dataclass
class Bottleneck:
    id: str
    name: str
    category: str
    description: str
    why_it_matters: str
    robotics_terms: list[str]
    cross_domain_primitives: list[str]


@dataclass
class JurorConfig:
    id: str
    display_name: str
    family: str
    provider: str
    base_url_env: str
    default_base_url: str
    api_key_env: str
    model: str
    temperature: float = 0.2
    max_tokens: int = 1800
    timeout_seconds: int = 120
    enabled: bool = True

    @property
    def base_url(self) -> str:
        raw = os.environ.get(self.base_url_env) or self.default_base_url
        return raw.rstrip("/")

    @property
    def api_key(self) -> str:
        key = os.environ.get(self.api_key_env, "").strip()
        if not key:
            raise RuntimeError(
                f"Missing API key for juror '{self.id}': set environment variable "
                f"{self.api_key_env} (e.g., in .env)."
            )
        return key


@dataclass
class RadarConfig:
    root: Path
    db_path: Path
    sources: dict[str, Any] = field(default_factory=dict)
    bottlenecks: list[Bottleneck] = field(default_factory=list)
    jurors: list[JurorConfig] = field(default_factory=list)
    resource_profile: dict[str, Any] = field(default_factory=dict)

    def enabled_jurors(self) -> list[JurorConfig]:
        return [j for j in self.jurors if j.enabled]

    def bottleneck_map(self) -> dict[str, Bottleneck]:
        return {b.id: b for b in self.bottlenecks}


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise FileNotFoundError(f"Required config file not found: {path}")
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Config file {path} must contain a YAML mapping.")
    return data


def resolve_config_path(root: Path, filename: str) -> Path:
    """Prefer config/<stem>.local<suffix> when present, otherwise config/<filename>."""
    base = root / "config" / filename
    local = base.with_name(f"{base.stem}.local{base.suffix}")
    return local if local.exists() else base


def load_config(project_root: Path | None = None) -> RadarConfig:
    root = find_project_root(project_root)
    load_dotenv(root / ".env", override=False)

    db_override = os.environ.get("RADAR_DB_PATH")
    if db_override:
        db_path = Path(db_override).expanduser()
        if not db_path.is_absolute():
            db_path = (root / db_path).resolve()
    else:
        db_path = root / "data" / "radar.db"

    sources = _load_yaml(root / "config" / "sources.yaml")
    bottlenecks_raw = _load_yaml(root / "config" / "bottlenecks.yaml")
    jurors_raw = _load_yaml(resolve_config_path(root, "jurors.yaml"))
    resource_profile = _load_yaml(resolve_config_path(root, "resource_profile.yaml"))

    bottlenecks = [
        Bottleneck(
            id=b["id"],
            name=b["name"],
            category=b["category"],
            description=b["description"],
            why_it_matters=b["why_it_matters"],
            robotics_terms=list(b.get("robotics_terms", [])),
            cross_domain_primitives=list(b.get("cross_domain_primitives", [])),
        )
        for b in bottlenecks_raw.get("bottlenecks", [])
    ]

    jurors = [
        JurorConfig(
            id=j["id"],
            display_name=j["display_name"],
            family=j["family"],
            provider=j["provider"],
            base_url_env=j["base_url_env"],
            default_base_url=j["default_base_url"],
            api_key_env=j["api_key_env"],
            model=j["model"],
            temperature=float(j.get("temperature", 0.2)),
            max_tokens=int(j.get("max_tokens", 1800)),
            timeout_seconds=int(j.get("timeout_seconds", 120)),
            enabled=bool(j.get("enabled", True)),
        )
        for j in jurors_raw.get("jurors", [])
    ]

    return RadarConfig(
        root=root,
        db_path=db_path,
        sources=sources,
        bottlenecks=bottlenecks,
        jurors=jurors,
        resource_profile=resource_profile,
    )
