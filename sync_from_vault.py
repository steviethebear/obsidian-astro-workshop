#!/usr/bin/python3
"""sync_from_vault.py: sync publishable content from an Obsidian vault into Astro.

Strictly read-only on the vault. Reads `vaultPath` from `site.config.json`
(override anytime with `VAULT_PATH=/path/to/vault`).

Copies only allowlisted folders and privacy.md:
  - ✨ About/      -> src/content/about/
  - 🎯 Projects/   -> src/content/projects/
  - ✍️ Writing/    -> src/content/writing/
  - 🗂️ Notes/      -> src/content/notes/
  - privacy.md     -> src/content/pages/
  - Assets/        -> src/content/_assets/ (sanitized names) & public/assets/ (original names)

Usage: /usr/bin/python3 sync_from_vault.py [--dry-run]
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

REPO_ROOT = Path(__file__).resolve().parent
SITE_CONFIG_PATH = REPO_ROOT / "site.config.json"


def load_site_config() -> dict[str, object]:
    if SITE_CONFIG_PATH.is_file():
        return json.loads(SITE_CONFIG_PATH.read_text(encoding="utf-8"))
    return {}


SITE_CONFIG = load_site_config()
VAULT_CFG = SITE_CONFIG.get("vault", {}) if isinstance(SITE_CONFIG.get("vault"), dict) else {}


def resolve_vault_path() -> Path:
    env_override = os.environ.get("VAULT_PATH", "").strip()
    if env_override:
        p = Path(env_override).expanduser()
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()
    configured = str(SITE_CONFIG.get("vaultPath", "")).strip()
    if configured:
        p = Path(configured).expanduser()
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()
    return (REPO_ROOT / "sample-vault").resolve()


VAULT = resolve_vault_path()
CONTENT_ROOT = REPO_ROOT / "src" / "content"
CONTENT_ASSETS = CONTENT_ROOT / "_assets"
PUBLIC_DIR = REPO_ROOT / "public"
PUBLIC_ASSETS = PUBLIC_DIR / "assets"
REDIRECTS_PATH = PUBLIC_DIR / "_redirects"
DATES_MANIFEST = REPO_ROOT / "published-dates.json"

_DEFAULT_FOLDERS = {
    "about": "✨ About",
    "projects": "🎯 Projects",
    "writing": "✍️ Writing",
    "notes": "🗂️ Notes",
}
_CONFIG_FOLDERS = VAULT_CFG.get("folders", _DEFAULT_FOLDERS) if isinstance(VAULT_CFG.get("folders"), dict) else _DEFAULT_FOLDERS
def _norm(value: str) -> str:
    return unicodedata.normalize("NFC", value)


FOLDER_MAP: list[tuple[str, str]] = [
    (_norm(str(folder).strip("/")), str(section).strip())
    for section, folder in _CONFIG_FOLDERS.items()
    if str(folder).strip() and str(section).strip()
]

_DEFAULT_STANDALONE = {"privacy.md": "pages"}
_CONFIG_STANDALONE = (
    VAULT_CFG.get("standaloneFiles", _DEFAULT_STANDALONE)
    if isinstance(VAULT_CFG.get("standaloneFiles"), dict)
    else _DEFAULT_STANDALONE
)
STANDALONE_FILES: list[tuple[str, str]] = [
    (_norm(str(file_path).strip("/")), str(section).strip())
    for file_path, section in _CONFIG_STANDALONE.items()
    if str(file_path).strip() and str(section).strip()
]

ASSETS_DIR_NAME = _norm(str(VAULT_CFG.get("assetsDir", "Assets")).strip("/")) or "Assets"
NOTES_OVERVIEW_PATH = _norm(
    str(VAULT_CFG.get("notesOverview", f"{_CONFIG_FOLDERS.get('notes', '🗂️ Notes')}/Overview.md")).strip("/")
)
_CONFIG_EXCLUDES = VAULT_CFG.get("excludeDirs")
EXCLUDED_DIRS = (
    {_norm(str(d)) for d in _CONFIG_EXCLUDES}
    if isinstance(_CONFIG_EXCLUDES, list)
    else {"_archive", "_inbox", "_substack", "Templates", ".obsidian", ".git"}
)
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".avif"}

DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
DIMENSION_RE = re.compile(r"^\d+(?:x\d+)?$", re.IGNORECASE)
TAG_LINE_RE = re.compile(r"^(?:#[A-Za-z0-9/_-]+(?:\s+|$))+$")
TAG_TOKEN_RE = re.compile(r"#([A-Za-z0-9/_-]+)")
CODE_SPAN_RE = re.compile(r"(`+)(.+?)\1")
COMMENT_RE = re.compile(r"%%.*?%%", re.DOTALL)
EMBED_RE = re.compile(
    r"!\[\[([^\]|#\\]+)(?:\\)?(?:#([^\]|\\]*))?(?:\\)?(?:\|([^\]]*))?\]\]"
)
WIKILINK_RE = re.compile(
    r"(?<!!)\[\[([^\]|#\\]+)?(?:\\)?(?:#([^\]|\\]*))?(?:\\)?(?:\|([^\]]*))?\]\]"
)
MD_LINK_RE = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)\)")
SOURCE_LINK_RE = re.compile(
    r"\[([^\]]+)\]\((https?://[^)\s]+)\)|(https?://[^\s<>]+)"
)
CONN_BULLET_RE = re.compile(
    r"^\s*-\s+(?:\[([^\]]+)\]\((/[^)\s]*)\)|(.+?))(?:\s+[—–-]\s+(.*))?$"
)


def nfc(value: str) -> str:
    return unicodedata.normalize("NFC", value)


def assert_safe_target(path: Path) -> None:
    """Guarantee we never write or delete outside REPO_ROOT or inside VAULT."""
    resolved = path.resolve()
    repo_resolved = REPO_ROOT.resolve()
    vault_resolved = VAULT.resolve()
    try:
        resolved.relative_to(repo_resolved)
    except ValueError as exc:
        raise RuntimeError(f"Refusing to touch path outside repo root: {resolved}") from exc
    if resolved == vault_resolved or str(resolved).startswith(str(vault_resolved) + "/"):
        raise RuntimeError(f"Refusing to touch path inside vault: {resolved}")


def is_excluded_name(name: str) -> bool:
    name_nfc = nfc(name)
    if name_nfc in EXCLUDED_DIRS or name_nfc == ".DS_Store" or name_nfc == "CLAUDE.md":
        return True
    if name_nfc.endswith(".base"):
        return True
    if name_nfc.endswith(" 2"):
        return True
    if re.search(r" 2\.[^./]+$", name_nfc):
        return True
    return False


def slugify_text(text: str) -> str:
    text = nfc(text).lower()
    text = text.replace("→", "to").replace("&", "and")
    text = re.sub(r"['’]", "", text)
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def slugify_heading(heading: str) -> str:
    return slugify_text(heading)


def strip_leading_emoji(segment: str) -> str:
    """Strip leading emoji/symbol/variation-selector/space characters from a folder name."""
    seg = nfc(segment)
    idx = 0
    while idx < len(seg):
        ch = seg[idx]
        cat = unicodedata.category(ch)
        if ch.isspace() or cat.startswith(("S", "M", "C")):
            idx += 1
        else:
            break
    return seg[idx:].strip() or seg.strip()


def quartz_slug(rel_no_ext: str) -> str:
    s = nfc(rel_no_ext).lower().replace(" ", "-").replace("&", "-and-")
    s = re.sub(r"[?#%:\"]", "", s)
    return s


def sanitize_asset_name(filename: str) -> str:
    """Create a space-free filename for src/content/_assets/ while keeping extension."""
    p = Path(nfc(filename))
    stem = re.sub(r"\s+", "-", p.stem.strip())
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", stem)
    stem = re.sub(r"-{2,}", "-", stem).strip("-") or "asset"
    return f"{stem}{p.suffix.lower()}"


def extract_frontmatter(raw: str) -> tuple[dict[str, object], str]:
    """Parse a subset of YAML frontmatter (scalars and simple lists) using stdlib only."""
    text = raw.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---", 4)
    if end == -1:
        return {}, text
    fm_block = text[4:end]
    after = text[end + 4 :]
    if after.startswith("\n"):
        after = after[1:]

    data: dict[str, object] = {}
    current_list_key: str | None = None

    for raw_line in fm_block.split("\n"):
        line = raw_line
        if "\t" in line:
            stripped_leading = line.lstrip(" \t")
            prefix = line[: len(line) - len(stripped_leading)].replace("\t", "  ")
            line = prefix + stripped_leading

        if not line.strip() or line.strip().startswith("#"):
            continue

        list_match = re.match(r"^\s+-\s+(.*)$", line)
        if list_match and current_list_key:
            val = _parse_scalar(list_match.group(1).strip())
            lst = data.setdefault(current_list_key, [])
            if isinstance(lst, list):
                lst.append(val)
            continue

        kv_match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not kv_match:
            current_list_key = None
            continue

        key, raw_val = kv_match.group(1), kv_match.group(2).strip()
        if raw_val == "":
            data[key] = []
            current_list_key = key
        elif raw_val.startswith("[") and raw_val.endswith("]"):
            inner = raw_val[1:-1].strip()
            data[key] = [_parse_scalar(x.strip()) for x in inner.split(",") if x.strip()] if inner else []
            current_list_key = None
        else:
            data[key] = _parse_scalar(raw_val)
            current_list_key = None

    return data, after


def _parse_scalar(val: str) -> object:
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    return val


def parse_date_value(val: object) -> str | None:
    if not val:
        return None
    m = DATE_RE.search(str(val))
    return m.group(1) if m else None


def load_vault_git_dates(vault: Path) -> tuple[dict[str, list[str]], dict[str, str]]:
    """Query vault git history once for exact-path [earliest, latest] and moved historical stems."""
    exact: dict[str, list[str]] = {}
    historical_by_stem: dict[str, str] = {}

    if not (vault / ".git").exists():
        return exact, historical_by_stem

    proc = subprocess.run(
        [
            "git",
            "-c",
            "core.quotepath=false",
            "-C",
            str(vault),
            "log",
            "--name-only",
            "--format=@@%aI\t%s",
            "--diff-filter=AMR",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return exact, historical_by_stem

    cur_date: str | None = None

    for line in proc.stdout.splitlines():
        if line.startswith("@@"):
            parts = line[2:].split("\t", 1)
            cur_date = parts[0][:10]
            continue
        if not cur_date:
            continue
        rel = nfc(line.strip())
        if not rel:
            continue

        if rel not in exact:
            exact[rel] = [cur_date, cur_date]
        else:
            exact[rel][0] = cur_date

    return exact, historical_by_stem


def load_dates_manifest() -> dict[str, dict[str, str]]:
    if not DATES_MANIFEST.exists():
        return {}
    raw = json.loads(DATES_MANIFEST.read_text(encoding="utf-8"))
    out: dict[str, dict[str, str]] = {}
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict) and isinstance(v.get("published"), str):
                out[k] = {
                    "published": v["published"],
                    "source": str(v.get("source", "manifest")),
                }
    return out


def save_dates_manifest(manifest: dict[str, dict[str, str]]) -> None:
    assert_safe_target(DATES_MANIFEST)
    ordered = {k: manifest[k] for k in sorted(manifest.keys())}
    DATES_MANIFEST.write_text(
        json.dumps(ordered, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def protect_code(body: str) -> tuple[str, list[str]]:
    """Temporarily replace fenced code blocks and inline code spans with placeholders."""
    store: list[str] = []

    def stash(text: str) -> str:
        token = f"\x00CODEBLOCK{len(store)}\x00"
        store.append(text)
        return token

    lines = body.split("\n")
    out_lines: list[str] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^(\s*)(`{3,}|~{3,})", lines[i])
        if m:
            fence = m.group(2)
            fence_char = fence[0]
            fence_len = len(fence)
            block_lines = [lines[i]]
            i += 1
            while i < len(lines):
                block_lines.append(lines[i])
                close = re.match(
                    rf"^\s*{re.escape(fence_char)}{{{fence_len},}}\s*$",
                    lines[i],
                )
                i += 1
                if close:
                    break
            out_lines.append(stash("\n".join(block_lines)))
        else:
            out_lines.append(lines[i])
            i += 1

    text = "\n".join(out_lines)
    text = CODE_SPAN_RE.sub(lambda mm: stash(mm.group(0)), text)
    return text, store


def restore_code(text: str, store: list[str]) -> str:
    for idx, val in enumerate(store):
        text = text.replace(f"\x00CODEBLOCK{idx}\x00", val)
    return text


def strip_obsidian_comments(text: str) -> tuple[str, int]:
    """Strip %% ... %% Obsidian comments and collapse excess blank lines."""
    count = 0

    def repl(_m: re.Match[str]) -> str:
        nonlocal count
        count += 1
        return ""

    cleaned = COMMENT_RE.sub(repl, text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned, count


def extract_trailing_tags(body: str) -> tuple[str, list[str]]:
    """Extract a trailing `#tag-one #tag-two` line and optional preceding `---` divider."""
    lines = body.split("\n")
    end_idx = len(lines) - 1
    while end_idx >= 0 and not lines[end_idx].strip():
        end_idx -= 1
    if end_idx < 0:
        return body, []

    last_line = lines[end_idx].strip()
    if not TAG_LINE_RE.match(last_line):
        return body, []

    tags = TAG_TOKEN_RE.findall(last_line)
    new_lines = lines[:end_idx]

    prev_idx = len(new_lines) - 1
    while prev_idx >= 0 and not new_lines[prev_idx].strip():
        prev_idx -= 1
    if prev_idx >= 0 and new_lines[prev_idx].strip() == "---":
        new_lines = new_lines[:prev_idx]

    return "\n".join(new_lines).rstrip() + "\n", tags


def _format_emphasis(escaped: str) -> str:
    escaped = re.sub(r"\*\*([^*\n]+)\*\*", r"<strong>\1</strong>", escaped)
    escaped = re.sub(r"\*([^*\n]+)\*", r"<em>\1</em>", escaped)
    return escaped


def format_source_html(raw_source: str) -> str:
    """Convert bibliographic source text (markdown links, bare URLs, *italics*, **bold**) into XSS-safe HTML."""
    links_store: list[str] = []

    def stash_link(m: re.Match[str]) -> str:
        if m.group(1) is not None and m.group(2) is not None:
            safe_label = _format_emphasis(html.escape(m.group(1)))
            safe_href = html.escape(m.group(2), quote=True)
            tag = f'<a href="{safe_href}" target="_blank" rel="noopener noreferrer">{safe_label}</a>'
            token = f"\x00SRCLINK{len(links_store)}\x00"
            links_store.append(tag)
            return token

        url = m.group(3)
        trailing = ""
        while url and url[-1] in ".,;:!?)":
            trailing = url[-1] + trailing
            url = url[:-1]
        if not url:
            return trailing
        safe_url = html.escape(url, quote=True)
        display = html.escape(url)
        tag = f'<a href="{safe_url}" target="_blank" rel="noopener noreferrer">{display}</a>'
        token = f"\x00SRCLINK{len(links_store)}\x00"
        links_store.append(tag)
        return token + trailing

    # Pass 1: Extract markdown links and bare URLs so italic/bold markers spanning links never break them
    with_placeholders = SOURCE_LINK_RE.sub(stash_link, raw_source)
    # Pass 2: HTML-escape remaining text and render **bold** / *italics* around placeholders
    formatted = _format_emphasis(html.escape(with_placeholders))
    # Pass 3: Restore safe <a> HTML placeholders
    for idx, anchor_html in enumerate(links_store):
        formatted = formatted.replace(f"\x00SRCLINK{idx}\x00", anchor_html)
    return formatted.strip()


def extract_note_metadata(
    body: str,
) -> tuple[str, list[dict[str, str]], str | None]:
    """Extract trailing `---` + `**Connections:**` / `**Source:**` footer block on Working Notes."""
    lines = body.rstrip().split("\n")
    hr_indices = [idx for idx, line in enumerate(lines) if line.strip() == "---"]
    if not hr_indices:
        return body, [], None

    last_hr = hr_indices[-1]
    tail = "\n".join(lines[last_hr + 1 :]).strip()
    if "**Connections:**" not in tail and "**Source:**" not in tail:
        return body, [], None

    connections: list[dict[str, str]] = []
    source_lines: list[str] = []
    mode: str | None = None

    for raw_line in tail.splitlines():
        s = raw_line.strip()
        if not s:
            continue
        if s.startswith("**Connections:**"):
            mode = "connections"
            continue
        if s.startswith("**Source:**"):
            mode = "source"
            rest = s[len("**Source:**") :].strip()
            if rest:
                source_lines.append(rest)
            continue

        if mode == "connections":
            m = CONN_BULLET_RE.match(s)
            if m:
                if m.group(1) is not None and m.group(2) is not None:
                    connections.append(
                        {
                            "label": m.group(1).strip(),
                            "href": m.group(2).strip(),
                            "context": (m.group(4) or "").strip(),
                        }
                    )
                else:
                    connections.append(
                        {
                            "label": (m.group(3) or "").strip(),
                            "href": "",
                            "context": (m.group(4) or "").strip(),
                        }
                    )
        elif mode == "source":
            source_lines.append(s)

    if not connections and not source_lines:
        return body, [], None

    trimmed_body = "\n".join(lines[:last_hr]).rstrip() + "\n"
    source_html = format_source_html(" ".join(source_lines)) if source_lines else None
    return trimmed_body, connections, source_html


def parse_notes_clusters(
    entries: list[dict[str, object]],
    by_rel: dict[str, str],
    by_clean_rel: dict[str, str],
    by_stem: dict[str, str],
) -> tuple[dict[str, str], dict[str, int]]:
    """Parse the configured notes overview note (`vault.notesOverview`) to assign cluster names and display order."""
    clusters: dict[str, str] = {}
    order: dict[str, int] = {}
    overview = next((e for e in entries if e["rel_path"] == NOTES_OVERVIEW_PATH), None)
    if not overview:
        return clusters, order

    current_cluster: str | None = None
    idx = 0
    for raw_line in str(overview["body"]).splitlines():
        line = raw_line.strip()
        if line.startswith("## "):
            current_cluster = nfc(line[3:].strip())
            continue
        if current_cluster and line.startswith("- "):
            m = WIKILINK_RE.search(line)
            if m and m.group(1):
                t_key = nfc(m.group(1).rstrip("\\").strip()).lower()
                if t_key.endswith(".md"):
                    t_key = t_key[:-3]
                perm = by_rel.get(t_key) or by_clean_rel.get(t_key) or by_stem.get(t_key)
                if perm and perm not in clusters:
                    clusters[perm] = current_cluster
                    order[perm] = idx
                    idx += 1
    return clusters, order


def compute_reading_time(body: str) -> int:
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", body)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"```[\s\S]*?```", " ", text)
    text = re.sub(r"[#>*_`~|-]+", " ", text)
    words = [w for w in text.split() if any(ch.isalnum() for ch in w)]
    return max(1, round(len(words) / 220))


def collect_outbound_links(body: str, connections: list[dict[str, str]]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()

    def add_href(href: str) -> None:
        if not href.startswith("/") or href.startswith("//"):
            return
        if href.startswith(("/assets/", "/_assets/")):
            return
        path = href.split("#", 1)[0].split("?", 1)[0].strip("/")
        if path and path not in seen:
            seen.add(path)
            found.append(path)

    for m in MD_LINK_RE.finditer(body):
        add_href(m.group(2))
    for conn in connections:
        href = conn.get("href", "")
        if href:
            add_href(href)
    return found


def derive_description(body: str, max_len: int = 160) -> str:
    """Derive a plain-text meta description from the first prose paragraph."""
    for raw_para in re.split(r"\n\s*\n", body.strip()):
        para = raw_para.strip()
        if not para:
            continue
        if para.startswith(("#", "![", "---", "```", "~~~")):
            continue
        para = re.sub(r"(?m)^>\s*", "", para)
        para = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", para)
        para = re.sub(r"!\[[^\]]*\]\([^)]+\)", "", para)
        para = re.sub(r"[*_`]+", "", para)
        para = re.sub(r"\s+", " ", para).strip()
        if not para:
            continue
        if len(para) <= max_len:
            return para
        clipped = para[: max_len - 1]
        if " " in clipped:
            clipped = clipped.rsplit(" ", 1)[0]
        return clipped.rstrip(".,;:—-") + "…"
    return ""


def build_asset_map(vault: Path) -> tuple[dict[str, tuple[str, str]], list[Path]]:
    """Map NFC-lowercased asset filename -> (orig_name, safe_name)."""
    assets_dir = vault / ASSETS_DIR_NAME
    asset_map: dict[str, tuple[str, str]] = {}
    asset_files: list[Path] = []
    used_safe: set[str] = set()

    if not assets_dir.is_dir():
        return asset_map, asset_files

    for p in sorted(assets_dir.iterdir(), key=lambda x: nfc(x.name).lower()):
        if not p.is_file() or is_excluded_name(p.name) or p.name.startswith("."):
            continue
        orig_name = nfc(p.name)
        safe_name = sanitize_asset_name(orig_name)
        if safe_name.lower() in used_safe:
            stem = Path(safe_name).stem
            ext = Path(safe_name).suffix
            n = 2
            while f"{stem}-{n}{ext}".lower() in used_safe:
                n += 1
            safe_name = f"{stem}-{n}{ext}"
        used_safe.add(safe_name.lower())
        asset_map[orig_name.lower()] = (orig_name, safe_name)
        asset_files.append(p)

    return asset_map, asset_files


def transform_body(
    body: str,
    rel_path: str,
    by_rel: dict[str, str],
    by_clean_rel: dict[str, str],
    by_stem: dict[str, str],
    asset_map: dict[str, tuple[str, str]],
    *,
    section: str = "",
    permalink: str = "",
) -> dict[str, object]:
    """Transform an Obsidian note body into Astro-ready Markdown."""
    stashed, code_store = protect_code(body)
    no_comments, comments_stripped = strip_obsidian_comments(stashed)

    banner: str | None = None
    banner_asset: str | None = None
    strip_leading_banner = section == "writing" or permalink == "welcome"

    lines = no_comments.split("\n")
    for idx, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        lead_embed = EMBED_RE.fullmatch(stripped)
        if lead_embed:
            target = nfc(lead_embed.group(1).strip())
            fname = target.split("/")[-1]
            ext = Path(fname).suffix.lower()
            if ext in IMAGE_EXTS and fname.lower() in asset_map:
                orig_name, safe_name = asset_map[fname.lower()]
                banner = f"/assets/{orig_name}"
                banner_asset = safe_name
                if strip_leading_banner:
                    lines.pop(idx)
                    no_comments = "\n".join(lines)
        break

    missing_assets: list[dict[str, str]] = []
    unresolved_links: list[dict[str, str]] = []
    resolved_links = 0
    resolved_embeds = 0

    def resolve_wikilink(
        raw_match: str,
        target_raw: str | None,
        anchor_raw: str | None,
        alias_raw: str | None,
    ) -> str:
        nonlocal resolved_links
        target = nfc((target_raw or "").rstrip("\\").strip())
        anchor = nfc((anchor_raw or "").rstrip("\\").strip())
        alias = nfc(alias_raw.strip()) if alias_raw is not None else ""

        if not target and anchor:
            label = alias or anchor
            resolved_links += 1
            return f"[{label}](#{slugify_heading(anchor)})"

        if not target:
            return raw_match

        t_key = target.lower()
        if t_key.endswith(".md"):
            t_key = t_key[:-3]

        perm = by_rel.get(t_key) or by_clean_rel.get(t_key) or by_stem.get(t_key)
        if perm is not None:
            href = f"/{perm}" if perm else "/"
            if anchor:
                href += f"#{slugify_heading(anchor)}"
            label = alias or target.split("/")[-1]
            resolved_links += 1
            return f"[{label}]({href})"

        unresolved_links.append({"source": rel_path, "raw": raw_match, "target": target})
        return alias or target.split("/")[-1]

    def repl_embed(mm: re.Match[str]) -> str:
        nonlocal resolved_embeds
        raw_match = mm.group(0)
        target = nfc(mm.group(1).rstrip("\\").strip())
        anchor = mm.group(2)
        alias = nfc(mm.group(3).strip()) if mm.group(3) is not None else ""
        fname = target.split("/")[-1]
        ext = Path(fname).suffix.lower()

        if ext in IMAGE_EXTS:
            info = asset_map.get(fname.lower())
            if info:
                _orig_name, safe_name = info
                alt = "" if (not alias or DIMENSION_RE.match(alias)) else alias
                resolved_embeds += 1
                return f"![{alt}](../_assets/{safe_name})"
            missing_assets.append({"source": rel_path, "raw": raw_match, "target": target})
            return alias or fname

        return resolve_wikilink(raw_match, target, anchor, alias if mm.group(3) is not None else None)

    text = EMBED_RE.sub(repl_embed, no_comments)
    text = WIKILINK_RE.sub(
        lambda mm: resolve_wikilink(mm.group(0), mm.group(1), mm.group(2), mm.group(3)),
        text,
    )

    text, extracted_tags = extract_trailing_tags(text)

    connections: list[dict[str, str]] = []
    source_html: str | None = None
    if section == "notes" and permalink != "notes":
        text, connections, source_html = extract_note_metadata(text)

    outbound_links = collect_outbound_links(text, connections)
    reading_time = compute_reading_time(text)

    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    text = restore_code(text, code_store)

    return {
        "body": text,
        "banner": banner,
        "banner_asset": banner_asset,
        "extracted_tags": extracted_tags,
        "connections": connections,
        "source_html": source_html,
        "reading_time": reading_time,
        "outbound_links": outbound_links,
        "comments_stripped": comments_stripped,
        "resolved_links": resolved_links,
        "resolved_embeds": resolved_embeds,
        "unresolved_links": unresolved_links,
        "missing_assets": missing_assets,
    }


def yaml_value(val: object) -> str:
    """Serialize scalars/lists/dicts cleanly using JSON syntax (valid YAML 1.2)."""
    return json.dumps(val, ensure_ascii=False)


def render_frontmatter(fields: dict[str, object]) -> str:
    lines = ["---"]
    for key, val in fields.items():
        if val is None:
            continue
        if isinstance(val, bool):
            lines.append(f"{key}: {'true' if val else 'false'}")
        elif isinstance(val, int):
            lines.append(f"{key}: {val}")
        elif isinstance(val, list):
            lines.append(f"{key}: {yaml_value(val)}")
        else:
            lines.append(f"{key}: {json.dumps(str(val), ensure_ascii=False)}")
    lines.append("---")
    return "\n".join(lines) + "\n\n"


def build_redirects(entries: list[dict[str, object]]) -> list[str]:
    """Generate deterministic Cloudflare 301 _redirects from legacy Obsidian Publish & Quartz URLs."""
    rules: list[str] = []
    seen_sources: set[str] = set()

    for entry in entries:
        rel_no_ext = nfc(str(entry["rel_no_ext"]))
        perm = str(entry["permalink"]).strip("/")
        dest = f"/{perm}" if perm else "/"
        section = str(entry["section"])
        stem = Path(rel_no_ext).stem

        candidates = [rel_no_ext]

        for cand in candidates:
            old_variants = [
                "/" + quote(cand.replace(" ", "+"), safe="/+"),
                "/" + quote(cand, safe="/"),
                "/" + quote(quartz_slug(cand), safe="/"),
            ]
            if "'" in cand:
                old_variants.append("/" + quote(cand.replace(" ", "+"), safe="/+'"))
                old_variants.append("/" + quote(cand, safe="/'"))

            for src in old_variants:
                if src == dest or src in seen_sources or re.search(r"\s", src):
                    continue
                seen_sources.add(src)
                rules.append(f"{src} {dest} 301")

    rules.sort()
    return rules


def collect_publishable_files(vault: Path) -> list[tuple[Path, str, str]]:
    found: list[tuple[Path, str, str]] = []
    missing_required: list[str] = []

    for folder_name, section in FOLDER_MAP:
        folder = vault / folder_name
        if not folder.is_dir():
            missing_required.append(f"folder {folder_name}")
            continue
        for md in sorted(folder.rglob("*.md"), key=lambda p: nfc(str(p.relative_to(vault))).lower()):
            rel_parts = md.relative_to(vault).parts
            if any(is_excluded_name(part) for part in rel_parts):
                continue
            found.append((md, nfc(str(md.relative_to(vault))), section))

    for filename, section in STANDALONE_FILES:
        fp = vault / filename
        if fp.is_file():
            found.append((fp, nfc(filename), section))
        else:
            missing_required.append(f"standalone file {filename}")

    if not (vault / ASSETS_DIR_NAME).is_dir():
        missing_required.append(f"folder {ASSETS_DIR_NAME}")

    if missing_required:
        raise RuntimeError(
            "Aborting sync to avoid wiping published output; missing: " + ", ".join(missing_required)
        )

    return found


def clean_dir(target: Path, dry_run: bool) -> None:
    if not target.exists():
        return
    assert_safe_target(target)
    if not dry_run:
        shutil.rmtree(target)


def main() -> int:
    dry_run = "--dry-run" in sys.argv
    if not VAULT.is_dir():
        print(f"error: vault not found at {VAULT}", file=sys.stderr)
        return 1

    asset_map, asset_files = build_asset_map(VAULT)
    raw_files = collect_publishable_files(VAULT)
    git_exact, git_hist_by_stem = load_vault_git_dates(VAULT)
    manifest = load_dates_manifest()

    # Pass 1: parse frontmatter, compute canonical permalinks, titles, and link lookup maps
    entries: list[dict[str, object]] = []
    by_rel: dict[str, str] = {}
    by_clean_rel: dict[str, str] = {}
    by_stem: dict[str, str] = {}
    ambiguous_stems: set[str] = set()

    for abs_path, rel_path, section in raw_files:
        raw_text = abs_path.read_text(encoding="utf-8")
        fm, body = extract_frontmatter(raw_text)
        rel_no_ext = rel_path[:-3] if rel_path.endswith(".md") else rel_path
        stem = nfc(abs_path.stem)

        raw_perm = fm.get("permalink")
        if isinstance(raw_perm, str) and raw_perm.strip():
            permalink = nfc(raw_perm.strip()).strip("/")
        elif section == "pages":
            permalink = slugify_text(stem)
        else:
            permalink = f"{section}/{slugify_text(stem)}"

        raw_title = fm.get("title")
        if isinstance(raw_title, str) and raw_title.strip():
            title = nfc(raw_title.strip())
        elif Path(rel_path).name == "privacy.md":
            title = "Privacy Policy"
        elif stem == "Overview":
            title = section.capitalize()
        else:
            title = stem

        by_rel[rel_no_ext.lower()] = permalink
        clean_parts = [strip_leading_emoji(part) for part in Path(rel_no_ext).parts]
        clean_rel = "/".join(clean_parts).lower()
        by_clean_rel[clean_rel] = permalink

        stem_key = stem.lower()
        if stem_key in by_stem and by_stem[stem_key] != permalink:
            ambiguous_stems.add(stem_key)
        else:
            by_stem[stem_key] = permalink

        entries.append(
            {
                "abs_path": abs_path,
                "rel_path": rel_path,
                "rel_no_ext": rel_no_ext,
                "stem": stem,
                "section": section,
                "permalink": permalink,
                "output_slug": permalink.split("/")[-1],
                "title": title,
                "fm": fm,
                "body": body,
            }
        )

    for amb in ambiguous_stems:
        by_stem.pop(amb, None)

    seen_outputs: set[tuple[str, str]] = set()
    seen_permalinks: set[str] = set()
    for e in entries:
        key = (str(e["section"]), str(e["output_slug"]))
        if key in seen_outputs:
            raise RuntimeError(f"Duplicate output slug {key} for {e['rel_path']}")
        seen_outputs.add(key)
        perm = str(e["permalink"])
        if perm in seen_permalinks:
            raise RuntimeError(f"Duplicate permalink '{perm}' for {e['rel_path']}")
        seen_permalinks.add(perm)

    note_clusters, note_order = parse_notes_clusters(entries, by_rel, by_clean_rel, by_stem)

    # Pass 2: resolve dates, comments, links, embeds, metadata, tags, descriptions
    total_comments = 0
    total_links = 0
    total_embeds = 0
    total_connections = 0
    total_sources = 0
    all_unresolved: list[dict[str, str]] = []
    all_missing_assets: list[dict[str, str]] = []
    section_counts: dict[str, int] = {}

    prepared: list[dict[str, object]] = []
    for e in entries:
        abs_path = e["abs_path"]
        assert isinstance(abs_path, Path)
        rel_path = str(e["rel_path"])
        stem = str(e["stem"])
        section = str(e["section"])
        permalink = str(e["permalink"])
        fm = e["fm"]
        assert isinstance(fm, dict)

        st = abs_path.stat()
        birth_date = datetime.fromtimestamp(getattr(st, "st_birthtime", st.st_mtime)).strftime("%Y-%m-%d")
        mtime_date = datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d")

        explicit_pub = (
            parse_date_value(fm.get("published"))
            or parse_date_value(fm.get("created"))
            or parse_date_value(fm.get("createdAt"))
            or parse_date_value(fm.get("creationDate"))
        )
        if explicit_pub:
            published = explicit_pub
            pub_source = "frontmatter"
            manifest[permalink] = {"published": published, "source": pub_source}
        elif permalink in manifest:
            published = manifest[permalink]["published"]
            pub_source = manifest[permalink]["source"]
        else:
            candidates: list[tuple[str, str]] = [(birth_date, "birthtime")]
            if rel_path in git_exact:
                candidates.append((git_exact[rel_path][0], "git-exact"))
            hist_date = git_hist_by_stem.get(stem.lower())
            if hist_date:
                candidates.append((hist_date, "git-history"))
            published, pub_source = min(candidates, key=lambda pair: pair[0])
            manifest[permalink] = {"published": published, "source": pub_source}

        explicit_upd = (
            parse_date_value(fm.get("updated"))
            or parse_date_value(fm.get("modified"))
            or parse_date_value(fm.get("modificationDate"))
        )
        if explicit_upd:
            updated = explicit_upd
        else:
            upd_cands = [mtime_date]
            if rel_path in git_exact:
                upd_cands.append(git_exact[rel_path][1])
            updated = max(upd_cands)

        transformed = transform_body(
            str(e["body"]),
            rel_path,
            by_rel,
            by_clean_rel,
            by_stem,
            asset_map,
            section=section,
            permalink=permalink,
        )

        total_comments += int(transformed["comments_stripped"])  # type: ignore[arg-type]
        total_links += int(transformed["resolved_links"])  # type: ignore[arg-type]
        total_embeds += int(transformed["resolved_embeds"])  # type: ignore[arg-type]
        total_connections += len(transformed["connections"])  # type: ignore[arg-type]
        if transformed["source_html"]:
            total_sources += 1
        all_unresolved.extend(transformed["unresolved_links"])  # type: ignore[arg-type]
        all_missing_assets.extend(transformed["missing_assets"])  # type: ignore[arg-type]

        tags: list[str] = []
        raw_tags = fm.get("tags")
        if isinstance(raw_tags, list):
            for t in raw_tags:
                ts = str(t).lstrip("#").strip()
                if ts and ts not in tags:
                    tags.append(ts)
        for t in transformed["extracted_tags"]:  # type: ignore[union-attr]
            if t not in tags:
                tags.append(t)

        cssclasses: list[str] = []
        raw_css = fm.get("cssclasses")
        if isinstance(raw_css, list):
            cssclasses = [str(c).strip() for c in raw_css if str(c).strip()]
        elif isinstance(raw_css, str) and raw_css.strip():
            cssclasses = [raw_css.strip()]

        description = (
            str(fm["description"]).strip()
            if isinstance(fm.get("description"), str) and str(fm["description"]).strip()
            else derive_description(str(transformed["body"]))
        )

        out_fm: dict[str, object] = {
            "title": str(e["title"]),
            "permalink": permalink,
            "section": section,
            "published": published,
        }
        if updated > published:
            out_fm["updated"] = updated
        if isinstance(fm.get("featured"), bool):
            out_fm["featured"] = fm["featured"]
        out_fm["tags"] = tags
        out_fm["cssclasses"] = cssclasses
        if transformed["banner"]:
            out_fm["banner"] = transformed["banner"]
        if transformed["banner_asset"]:
            out_fm["bannerAsset"] = transformed["banner_asset"]
        if description:
            out_fm["description"] = description
        out_fm["readingTime"] = int(transformed["reading_time"])  # type: ignore[arg-type]
        out_fm["outboundLinks"] = transformed["outbound_links"]
        if section == "notes" and permalink != "notes":
            if permalink in note_clusters:
                out_fm["cluster"] = note_clusters[permalink]
            if permalink in note_order:
                out_fm["clusterOrder"] = note_order[permalink]
            out_fm["connections"] = transformed["connections"]
            if transformed["source_html"]:
                out_fm["sourceHtml"] = transformed["source_html"]
        out_fm["sourcePath"] = rel_path

        out_path = CONTENT_ROOT / section / f"{e['output_slug']}.md"
        prepared.append(
            {
                "section": section,
                "permalink": permalink,
                "out_path": out_path,
                "content": render_frontmatter(out_fm) + str(transformed["body"]),
            }
        )
        section_counts[section] = section_counts.get(section, 0) + 1

    redirects = build_redirects(entries)

    # Copy only assets actually referenced by published pages, templates, or site.config.json
    from urllib.parse import unquote
    referenced_safe_assets: set[str] = set()
    referenced_orig_assets: set[str] = set()
    for item in prepared:
        body_text = str(item["content"])
        for m in re.finditer(r"\.\./_assets/([^)\s\"'?#]+)", body_text):
            referenced_safe_assets.add(nfc(unquote(m.group(1))).lower())
        for m in re.finditer(r"(?<![A-Za-z0-9._-])/assets/([^)\s\"'?#]+)", body_text):
            ref = nfc(unquote(m.group(1))).lower()
            referenced_orig_assets.add(ref)
            referenced_safe_assets.add(ref)
        for m in re.finditer(r'^bannerAsset:\s*"([^"]+)"', body_text, re.MULTILINE):
            referenced_safe_assets.add(nfc(m.group(1)).lower())
    template_blobs: list[str] = []
    src_dir = REPO_ROOT / "src"
    if src_dir.is_dir():
        for tf in src_dir.rglob("*"):
            if not tf.is_file() or "content" in tf.relative_to(src_dir).parts:
                continue
            if tf.suffix.lower() in {".astro", ".ts", ".js", ".mjs", ".css", ".json"}:
                template_blobs.append(tf.read_text(encoding="utf-8", errors="ignore"))
    cfg_file = REPO_ROOT / "site.config.json"
    if cfg_file.is_file():
        template_blobs.append(cfg_file.read_text(encoding="utf-8", errors="ignore"))
    combined_templates = "\n".join(template_blobs).lower()
    for orig_name, safe_name in asset_map.values():
        for candidate in (orig_name.lower(), safe_name.lower()):
            if re.search(rf"(?<![\w.\-]){re.escape(candidate)}(?![\w.\-])", combined_templates):
                referenced_orig_assets.add(orig_name.lower())
                referenced_safe_assets.add(safe_name.lower())
                break
    selected_assets = [
        src
        for src in asset_files
        if asset_map[nfc(src.name).lower()][1].lower() in referenced_safe_assets
        or asset_map[nfc(src.name).lower()][0].lower() in referenced_orig_assets
    ]

    if not dry_run:
        clean_dir(CONTENT_ROOT, dry_run=False)
        clean_dir(PUBLIC_ASSETS, dry_run=False)
        assert_safe_target(CONTENT_ASSETS)
        assert_safe_target(PUBLIC_ASSETS)
        CONTENT_ASSETS.mkdir(parents=True, exist_ok=True)
        PUBLIC_ASSETS.mkdir(parents=True, exist_ok=True)

        for src in selected_assets:
            orig_name, safe_name = asset_map[nfc(src.name).lower()]
            dst_content = CONTENT_ASSETS / safe_name
            dst_public = PUBLIC_ASSETS / orig_name
            assert_safe_target(dst_content)
            assert_safe_target(dst_public)
            shutil.copy2(src, dst_content)
            shutil.copy2(src, dst_public)

        for item in prepared:
            out_path = item["out_path"]
            assert isinstance(out_path, Path)
            assert_safe_target(out_path)
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(str(item["content"]), encoding="utf-8")

        assert_safe_target(REDIRECTS_PATH)
        REDIRECTS_PATH.parent.mkdir(parents=True, exist_ok=True)
        REDIRECTS_PATH.write_text("\n".join(redirects) + "\n", encoding="utf-8")

        save_dates_manifest(manifest)

        # Clear Astro's content store cache so renamed/removed notes never trigger Duplicate id warnings
        astro_store = REPO_ROOT / ".astro" / "data-store.json"
        if astro_store.is_file():
            assert_safe_target(astro_store)
            astro_store.unlink()

    mode = "dry-run" if dry_run else "synced"
    print(f"{mode}: {len(prepared)} markdown pages, {len(selected_assets)} assets")
    print("sections:", ", ".join(f"{k}={v}" for k, v in sorted(section_counts.items())))
    print(
        f"comments stripped: {total_comments}, "
        f"wikilinks resolved: {total_links}, image embeds resolved: {total_embeds}"
    )
    print(f"note metadata extracted: {total_connections} connections, {total_sources} sources, {len(note_clusters)} clustered notes")
    print(f"unresolved visible links: {len(all_unresolved)}")
    for u in all_unresolved:
        print(f"  UNRESOLVED: {u['source']} -> {u['raw']} (target={u['target']})")
    print(f"missing assets: {len(all_missing_assets)}")
    for m in all_missing_assets:
        print(f"  MISSING ASSET: {m['source']} -> {m['raw']} (target={m['target']})")
    print(f"redirects generated: {len(redirects)}")
    print(f"dates manifest entries: {len(manifest)}")
    if ambiguous_stems:
        print("ambiguous bare stems (resolved by path only):", sorted(ambiguous_stems))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
