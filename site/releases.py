"""Select public downloads from GitHub Releases. Only the build talks to the API."""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.request import Request, urlopen

REPO = "chmuk1ch/FTB-Evolution-2-UA"
GITHUB = f"https://github.com/{REPO}"
URL = "https://chmuk1ch.github.io/FTB-Evolution-2-UA/"
VERSION = r"[0-9]+\.[0-9]+\.[0-9]+"
WARNING = re.compile(r"\[!(?:WARNING|CAUTION)\]", re.I)


def api(endpoint):
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "evolution2-ua-pages"}
    if os.getenv("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    request = Request(f"https://api.github.com/repos/{REPO}/releases{endpoint}", headers=headers)
    with urlopen(request, timeout=30) as response:
        return json.load(response)


def fetch():
    # Latest can be designated by the maintainer independently of publication order.
    latest = api("/latest")["tag_name"]
    releases = []
    page = 1
    while True:
        batch = api(f"?per_page=100&page={page}")
        if not isinstance(batch, list):
            raise ValueError("Unexpected response from Releases")
        releases.extend(batch)
        if len(batch) < 100:
            return releases, latest
        page += 1


@dataclass(frozen=True)
class Release:
    version: str
    pack: str
    minecraft: str
    loader: str
    published: datetime
    size: int
    digest: str
    changes: tuple[str, ...]
    warning: bool

    @property
    def page(self):
        return f"{GITHUB}/releases/tag/v{self.version}"

    @property
    def jar(self):
        if self.warning:
            raise ValueError("Downloads are disabled for releases with a warning")
        return f"{GITHUB}/releases/download/v{self.version}/evolution2-ua-{self.version}.jar"

    @property
    def date(self):
        return self.published.date().isoformat()


def plain(line):
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", line.replace("**", "").replace("\x60", "")).strip()


def notes(body, warning):
    if warning:
        message = next((plain(s.lstrip("> ")) for s in body.splitlines()
                        if s.startswith(">") and plain(s[1:]) and not WARNING.search(s)), "")
        return (re.split(r"(?<=[.!?])\s+", message)[0] or "Прочитай застереження до випуску.",)
    for section in re.split(r"^## +", body, flags=re.M)[1:]:
        heading, _, text = section.partition("\n")
        if not re.match(r"Що (змін|онов|є|було)|Змін|Виправ|Онов|Додан|Нове", heading, re.I):
            continue
        entries = [plain(line[2:]) for line in text.splitlines() if line.startswith(("- ", "* "))]
        if entries:
            return tuple(entries[:3])
        # Some hotfixes describe the change in the heading and prose instead of bullets.
        sentences = re.split(r"(?<=[.!?])\s+", plain(" ".join(text.splitlines())))
        detail = next((s for s in sentences if s.startswith(("Тепер ", "Додано ", "Виправлено "))), "")
        if re.match(r"Виправ|Онов|Додан", heading, re.I):
            return tuple(filter(None, (plain(heading).rstrip(".") + ".", detail)))
        if sentences[0]:
            return tuple(sentences[:2])
    return ()


def unique(pattern, text, label):
    values = set(re.findall(pattern, text))
    if len(values) != 1:
        raise ValueError(f"Missing or ambiguous {label}")
    return values.pop()


def parse(raw):
    tag = raw["tag_name"]
    if raw["draft"] is not False or raw["prerelease"] is not False or not re.fullmatch("v" + VERSION, tag):
        raise ValueError("Not a published stable version")
    version = tag[1:]
    title = plain(raw["name"])
    match = re.fullmatch(rf"Evolution 2 UA ({VERSION})(?:(?: для | · )FTB Evolution 2 ({VERSION}))?", title)
    if not match or match[1] != version:
        raise ValueError("Title and tag do not match")

    body = raw["body"].replace("\r\n", "\n").strip()
    # Parse only explicit declarations, never incidental references to older packs
    # in migration instructions, the changelog, or quoted GitHub alerts.
    sections = re.split(r"^## +", body, flags=re.M)
    intro = "\n".join(s for s in sections[0].splitlines() if not s.lstrip().startswith(">")).strip()
    header = plain(intro.split("\n\n")[0])
    for section in sections[1:]:
        if section.startswith("Сумісність\n"):
            header += "\n" + plain(section.split("\n", 1)[1].strip().split("\n\n")[0])
    if "\n\n**Сумісність**" in intro:
        header += "\n" + plain(intro.split("\n\n**Сумісність**", 1)[1].split("\n\n")[0])
    if set(re.findall(rf"Evolution 2 UA ({VERSION})\b", header)) - {version}:
        raise ValueError("Conflicting localization versions")
    pack = unique(rf"FTB Evolution 2 ({VERSION})(?![\w-]|\.\d)", header, "pack version")
    if match[2] and match[2] != pack:
        raise ValueError("Contradictory pack versions")
    minecraft = unique(rf"Minecraft(?: Java Edition)? ({VERSION})(?![\w-]|\.\d)", header, "Minecraft version")
    loader = unique(rf"NeoForge ({VERSION}\.\d+)(?![\w-]|\.\d)", header, "NeoForge version")
    mentioned = set(re.findall(rf"(?<![.0-9]){VERSION}(?:\.\d+)?(?!\.\d)", header))
    if mentioned - {version, pack, minecraft, loader}:
        raise ValueError("Unexplained version in compatibility declaration")
    if not loader.startswith(minecraft + "."):
        raise ValueError("Inconsistent Minecraft and NeoForge versions")

    filename = f"evolution2-ua-{version}.jar"
    jars = [a for a in raw["assets"] if a["name"].lower().endswith(".jar")]
    if len(jars) != 1 or jars[0]["name"] != filename:
        raise ValueError("Expected one version-matched JAR")
    asset = jars[0]
    if asset["state"] != "uploaded" or type(asset["size"]) is not int or asset["size"] <= 0:
        raise ValueError("Upload is incomplete")
    published = datetime.fromisoformat(raw["published_at"].replace("Z", "+00:00"))
    if published.tzinfo is None:
        raise ValueError("Missing publication timezone")
    digest = unique(r"(?i)SHA-256\s*:?\s*([a-f0-9]{64})\b", plain(body), "SHA-256").lower()
    if asset["digest"] != "sha256:" + digest:
        raise ValueError("GitHub digest differs from release notes")
    warning = bool(WARNING.search(body))
    result = Release(version, pack, minecraft, loader, published.astimezone(timezone.utc),
                     asset["size"], digest, notes(body, warning), warning)
    if asset["browser_download_url"] != f"{result.page.replace('/tag/', '/download/')}/{filename}":
        raise ValueError("Unexpected download URL")
    return result


def select(raw_releases, latest):
    releases = []
    for raw in raw_releases:
        if raw.get("draft") or raw.get("prerelease"):
            continue
        try:
            releases.append(parse(raw))
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            print(f"Skipping release {raw.get('id', '?')}: {exc}", file=sys.stderr)
    releases.sort(key=lambda r: r.published, reverse=True)
    available = [r for r in releases if not r.warning]
    if not available:
        raise ValueError("No verified download. Keep the existing Pages deployment.")
    current = next((r for r in available if "v" + r.version == latest), available[0])
    return current, [r for r in releases if r != current]
