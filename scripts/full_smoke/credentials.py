"""凭据收集：JSON／Markdown／交互粘贴；空系统视为跳过。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from real_verification.common import load_credential_sections


SYSTEM_IDS = (
    ("flight-portal", "飞行门户"),
    ("caac-fsop", "菊芳／局方"),
    ("oa", "OA"),
    ("soc", "SOC"),
)

# Markdown 段落名 → 账号池 systemId
SECTION_TO_SYSTEM = {
    "ieb": "flight-portal",
    "caac": "caac-fsop",
    "oa": "oa",
    "soc": "soc",
}


def normalize_cookie_text(raw: str) -> str:
    text = str(raw or "").strip()
    if not text:
        return ""
    # 允许整段 cURL：抽出 -b / --cookie / Cookie: 后的值
    curl_cookie = re.search(
        r"(?is)(?:^|\s)(?:-b|--cookie)\s+(?:'([^']+)'|\"([^\"]+)\"|(\S+))",
        text,
    )
    if curl_cookie:
        return next(group for group in curl_cookie.groups() if group).strip()
    header = re.search(r"(?im)^Cookie:\s*(.+)$", text)
    if header:
        return header.group(1).strip()
    return text


def load_credentials_file(path: Path) -> dict[str, str]:
    text = path.read_text(encoding="utf-8")
    stripped = text.strip()
    if stripped.startswith("{"):
        payload = json.loads(stripped)
        if not isinstance(payload, dict):
            raise ValueError("凭据 JSON 根节点必须是对象")
        # 支持账号池 bundle
        if payload.get("format") == "csn2api-cookie-bundle":
            systems = payload.get("systems")
            if not isinstance(systems, list):
                raise ValueError("bundle.systems 无效")
            result: dict[str, str] = {}
            for item in systems:
                if not isinstance(item, dict):
                    continue
                system_id = str(item.get("systemId", "") or "").strip()
                credentials = normalize_cookie_text(str(item.get("credentials", "") or ""))
                if system_id and credentials:
                    result[system_id] = credentials
            return result
        # 扁平 { "flight-portal": "..." }
        alias = {
            "ieb": "flight-portal",
            "portal": "flight-portal",
            "flight-portal": "flight-portal",
            "caac": "caac-fsop",
            "caac-fsop": "caac-fsop",
            "菊芳": "caac-fsop",
            "oa": "oa",
            "soc": "soc",
        }
        result = {}
        for key, value in payload.items():
            system_id = alias.get(str(key).strip())
            credentials = normalize_cookie_text(str(value or ""))
            if system_id and credentials:
                result[system_id] = credentials
        return result

    # Markdown／cookie.txt 段落
    sections = load_credential_sections(path)
    result = {}
    for section_id, system_id in SECTION_TO_SYSTEM.items():
        credentials = normalize_cookie_text(sections.get(section_id, ""))
        if credentials:
            result[system_id] = credentials
    return result


def prompt_line(label: str) -> str:
    try:
        return input(label).strip()
    except EOFError:
        return ""


def prompt_yes_no(question: str, *, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    answer = prompt_line(f"{question} [{hint}]：").lower()
    if not answer:
        return default
    return answer in {"y", "yes", "是", "需要", "要"}


def collect_credentials_interactive() -> dict[str, str]:
    print("凭据：有则测，无则跳过。可先给 JSON／Markdown 路径，直接回车改为逐系统粘贴。")
    path_text = prompt_line("凭据文件路径（可空）：")
    if path_text:
        path = Path(path_text).expanduser()
        if not path.is_file():
            raise FileNotFoundError(f"凭据文件不存在：{path}")
        return load_credentials_file(path)

    result: dict[str, str] = {}
    print("逐系统粘贴 Cookie 或含 Cookie 的 cURL；该系统直接回车=跳过。")
    for system_id, label in SYSTEM_IDS:
        raw = prompt_line(f"{label} ({system_id})：")
        credentials = normalize_cookie_text(raw)
        if credentials:
            result[system_id] = credentials
    return result
