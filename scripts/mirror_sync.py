#!/usr/bin/env python3
"""Sync an upstream skill into <repo>/<skill-dir>/ and publish it.

Subcommands
  sync     fetch the upstream, normalize it, mirror it into the skill directory,
           detect real content changes, and optionally commit / tag / push
  package  build release assets (original archive or normalized zip + SHA256SUMS.txt)
  notes    render release notes for a tag

Configuration is read from the environment first, then from <repo-root>/.env,
then from the built-in defaults. A missing .env is normal and is not an error.

Exit codes: 0 success (with or without changes), 1 runtime failure,
2 usage or configuration error.

Standard library only; requires Python 3.9+ and git.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2

SCRIPT_VERSION = "1.0.0"
META_NAME = "upstream-meta.json"
CACHE_DIR = ".mirror-cache"
INBOX_DIR = "inbox"
# Packaging junk that must never reach the mirror, plus a nested .git, which git
# would record as a gitlink instead of the skill's files.
JUNK_NAMES = {"__MACOSX", ".DS_Store", "Thumbs.db", ".git"}
# A lone directory with one of these names is a skill's own sub-directory,
# not a wrapper to strip.
SKILL_SUBDIRS = {"scripts", "references", "assets", "agents"}
SENSITIVE_QUERY_RE = re.compile(
    r"(token|key|secret|password|passwd|sig|signature|auth|credential|session)", re.I
)
VERSION_RE = re.compile(r"^[vV]?\d+(?:\.\d+)*(?:[-+][0-9A-Za-z][0-9A-Za-z.\-+]*)?$")
SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
TRUE_VALUES = {"1", "true", "yes", "on"}
GIT_HOSTS = {"github.com", "gitlab.com", "codeberg.org", "bitbucket.org"}
ARCHIVE_SUFFIXES = (".zip", ".tar.gz", ".tgz", ".tar", ".tar.bz2", ".tar.xz")

ENV_HELP = """\
environment variables (environment wins over <repo-root>/.env):
  MIRROR_UPSTREAM_URL          upstream URL or local path (required by sync; mode D uses inbox/<file>)
  MIRROR_UPLOAD_COMMIT         commit SHA that delivered an archive uploaded to inbox/ (mode D)
  MIRROR_UPSTREAM_TYPE         archive | git | dir | file   (api is an alias of file)
  MIRROR_UPSTREAM_REF          git branch / tag / commit, or a version-like ref
  MIRROR_UPSTREAM_SUBDIR       directory inside the upstream to use as the skill root
  MIRROR_UPSTREAM_FILENAME     file name for the file type (default: SKILL.md for a SKILL.md payload, else the URL basename)
  MIRROR_UPSTREAM_TOKEN        credential; never logged, never written to metadata
  MIRROR_UPSTREAM_AUTH_HEADER  header for the credential (default: Authorization)
  MIRROR_UPSTREAM_AUTH_SCHEME  scheme for the credential (default: Bearer; empty for a raw value)
  MIRROR_UPSTREAM_ACCEPT       Accept header for the file type (e.g. application/json)
  MIRROR_MAX_BYTES             download and extraction cap in bytes (default: 536870912)
  MIRROR_MAX_FILES             maximum number of extracted files (default: 20000)
  MIRROR_TIMEOUT               per-request timeout in seconds (default: 60)
  MIRROR_FORCE_RELEASE         true to re-tag and re-release even without content changes
"""


class MirrorError(Exception):
    def __init__(self, message: str, code: int = EXIT_ERROR):
        super().__init__(message)
        self.code = code


def log(message: str) -> None:
    print(f"[mirror] {message}", file=sys.stderr, flush=True)


def use_utf8_stdio() -> None:
    """Write stdout and stderr as UTF-8 whatever the host locale says.

    The JSON result and the release notes can carry non-ASCII text (upstream file
    names, upstream content) and are read by other programs (a workflow step,
    `gh release`). On a GBK console Python would emit GBK bytes, which the reader then
    decodes as garbage or rejects.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (ValueError, OSError):
                pass


# --------------------------------------------------------------------------- config


def read_dotenv(path: Path) -> dict:
    """Parse a minimal .env file. Missing file is normal."""
    values: dict = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.lower().startswith("export "):
            line = line[7:].lstrip()
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key.strip()] = value
    return values


@dataclass
class Config:
    repo_root: Path
    upstream_url: str = ""
    upstream_type: str = ""
    upstream_ref: str = ""
    upstream_subdir: str = ""
    upstream_filename: str = ""
    upstream_token: str = ""
    auth_header: str = "Authorization"
    auth_scheme: str = "Bearer"
    accept: str = ""
    # Fixed by the repository layout: upstream content always lives in skill/, so a local
    # run and a cloud run can never disagree about where the mirror is.
    skill_dir: str = "skill"
    max_bytes: int = 512 * 1024 * 1024
    max_files: int = 20000
    timeout: float = 60.0
    force: bool = False
    upload_commit: str = ""


def safe_relpath(value: str, what: str) -> Path:
    """Return a relative path that cannot escape the directory it is joined to."""
    path = Path(value)
    if (
        not value
        or path.is_absolute()
        or "\\" in value
        or ":" in value
        or not path.parts
        or path.parts == (".",)
        or any(part == ".." for part in path.parts)
    ):
        raise MirrorError(f"{what} must be a relative path without '..': {value!r}", EXIT_USAGE)
    return path


def load_config(repo_root: Path) -> Config:
    file_env = read_dotenv(repo_root / ".env")

    def get(key: str, default: str = "") -> str:
        value = os.environ.get(key)
        if value is None or value == "":
            value = file_env.get(key)
        return default if value in (None, "") else value

    cfg = Config(repo_root=repo_root)
    cfg.upstream_url = normalize_upstream_url(get("MIRROR_UPSTREAM_URL"))
    if url_has_credential(cfg.upstream_url):
        raise MirrorError(
            "MIRROR_UPSTREAM_URL carries a credential (user info or a secret-looking query value); "
            "move it to MIRROR_UPSTREAM_TOKEN, which is never committed or logged",
            EXIT_USAGE,
        )
    cfg.upstream_type = get("MIRROR_UPSTREAM_TYPE").lower()
    cfg.upstream_ref = get("MIRROR_UPSTREAM_REF")
    cfg.upstream_subdir = get("MIRROR_UPSTREAM_SUBDIR")
    if not cfg.upstream_type and not cfg.upstream_ref and not cfg.upstream_subdir:
        tree = split_tree_url(cfg.upstream_url)
        if tree:
            cfg.upstream_type, cfg.upstream_ref, cfg.upstream_subdir = "git", tree[0], tree[1]
            log(f"tree URL: using ref={tree[0]!r} subdir={tree[1]!r}; set MIRROR_UPSTREAM_REF / MIRROR_UPSTREAM_SUBDIR to override")
    cfg.upstream_filename = get("MIRROR_UPSTREAM_FILENAME")
    cfg.upstream_token = get("MIRROR_UPSTREAM_TOKEN")
    cfg.upload_commit = get("MIRROR_UPLOAD_COMMIT")
    cfg.auth_header = get("MIRROR_UPSTREAM_AUTH_HEADER", cfg.auth_header)
    cfg.auth_scheme = get("MIRROR_UPSTREAM_AUTH_SCHEME", cfg.auth_scheme)
    cfg.accept = get("MIRROR_UPSTREAM_ACCEPT")
    cfg.force = get("MIRROR_FORCE_RELEASE", "false").lower() in TRUE_VALUES
    try:
        cfg.max_bytes = int(get("MIRROR_MAX_BYTES", str(cfg.max_bytes)))
        cfg.max_files = int(get("MIRROR_MAX_FILES", str(cfg.max_files)))
        cfg.timeout = float(get("MIRROR_TIMEOUT", str(cfg.timeout)))
    except ValueError as exc:
        raise MirrorError(f"invalid numeric setting: {exc}", EXIT_USAGE) from exc
    if cfg.max_bytes <= 0 or cfg.max_files <= 0 or cfg.timeout <= 0:
        raise MirrorError("MIRROR_MAX_BYTES, MIRROR_MAX_FILES and MIRROR_TIMEOUT must be positive", EXIT_USAGE)
    return cfg


# --------------------------------------------------------------------------- helpers


def redact_url(url: str) -> str:
    """Hide user info and secret-looking query values so a URL is safe to log and store."""
    if "://" not in url and not url.startswith("git@"):
        return url
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return "<url>"
    netloc = parts.hostname or ""
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    if parts.username or parts.password:
        netloc = f"***@{netloc}"
    query = ""
    if parts.query:
        pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        query = urllib.parse.urlencode(
            [(k, "REDACTED" if SENSITIVE_QUERY_RE.search(k) else v) for k, v in pairs]
        )
    return urllib.parse.urlunsplit((parts.scheme, netloc, parts.path, query, ""))


def url_has_credential(url: str) -> bool:
    """True when the URL itself carries a secret: user info or a secret-looking query value."""
    if "://" not in url:
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parts.username or parts.password:
        return True
    return any(SENSITIVE_QUERY_RE.search(key) for key, _ in urllib.parse.parse_qsl(parts.query, keep_blank_values=True))


def is_local(url: str) -> bool:
    if url.lower().startswith("file://"):
        return True
    if url.startswith(("/", "./", "../", "~")) or re.match(r"^[A-Za-z]:[\\/]", url):
        return True
    return "://" not in url and not url.startswith("git@") and Path(url).exists()


def local_path(url: str) -> Path:
    if url.lower().startswith("file://"):
        raw = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
        if re.match(r"^/[A-Za-z]:", raw):
            raw = raw[1:]
        return Path(raw)
    return Path(url).expanduser()


def local_upstream_path(cfg: Config) -> Path:
    """Resolve a local upstream path; a relative path is taken relative to the repository root."""
    raw = cfg.upstream_url
    path = local_path(raw)
    if (
        path.is_absolute()
        or raw.lower().startswith("file://")
        or raw.startswith(("~", "/"))
        or re.match(r"^[A-Za-z]:[\\/]", raw)
    ):
        return path
    return cfg.repo_root / path


def inbox_relative(url: str) -> str:
    """The path relative to <repo>/inbox when the URL names a file placed inside inbox/."""
    raw = url.replace("\\", "/").strip()
    if (
        not raw
        or "://" in raw
        or raw.startswith(("git@", "~", "/"))
        or re.match(r"^[A-Za-z]:", raw)
    ):
        return ""
    rel = Path(raw)
    if len(rel.parts) > 1 and rel.parts[0] == INBOX_DIR:
        return rel.as_posix()
    return ""


def is_inside_inbox(cfg: Config, path: Path) -> bool:
    try:
        rel = path.resolve().relative_to((cfg.repo_root / INBOX_DIR).resolve())
    except (ValueError, OSError):
        return False
    return bool(rel.parts)


def inbox_upload(cfg: Config):
    """The uploaded archive path when the upstream is a file inside <repo>/inbox/, else None."""
    if not cfg.upstream_url:
        return None
    if not (is_local(cfg.upstream_url) or inbox_relative(cfg.upstream_url)):
        return None
    path = local_upstream_path(cfg)
    return path if is_inside_inbox(cfg, path) else None


def looks_like_archive(path: Path) -> bool:
    """True when a local file is an archive by name or by magic bytes."""
    if path.name.lower().endswith(ARCHIVE_SUFFIXES):
        return True
    try:
        with open(path, "rb") as handle:
            head = handle.read(262)
    except OSError:
        return False
    return (
        head[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
        or head[:2] == b"\x1f\x8b"
        or head[:3] == b"BZh"
        or head[:6] == b"\xfd7zXZ\x00"
        or head[257:262] == b"ustar"
    )


def is_bare_repo(path: Path) -> bool:
    return (path / "HEAD").is_file() and (path / "objects").is_dir() and (path / "refs").is_dir()


def detect_type(url: str) -> str:
    lowered = url.lower()
    if lowered.startswith(("git@", "ssh://", "git://")) or lowered.endswith(".git"):
        return "git"
    if is_local(url):
        path = local_path(url)
        if not path.is_dir():
            return "archive" if looks_like_archive(path) else "file"
        # A local clone or bare repository is mirrored from its committed HEAD, not from
        # whatever happens to sit uncommitted in the working tree.
        if (path / ".git").exists() or is_bare_repo(path):
            return "git"
        return "dir"
    parts = urllib.parse.urlsplit(url)
    segments = [s for s in parts.path.split("/") if s]
    if (parts.hostname or "").lower() in GIT_HOSTS and len(segments) == 2:
        return "git"
    last = segments[-1].lower() if segments else ""
    # codeload.github.com/<o>/<r>/zip/refs/heads/<branch> and /tarball/<ref> end in a ref, not a suffix.
    if (
        last.endswith(ARCHIVE_SUFFIXES)
        or "/archive/" in parts.path
        or "/releases/download/" in parts.path
        or "/zip/refs/" in parts.path
        or "/tarball/" in parts.path
        or (parts.hostname or "").lower() == "codeload.github.com"
    ):
        return "archive"
    if split_tree_url(url):
        return "git"
    if "." in last.rstrip("."):
        return "file"
    raise MirrorError(
        "cannot infer the upstream type from the URL; set MIRROR_UPSTREAM_TYPE to archive, git, dir or file",
        EXIT_USAGE,
    )


def split_tree_url(url: str):
    """Split a GitHub /tree/<ref>/<path> or GitLab /-/tree/<ref>/<path> URL into (ref, subdir)."""
    parts = urllib.parse.urlsplit(url)
    host = (parts.hostname or "").lower()
    segments = [urllib.parse.unquote(s) for s in parts.path.split("/") if s]
    if host == "github.com" and len(segments) > 3 and segments[2] == "tree":
        return segments[3], "/".join(segments[4:])
    if host == "gitlab.com" and len(segments) > 4 and segments[2] == "-" and segments[3] == "tree":
        return segments[4], "/".join(segments[5:])
    return None


def public_source(cfg: Config) -> str:
    """The upstream as it is safe to record in committed files and logs."""
    if not cfg.upstream_url:
        return ""
    if is_local(cfg.upstream_url) or inbox_relative(cfg.upstream_url):
        path = local_upstream_path(cfg)
        if is_inside_inbox(cfg, path):
            # An uploaded archive is recorded by its file name; the machine path never is.
            return f"upload:{path.name}"
        # A machine-specific path would leak into a public repository; keep only the name.
        return f"local:{path.name}"
    return redact_url(cfg.upstream_url)


def normalize_upstream_url(url: str) -> str:
    """Expand the GitHub shorthand owner/repo and /blob/ links; everything else is used as given."""
    first, _, second = url.partition("/")
    if (
        first not in (".", "..")
        and re.match(r"^[A-Za-z0-9_-]+$", first)
        and re.match(r"^[A-Za-z0-9_.-]+$", second)
        and not is_local(url)
    ):
        return f"https://github.com/{url}"
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return url
    segments = [urllib.parse.unquote(s) for s in parts.path.split("/") if s]
    if (parts.hostname or "").lower() == "github.com" and len(segments) > 4 and segments[2] == "blob":
        # A /blob/ page is HTML; the same path on raw.githubusercontent.com is the file itself.
        owner, repo, ref = (urllib.parse.quote(s, safe="") for s in segments[:2] + segments[3:4])
        rest = "/".join(urllib.parse.quote(s, safe="") for s in segments[4:])
        return f"https://raw.githubusercontent.com/{owner}/{repo}/{ref}/{rest}"
    return url


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def iter_files(root: Path):
    """Yield every regular file below root. A link is never followed, not even a link to a directory."""
    for current, _dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in names:
            path = base / name
            if not path.is_symlink() and path.is_file():
                yield path


def has_files(root: Path) -> bool:
    return next(iter_files(root), None) is not None


def build_manifest(root: Path) -> dict:
    """Map relative POSIX path -> (sha256, executable). Symlinks are not expected."""
    manifest: dict = {}
    if root.is_symlink() or not root.is_dir():
        return manifest
    for path in sorted(iter_files(root)):
        manifest[path.relative_to(root).as_posix()] = (
            sha256_file(path),
            bool(path.stat().st_mode & stat.S_IXUSR),
        )
    return manifest


def manifest_sha(manifest: dict) -> str:
    """Content hash over sorted (path, file hash) pairs; the executable bit is not content."""
    digest = hashlib.sha256()
    for rel in sorted(manifest):
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(manifest[rel][0].encode("ascii"))
        digest.update(b"\0")
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(tmp, path)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- download


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Never forward the credential header to a different host on redirect."""

    def __init__(self, sensitive_headers):
        super().__init__()
        self.sensitive_headers = {h.lower() for h in sensitive_headers}

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is None:
            return None
        before = urllib.parse.urlsplit(req.full_url)
        after = urllib.parse.urlsplit(newurl)
        if self.sensitive_headers and before.scheme == "https" and after.scheme != "https":
            raise MirrorError(
                "refusing to follow a redirect from HTTPS to a plaintext URL while a credential is set"
            )
        if after.netloc != before.netloc:
            for store in (new.headers, new.unredirected_hdrs):
                for key in list(store):
                    if key.lower() in self.sensitive_headers:
                        del store[key]
        return new


def require_secure_transport(url: str, cfg: Config) -> None:
    """A credential only ever travels over an encrypted connection (loopback excepted)."""
    if not cfg.upstream_token or "://" not in url:
        # No scheme means a local path or scp-like git@host:path (SSH): nothing leaves the machine in clear.
        return
    parts = urllib.parse.urlsplit(url)
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    loopback = host in ("localhost", "::1") or re.fullmatch(r"127(?:\.\d{1,3}){3}", host) is not None
    if scheme in ("https", "file", "ssh") or (scheme == "http" and loopback):
        return
    raise MirrorError(
        f"refusing to send MIRROR_UPSTREAM_TOKEN over a plaintext {scheme}:// connection; use an https:// upstream URL",
        EXIT_USAGE,
    )


def http_get(url: str, cfg: Config, conditional: dict = None, accept: str = None):
    """Return (body, response headers). body is None when the server answers 304."""
    require_secure_transport(url, cfg)
    headers = {"User-Agent": f"skill-mirror-sync/{SCRIPT_VERSION}"}
    if cfg.upstream_token:
        headers[cfg.auth_header] = f"{cfg.auth_scheme} {cfg.upstream_token}".strip()
    if accept:
        headers["Accept"] = accept
    if conditional:
        if conditional.get("etag"):
            headers["If-None-Match"] = conditional["etag"]
        if conditional.get("last_modified"):
            headers["If-Modified-Since"] = conditional["last_modified"]
    opener = urllib.request.build_opener(
        _SafeRedirectHandler([cfg.auth_header] if cfg.upstream_token else [])
    )
    safe = redact_url(url)
    last_error = "unknown error"
    for attempt in (1, 2, 3):
        retryable = True
        try:
            request = urllib.request.Request(url, headers=headers)
            with opener.open(request, timeout=cfg.timeout) as response:
                data = response.read(cfg.max_bytes + 1)
                if len(data) > cfg.max_bytes:
                    raise MirrorError(f"upstream response exceeds MIRROR_MAX_BYTES ({cfg.max_bytes} bytes): {safe}")
                return data, {k.lower(): v for k, v in response.headers.items()}
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return None, {}
            last_error = f"HTTP {exc.code} {exc.reason}"
            retryable = exc.code in (408, 425, 429) or exc.code >= 500
        except urllib.error.URLError as exc:
            last_error = str(exc.reason)
        except (TimeoutError, OSError) as exc:
            last_error = str(exc)
        if not retryable or attempt == 3:
            break
        delay = 2 ** attempt
        log(f"download failed ({last_error}); retrying in {delay}s [{attempt}/3]")
        time.sleep(delay)
    raise MirrorError(f"failed to download {safe}: {last_error}")


# --------------------------------------------------------------------------- extraction


class _Extractor:
    """Writes archive members below dest, refusing anything that escapes it."""

    def __init__(self, dest: Path, cfg: Config):
        self.dest = dest.resolve()
        self.cfg = cfg
        self.files = 0
        self.dirs = 0
        self.total = 0
        self.links = []
        self.skipped_links = 0

    def target_path(self, name: str):
        normalized = name.replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
            raise MirrorError(f"archive member has an absolute path: {name!r}")
        parts = [p for p in normalized.split("/") if p not in ("", ".")]
        if any(p == ".." for p in parts):
            raise MirrorError(f"archive member escapes the extraction directory: {name!r}")
        return self.dest.joinpath(*parts) if parts else None

    def add_dir(self, rel: Path) -> None:
        self.dirs += 1
        if self.dirs > self.cfg.max_files:
            raise MirrorError(f"archive holds more than MIRROR_MAX_FILES ({self.cfg.max_files}) directories")
        (self.dest / rel).mkdir(parents=True, exist_ok=True)

    def add_file(self, rel: Path, stream, mode: int) -> None:
        self._count_file()
        out = self.dest / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        with open(out, "wb") as handle:
            while True:
                chunk = stream.read(256 * 1024)
                if not chunk:
                    break
                self._count_bytes(len(chunk))
                handle.write(chunk)
        os.chmod(out, 0o755 if mode & 0o111 else 0o644)

    def _count_file(self) -> None:
        self.files += 1
        if self.files > self.cfg.max_files:
            raise MirrorError(f"archive holds more than MIRROR_MAX_FILES ({self.cfg.max_files}) files")

    def _count_bytes(self, size: int) -> None:
        self.total += size
        if self.total > self.cfg.max_bytes:
            raise MirrorError(f"extracted size exceeds MIRROR_MAX_BYTES ({self.cfg.max_bytes} bytes)")

    def add_link(self, rel: Path, target: str, base: Path) -> None:
        if target.startswith("/") or re.match(r"^[A-Za-z]:", target):
            raise MirrorError(f"archive link points outside the archive: {rel.as_posix()} -> {target!r}")
        resolved = Path(os.path.normpath(os.path.join(str(self.dest / base), target)))
        if resolved != self.dest and self.dest not in resolved.parents:
            raise MirrorError(f"archive link points outside the archive: {rel.as_posix()} -> {target!r}")
        self.links.append((rel, resolved))

    def finish(self) -> None:
        # Links are dereferenced into regular files so the mirror never contains symlinks.
        # A copied link counts against the same limits as an extracted file.
        for rel, resolved in self.links:
            out = self.dest / rel
            if not resolved.is_file():
                self.skipped_links += 1
                log(f"warning: skipping link {rel.as_posix()} (target is not a regular file)")
                continue
            self._count_file()
            self._count_bytes(resolved.stat().st_size)
            out.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(resolved, out)


def extract_archive(data: bytes, dest: Path, cfg: Config) -> dict:
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        kind = "zip"
    elif (
        data[:2] == b"\x1f\x8b"
        or data[:3] == b"BZh"
        or data[:6] == b"\xfd7zXZ\x00"
        or data[257:262] == b"ustar"
    ):
        kind = "tar"  # tarfile opens plain and compressed tar streams alike
    else:
        raise MirrorError("unsupported archive format (expected zip, tar, tar.gz, tar.bz2 or tar.xz)")
    dest.mkdir(parents=True, exist_ok=True)
    extractor = _Extractor(dest, cfg)
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                rel = extractor.target_path(info.filename)
                if rel is None:
                    continue
                mode = info.external_attr >> 16
                if info.is_dir():
                    extractor.add_dir(rel)
                elif stat.S_ISLNK(mode):
                    extractor.add_link(rel, archive.read(info).decode("utf-8", "replace"), rel.parent)
                else:
                    with archive.open(info) as stream:
                        extractor.add_file(rel, stream, mode)
    else:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as archive:
            for member in archive:
                rel = extractor.target_path(member.name)
                if rel is None:
                    continue
                if member.isdir():
                    extractor.add_dir(rel)
                elif member.isfile():
                    stream = archive.extractfile(member)
                    if stream is not None:
                        with stream:
                            extractor.add_file(rel, stream, member.mode)
                elif member.issym():
                    extractor.add_link(rel, member.linkname, rel.parent)
                elif member.islnk():
                    extractor.add_link(rel, member.linkname, Path("."))
                else:
                    log(f"warning: skipping special archive member {member.name!r}")
    extractor.finish()
    return {"files": extractor.files, "dirs": extractor.dirs, "skipped_links": extractor.skipped_links}


# --------------------------------------------------------------------------- normalization


def _remove_link(path: Path) -> None:
    """Delete a symbolic link itself, never what it points at.

    Windows refuses to unlink a link that points at a directory; rmdir removes it there.
    """
    try:
        path.unlink()
    except OSError:
        path.rmdir()


def remove_junk(root: Path) -> None:
    for current, dirs, files in os.walk(root, topdown=True):
        base = Path(current)
        for name in list(dirs):
            if name in JUNK_NAMES:
                target = base / name
                if target.is_symlink():
                    _remove_link(target)
                else:
                    shutil.rmtree(target, ignore_errors=True)
                dirs.remove(name)
        for name in files:
            if name in JUNK_NAMES:
                (base / name).unlink(missing_ok=True)


def tree_size(root: Path):
    """Return (file count, total bytes) of the regular files below root."""
    count = 0
    total = 0
    for path in iter_files(root):
        count += 1
        total += path.stat().st_size
    return count, total


def deref_links(root: Path, cfg: Config) -> None:
    """Replace every symbolic link below root with a copy of what it points at.

    The mirror never holds a link. A link is followed only when its target lies
    inside the upstream: following a link out of it would copy files that are not
    part of the upstream (a checkout's .git/config, for one) into the mirror, and a
    link that points into a parent of itself would never finish copying.
    """
    root = root.resolve()
    copied_files = 0
    copied_bytes = 0

    def spend(files: int, size: int) -> None:
        nonlocal copied_files, copied_bytes
        copied_files += files
        copied_bytes += size
        if copied_files > cfg.max_files:
            raise MirrorError(f"the upstream holds more than MIRROR_MAX_FILES ({cfg.max_files}) files")
        if copied_bytes > cfg.max_bytes:
            raise MirrorError(f"the upstream exceeds MIRROR_MAX_BYTES ({cfg.max_bytes} bytes)")

    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in list(dirs) + list(names):
            path = base / name
            if not path.is_symlink():
                continue
            rel = path.relative_to(root).as_posix()
            try:
                resolved = path.resolve(strict=True)
            except (OSError, RuntimeError):
                log(f"warning: skipping link {rel} (target does not exist)")
                _remove_link(path)
                if name in dirs:
                    dirs.remove(name)
                continue
            if root not in resolved.parents or resolved == path.parent or resolved in path.parents:
                raise MirrorError(
                    f"upstream link {rel} points outside the upstream or into a parent of itself; "
                    "refusing to follow it"
                )
            if name in dirs:
                # A link to a directory inside the upstream becomes a real directory.
                # It stays in dirs, so os.walk descends into it and handles its own links.
                holder = Path(tempfile.mkdtemp(prefix=".mirror-link-", dir=base))
                try:
                    shutil.copytree(resolved, holder / "copy", symlinks=True)
                    spend(*tree_size(holder / "copy"))
                    _remove_link(path)
                    os.rename(holder / "copy", path)
                except OSError as exc:
                    shutil.rmtree(holder, ignore_errors=True)
                    raise MirrorError(f"cannot read the upstream link {rel}: {exc}") from exc
                os.rmdir(holder)
                continue
            if not resolved.is_file():
                raise MirrorError(
                    f"upstream link {rel} points at something that is neither a file nor a directory; "
                    "refusing to follow it"
                )
            spend(1, resolved.stat().st_size)
            _remove_link(path)
            shutil.copyfile(resolved, path)
            os.chmod(path, 0o755 if resolved.stat().st_mode & stat.S_IXUSR else 0o644)


def enforce_caps(root: Path, cfg: Config, what: str) -> None:
    """Refuse a tree that holds more files or bytes than the configured limits."""
    count = 0
    total = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        # Packaging junk is deleted right after this, so it does not count against the limits.
        dirs[:] = [name for name in dirs if name not in JUNK_NAMES]
        for name in names:
            path = Path(current) / name
            if path.is_symlink() or not path.is_file():
                continue
            count += 1
            total += path.stat().st_size
            if count > cfg.max_files:
                raise MirrorError(f"{what} holds more than MIRROR_MAX_FILES ({cfg.max_files}) files")
            if total > cfg.max_bytes:
                raise MirrorError(f"{what} exceeds MIRROR_MAX_BYTES ({cfg.max_bytes} bytes)")


def strip_single_root(root: Path, max_depth: int = 5) -> Path:
    """Descend through wrapper directories such as my-skill-1.2.3/ until content is reached."""
    current = root
    for _ in range(max_depth):
        if (current / "SKILL.md").is_file():
            break
        entries = [p for p in current.iterdir() if p.name not in JUNK_NAMES]
        if len(entries) != 1 or entries[0].is_symlink() or not entries[0].is_dir():
            break
        if entries[0].name in SKILL_SUBDIRS:
            break
        current = entries[0]
    return current


def normalize(staging: Path, cfg: Config, no_strip: bool) -> Path:
    if staging.is_symlink():
        raise MirrorError("the staging directory is a symbolic link; refusing to read through it")
    root = staging
    if cfg.upstream_subdir:
        root = staging / safe_relpath(cfg.upstream_subdir, "MIRROR_UPSTREAM_SUBDIR")
    deref_links(staging, cfg)
    enforce_caps(staging, cfg, "the upstream")
    if cfg.upstream_subdir and (root.is_symlink() or not root.is_dir()):
        raise MirrorError(f"MIRROR_UPSTREAM_SUBDIR not found in the upstream: {cfg.upstream_subdir}")
    remove_junk(root)
    if not no_strip:
        root = strip_single_root(root)
    if not has_files(root):
        raise MirrorError("the upstream contains no files after normalization")
    return root


def _unlink(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except PermissionError:
        os.chmod(path, 0o666)
        path.unlink(missing_ok=True)


def _prune_empty_dirs(root: Path) -> None:
    for current, _dirs, _files in os.walk(root, topdown=False):
        path = Path(current)
        if path != root and not any(path.iterdir()):
            path.rmdir()


def _remove_links(root: Path) -> None:
    """Delete every symbolic link below root, so nothing is ever read or written through one."""
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in list(dirs) + list(names):
            path = base / name
            if path.is_symlink():
                log(f"warning: removing symbolic link {path.relative_to(root).as_posix()} from {root.name}/")
                _remove_link(path)
                if name in dirs:
                    dirs.remove(name)


def apply_mirror(skill_path: Path, staging: Path, old: dict, new: dict, dry_run: bool) -> None:
    """Make skill_path hold exactly the files of staging; never touch anything outside it."""
    if dry_run:
        return
    if skill_path.is_symlink():
        raise MirrorError(f"{skill_path} is a symbolic link; the mirror directory must be a real directory")
    if skill_path.exists() and not skill_path.is_dir():
        raise MirrorError(f"{skill_path} exists and is not a directory")
    skill_path.mkdir(parents=True, exist_ok=True)
    _remove_links(skill_path)
    for rel in sorted(set(old) - set(new)):
        _unlink(skill_path / rel)
    _prune_empty_dirs(skill_path)
    for rel in sorted(new):
        if rel in old and old[rel] == new[rel]:
            continue
        dst = skill_path / rel
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        if dst.parent.exists() and not dst.parent.is_dir():
            _unlink(dst.parent)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(staging / rel, dst)
        os.chmod(dst, 0o755 if new[rel][1] else 0o644)


def diff_counts(old: dict, new: dict) -> dict:
    return {
        "added": len(set(new) - set(old)),
        "updated": sum(1 for rel in new if rel in old and new[rel] != old[rel]),
        "deleted": len(set(old) - set(new)),
    }


# --------------------------------------------------------------------------- git


def run_git(root: Path, *args: str, env: dict = None, check: bool = True):
    command = ["git", "-C", str(root), *args]
    try:
        proc = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env
        )
    except FileNotFoundError as exc:
        raise MirrorError("git was not found on PATH") from exc
    if check and proc.returncode != 0:
        detail = (proc.stderr or proc.stdout).strip()
        raise MirrorError(f"git {' '.join(args)} failed (exit {proc.returncode}): {detail}")
    return proc


def git_repo(root: Path) -> bool:
    if not shutil.which("git"):
        return False
    proc = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def git_status(root: Path, skill_rel: str) -> list:
    proc = run_git(root, "status", "--porcelain", "--untracked-files=all", "--", skill_rel)
    return [line for line in proc.stdout.splitlines() if line.strip()]


def git_ignored(root: Path, skill_rel: str) -> list:
    """Paths under the mirror directory that .gitignore keeps out of the repository."""
    proc = run_git(
        root,
        "-c",
        "core.quotePath=false",
        "status",
        "--porcelain",
        "--ignored",
        "--untracked-files=all",
        "--",
        skill_rel,
        check=False,
    )
    return [line[3:].strip() for line in proc.stdout.splitlines() if line.startswith("!! ")]


def git_commit(root: Path, paths: list, message: str) -> bool:
    run_git(root, "add", "--", *paths)
    if run_git(root, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return False
    run_git(root, "commit", "-q", "-m", message)
    return True


def tag_exists(root: Path, tag: str, in_git: bool) -> bool:
    if not in_git:
        return False
    return run_git(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}", check=False).returncode == 0


def ref_format_ok(root: Path, tag: str, in_git: bool) -> bool:
    if in_git:
        return run_git(root, "check-ref-format", f"refs/tags/{tag}", check=False).returncode == 0
    return bool(re.match(r"^[A-Za-z0-9][A-Za-z0-9._-]*$", tag)) and ".." not in tag


def git_push(root: Path, tag: str) -> None:
    # Never block on a credential prompt: this also runs unattended.
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    branch = run_git(root, "rev-parse", "--abbrev-ref", "HEAD", env=env).stdout.strip()
    if branch == "HEAD":
        raise MirrorError("HEAD is detached; check out a branch before pushing")
    # Branch and tag go out in one atomic push: a remote never ends up with the tag
    # but not the commit it points at.
    refspecs = [f"HEAD:refs/heads/{branch}", f"refs/tags/{tag}"]
    proc = run_git(root, "push", "--atomic", "origin", *refspecs, check=False, env=env)
    if proc.returncode != 0:
        # Someone pushed to the branch after this clone was made; replay on top and retry once.
        log("push rejected; rebasing onto origin and retrying once")
        run_git(root, "pull", "--rebase", "--autostash", "origin", branch, env=env)
        run_git(root, "tag", "-f", "--", tag, env=env)
        run_git(root, "push", "--atomic", "origin", *refspecs, env=env)


# --------------------------------------------------------------------------- versioning


def frontmatter_version(text: str):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    stack = []  # (indent, key) of the enclosing mapping keys
    for line in lines[1:]:
        if line.strip() == "---":
            break
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("-"):
            continue
        match = re.match(r"^(\s*)([A-Za-z0-9_.-]+)\s*:\s*(.*)$", line)
        if not match:
            continue
        indent, key, value = len(match.group(1)), match.group(2), match.group(3).strip()
        while stack and stack[-1][0] >= indent:
            stack.pop()
        parent = stack[-1][1] if stack else None
        if key.lower() == "version" and parent in (None, "metadata") and value:
            if value[0] in "\"'":
                end = value.find(value[0], 1)
                return value[1:end] if end > 0 else None
            return value.split(" #", 1)[0].strip()
        stack.append((indent, key))
    return None


def extract_version(skill_path: Path, upstream_ref: str):
    """Return (raw version, where it came from) or (None, None)."""
    skill_md = skill_path / "SKILL.md"
    if skill_md.is_file():
        raw = frontmatter_version(skill_md.read_text(encoding="utf-8", errors="replace"))
        if raw:
            return raw, "SKILL.md"
    for name in ("package.json", "manifest.json"):
        path = skill_path / name
        if path.is_file():
            raw = read_json(path).get("version")
            if isinstance(raw, str) and raw.strip():
                return raw.strip(), name
    version_txt = skill_path / "version.txt"
    if version_txt.is_file():
        for line in version_txt.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                return line.strip(), "version.txt"
    if upstream_ref and VERSION_RE.match(upstream_ref.strip()):
        return upstream_ref.strip(), "MIRROR_UPSTREAM_REF"
    return None, None


def normalize_tag(raw: str):
    candidate = raw.strip()
    if not candidate or len(candidate) > 100 or not VERSION_RE.match(candidate):
        return None
    return "v" + candidate[1:] if candidate[0] in "vV" else "v" + candidate


def choose_tag(cfg: Config, version_dir: Path, source_sha256: str, in_git: bool):
    """Return (tag, origin). The tag is always new; it never collides with an existing one."""
    raw, origin = extract_version(version_dir, cfg.upstream_ref)
    candidates = []
    tag = normalize_tag(raw) if raw else None
    if tag and ref_format_ok(cfg.repo_root, tag, in_git):
        candidates.append((tag, origin))
    fallback = f"v{datetime.now(timezone.utc).strftime('%Y.%m.%d')}-{source_sha256[:7]}"
    candidates.append((fallback, "fallback"))
    for tag, origin in candidates:
        if not tag_exists(cfg.repo_root, tag, in_git):
            return tag, origin
        log(f"tag {tag} already exists; falling back")
    for suffix in range(2, 51):
        tag = f"{fallback}-{suffix}"
        if not tag_exists(cfg.repo_root, tag, in_git):
            return tag, "fallback"
    raise MirrorError(f"cannot find a unique tag based on {fallback}")


# --------------------------------------------------------------------------- fetch


@dataclass
class Fetched:
    staging: Path = None
    source_sha256: str = ""
    etag: str = None
    last_modified: str = None
    upstream_commit: str = None
    archive_name: str = None
    not_modified: bool = False


def _conditional(old_meta: dict, skill_path: Path):
    if not old_meta.get("source_sha256") or not skill_path.is_dir():
        return None
    if not has_files(skill_path):
        return None
    return {"etag": old_meta.get("etag"), "last_modified": old_meta.get("last_modified")}


def _fetch_http(cfg: Config, old_meta: dict, skill_path: Path, accept: str = None):
    data, headers = http_get(cfg.upstream_url, cfg, _conditional(old_meta, skill_path), accept)
    if data is None:
        return None, {}
    return data, headers


def _read_local(cfg: Config):
    """Read a local upstream file; the size cap and the naming rules match the HTTP path."""
    path = local_upstream_path(cfg)
    if not path.is_file():
        raise MirrorError(f"upstream file not found: {path.name}")
    if path.stat().st_size > cfg.max_bytes:
        raise MirrorError(f"upstream file exceeds MIRROR_MAX_BYTES ({cfg.max_bytes} bytes): {path.name}")
    return path.read_bytes(), {}


def _fetch_archive(cfg, old_meta, tmp, skill_path, dry_run) -> Fetched:
    upload_commit = None
    if is_local(cfg.upstream_url) or inbox_relative(cfg.upstream_url):
        data, headers = _read_local(cfg)
        path = local_upstream_path(cfg)
        name = path.name
        if is_inside_inbox(cfg, path):
            # The ingest workflow passes github.sha, so the metadata points at the commit
            # that delivered the archive.
            upload_commit = cfg.upload_commit or None
    else:
        data, headers = _fetch_http(cfg, old_meta, skill_path)
        if data is None:
            return Fetched(source_sha256=old_meta.get("source_sha256", ""), not_modified=True)
        name = Path(urllib.parse.unquote(urllib.parse.urlsplit(cfg.upstream_url).path)).name
    name = SAFE_NAME_RE.sub("-", name) or "upstream.archive"
    if not dry_run:
        cache = cfg.repo_root / CACHE_DIR / name
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    extracted = tmp / "extracted"
    extract_archive(data, extracted, cfg)
    return Fetched(
        staging=extracted,
        source_sha256=sha256_bytes(data),
        etag=headers.get("etag"),
        last_modified=headers.get("last-modified"),
        upstream_commit=upload_commit,
        archive_name=name,
    )


def looks_like_skill_file(data: bytes) -> bool:
    """True when a single-file payload opens with the YAML frontmatter of a SKILL.md."""
    if not data.startswith(b"---"):
        return False
    for line in data[:8192].decode("utf-8", "replace").splitlines()[1:]:
        if line.strip() == "---":
            return False
        if re.match(r"^(name|description)\s*:", line):
            return True
    return False


def _fetch_file(cfg, old_meta, tmp, skill_path, dry_run) -> Fetched:
    if is_local(cfg.upstream_url) or inbox_relative(cfg.upstream_url):
        data, headers = _read_local(cfg)
        name = local_upstream_path(cfg).name
    else:
        data, headers = _fetch_http(cfg, old_meta, skill_path, cfg.accept or None)
        if data is None:
            return Fetched(source_sha256=old_meta.get("source_sha256", ""), not_modified=True)
        content_type = headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if content_type == "text/html" and data.lstrip()[:1] == b"<":
            raise MirrorError(
                "the URL returned an HTML page, not a file; use a raw or download URL "
                "(a github.com/.../blob/... link is rewritten automatically)"
            )
        name = cfg.upstream_filename or Path(urllib.parse.unquote(urllib.parse.urlsplit(cfg.upstream_url).path)).name
    if not cfg.upstream_filename and (not name or looks_like_skill_file(data)):
        # A lone skill file belongs at skill/SKILL.md, whatever the upstream called it,
        # so the mirror is a usable skill and its version can be read.
        name = "SKILL.md"
    name = SAFE_NAME_RE.sub("-", name)
    staging = tmp / "single"
    staging.mkdir()
    (staging / name).write_bytes(data)
    return Fetched(
        staging=staging,
        source_sha256=sha256_bytes(data),
        etag=headers.get("etag"),
        last_modified=headers.get("last-modified"),
    )


def _fetch_git(cfg, old_meta, tmp, skill_path, dry_run) -> Fetched:
    require_secure_transport(cfg.upstream_url, cfg)
    clone = tmp / "clone"
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    # The checked-out bytes must equal the upstream blobs on every machine. A host with
    # core.autocrlf=true (the Windows default) would otherwise rewrite line endings, so a
    # local run and a cloud run would disagree about the content of the same commit.
    git_config = [("core.autocrlf", "false")]
    if cfg.upstream_token:
        # Passed through the environment, never on the command line or in the URL.
        git_config.append(
            ("http.extraHeader", f"{cfg.auth_header}: {cfg.auth_scheme} {cfg.upstream_token}".strip())
        )
    env["GIT_CONFIG_COUNT"] = str(len(git_config))
    for index, (key, value) in enumerate(git_config):
        env[f"GIT_CONFIG_KEY_{index}"] = key
        env[f"GIT_CONFIG_VALUE_{index}"] = value
    try:
        if cfg.upstream_ref:
            run_git(tmp, "init", "-q", str(clone), env=env)
            run_git(clone, "remote", "add", "origin", cfg.upstream_url, env=env)
            run_git(clone, "fetch", "-q", "--depth", "1", "--no-tags", "origin", cfg.upstream_ref, env=env)
            run_git(clone, "checkout", "-q", "FETCH_HEAD", env=env)
        else:
            proc = subprocess.run(
                ["git", "clone", "-q", "--depth", "1", "--no-tags", cfg.upstream_url, str(clone)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
            )
            if proc.returncode != 0:
                raise MirrorError(f"git clone failed: {proc.stderr.strip()}")
        commit = run_git(clone, "rev-parse", "HEAD", env=env).stdout.strip()
    except MirrorError as exc:
        raise MirrorError(str(exc).replace(cfg.upstream_url, redact_url(cfg.upstream_url))) from exc
    shutil.rmtree(clone / ".git", ignore_errors=True)
    return Fetched(staging=clone, source_sha256=manifest_sha(build_manifest(clone)), upstream_commit=commit)


def _relink(link: Path, dst: Path, source: Path, staging: Path) -> None:
    """Recreate a symbolic link in the copy, pointing at the same place inside the copy."""
    try:
        resolved = link.resolve(strict=True)
    except (OSError, RuntimeError):
        target = os.readlink(link)
        is_dir = False
    else:
        is_dir = resolved.is_dir()
        if source in resolved.parents:
            # A link that points inside the upstream must point inside the copy, not
            # back at the original directory.
            target = os.path.relpath(staging / resolved.relative_to(source), dst.parent)
        else:
            target = str(resolved)
    try:
        os.symlink(target, dst, target_is_directory=is_dir)
    except (OSError, NotImplementedError, AttributeError) as exc:
        raise MirrorError(
            f"cannot copy the symbolic link {link.name} ({exc}); "
            "remove the link from the upstream directory or run with the right to create links"
        ) from exc


def copy_upstream_dir(source: Path, staging: Path) -> None:
    """Copy a directory upstream. Links stay links; normalize() decides what to do with them."""
    source = source.resolve()
    staging.mkdir(parents=True)
    for current, dirs, names in os.walk(source, followlinks=False):
        base = Path(current)
        target_dir = staging / base.relative_to(source)
        target_dir.mkdir(parents=True, exist_ok=True)
        for name in dirs:
            item = base / name
            if item.is_symlink():
                _relink(item, target_dir / name, source, staging)
            else:
                (target_dir / name).mkdir(exist_ok=True)
        for name in names:
            item = base / name
            if item.is_symlink():
                _relink(item, target_dir / name, source, staging)
            else:
                shutil.copy2(item, target_dir / name)


def _fetch_dir(cfg, old_meta, tmp, skill_path, dry_run) -> Fetched:
    source = local_upstream_path(cfg)
    if not source.is_dir():
        raise MirrorError(f"upstream directory not found: {source}")
    enforce_caps(source, cfg, "the upstream directory")
    staging = tmp / "copy"
    copy_upstream_dir(source, staging)
    return Fetched(staging=staging, source_sha256=manifest_sha(build_manifest(staging)))


def fetch_upstream(cfg: Config, old_meta: dict, tmp: Path, skill_path: Path, dry_run: bool) -> Fetched:
    if cfg.upstream_type:
        kind = cfg.upstream_type
    elif is_local(cfg.upstream_url) or inbox_relative(cfg.upstream_url):
        kind = detect_type(str(local_upstream_path(cfg)))
    else:
        kind = detect_type(cfg.upstream_url)
    if kind == "api":
        kind = "file"
    cfg.upstream_type = kind
    handlers = {"archive": _fetch_archive, "git": _fetch_git, "dir": _fetch_dir, "file": _fetch_file}
    if kind not in handlers:
        raise MirrorError(f"unknown MIRROR_UPSTREAM_TYPE {kind!r} (expected archive, git, dir or file)", EXIT_USAGE)
    return handlers[kind](cfg, old_meta, tmp, skill_path, dry_run)


# --------------------------------------------------------------------------- commands


def base_result(cfg: Config) -> dict:
    return {
        "ok": True,
        "changed": False,
        "forced": False,
        "release": False,
        "reason": "",
        "tag": None,
        "tag_source": None,
        "source_sha256": None,
        "content_sha256": None,
        "upstream_commit": None,
        "upstream_source": public_source(cfg),
        "synced_at_utc": None,
        "commit_message": None,
        "commit_created": False,
        "tag_created": False,
        "pushed": False,
        "files": {"added": 0, "updated": 0, "deleted": 0},
        "skill_dir": cfg.skill_dir,
    }


def write_github_output(path: Path, result: dict) -> None:
    keys = (
        "changed", "release", "forced", "reason", "tag", "tag_source", "source_sha256",
        "content_sha256", "upstream_commit", "upstream_source", "synced_at_utc",
        "commit_message", "commit_created", "tag_created", "pushed",
    )
    lines = []
    for key in keys:
        value = result.get(key)
        if isinstance(value, bool):
            value = "true" if value else "false"
        text = "" if value is None else str(value)
        if "\n" in text or "\r" in text:
            # A multi-line value needs the heredoc form; otherwise its second line would be
            # read as another key.
            delimiter = "MIRROR_SYNC_EOF"
            while delimiter in text:
                delimiter += "_"
            lines.append(f"{key}<<{delimiter}\n{text}\n{delimiter}")
        else:
            lines.append(f"{key}={text}")
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines) + "\n")


def cmd_sync(args, cfg: Config) -> dict:
    if not cfg.upstream_url:
        raise MirrorError("MIRROR_UPSTREAM_URL is not set (environment or .env)", EXIT_USAGE)
    if args.push and not args.commit:
        raise MirrorError("--push requires --commit", EXIT_USAGE)
    if args.commit and not git_repo(cfg.repo_root):
        raise MirrorError("--commit requires a git repository", EXIT_USAGE)

    meta_path = cfg.repo_root / META_NAME
    old_meta = read_json(meta_path)
    skill_path = cfg.repo_root / cfg.skill_dir
    in_git = git_repo(cfg.repo_root)
    result = base_result(cfg)
    forced = bool(args.force or cfg.force)
    result["forced"] = forced

    with tempfile.TemporaryDirectory(prefix="mirror-sync-") as tmp_name:
        tmp = Path(tmp_name)
        fetched = fetch_upstream(cfg, old_meta, tmp, skill_path, args.dry_run)
        old_manifest = build_manifest(skill_path)

        if fetched.not_modified:
            # The server confirmed nothing changed upstream; reuse the recorded state.
            source_sha256 = old_meta.get("source_sha256", "")
            content_sha256 = old_meta.get("content_sha256") or manifest_sha(old_manifest)
            new_manifest = old_manifest
            staging = None
        else:
            staging = normalize(fetched.staging, cfg, args.no_strip)
            new_manifest = build_manifest(staging)
            source_sha256 = fetched.source_sha256
            content_sha256 = manifest_sha(new_manifest)

        result["files"] = diff_counts(old_manifest, new_manifest)
        result["source_sha256"] = source_sha256
        result["content_sha256"] = content_sha256
        result["upstream_commit"] = fetched.upstream_commit or old_meta.get("upstream_commit")

        if fetched.not_modified and not forced:
            result["reason"] = "upstream_not_modified"
            result["tag"] = old_meta.get("current_tag")
            return result

        if fetched.not_modified:
            # The server confirmed the upstream is unchanged, so there is nothing to copy and
            # nothing to mirror. A dirty working tree is a local edit, not an upstream change:
            # it must never be committed or tagged as if it came from upstream.
            changed = False
        else:
            apply_mirror(skill_path, staging, old_manifest, new_manifest, args.dry_run)

        if in_git and not args.dry_run:
            if not fetched.not_modified:
                # Primary criterion: real file changes reported by git for the skill directory.
                changed = bool(git_status(cfg.repo_root, cfg.skill_dir))
            ignored = git_ignored(cfg.repo_root, cfg.skill_dir)
            if ignored:
                # These files exist in skill/ but can never be committed, so the repository
                # silently lacks part of the upstream. Say so instead of pretending all is well.
                shown = ", ".join(ignored[:5]) + (", ..." if len(ignored) > 5 else "")
                log(
                    f"warning: {len(ignored)} file(s) under {cfg.skill_dir}/ are ignored by .gitignore and "
                    f"are missing from the repository: {shown}"
                )
            if not changed and content_sha256 != old_meta.get("content_sha256"):
                log("warning: skill/ matches git but differs from upstream-meta.json (ignored files or stale metadata)")
        else:
            changed = new_manifest != old_manifest
            if not in_git:
                log("warning: not a git repository; falling back to manifest comparison")

        if not changed and not forced:
            result["reason"] = "no_content_change"
            result["tag"] = old_meta.get("current_tag")
            return result

        tag, tag_source = choose_tag(cfg, staging if staging is not None else skill_path, source_sha256, in_git)
        message = f"chore(sync): update skill to {tag} ({source_sha256[:7]})"
        synced_at = utc_now()
        meta = {
            "upstream_source": public_source(cfg),
            "upstream_type": cfg.upstream_type,
            "upstream_ref": cfg.upstream_ref or None,
            "upstream_subdir": cfg.upstream_subdir or None,
            "source_filename": fetched.archive_name or old_meta.get("source_filename"),
            "source_sha256": source_sha256,
            "content_sha256": content_sha256,
            "etag_or_last_modified": fetched.etag or fetched.last_modified or old_meta.get("etag_or_last_modified") or "",
            "etag": fetched.etag or (old_meta.get("etag") if fetched.not_modified else None),
            "last_modified": fetched.last_modified or (old_meta.get("last_modified") if fetched.not_modified else None),
            "upstream_commit": fetched.upstream_commit or old_meta.get("upstream_commit"),
            "synced_at_utc": synced_at,
            "current_tag": tag,
            "file_count": len(new_manifest),
        }

        if args.dry_run:
            log("dry-run: not writing upstream-meta.json, not committing, tagging or pushing")
        elif changed:
            write_json_atomic(meta_path, meta)
            if args.commit:
                # git_commit refuses to create an empty commit.
                result["commit_created"] = git_commit(cfg.repo_root, [cfg.skill_dir, META_NAME], message)
                if not result["commit_created"]:
                    raise MirrorError(
                        "content changed but nothing was staged; refusing to create an empty commit "
                        "(check .gitattributes: skill/** must be -text, and .gitignore must not hide skill/ files)"
                    )
                if not tag_exists(cfg.repo_root, tag, in_git):
                    run_git(cfg.repo_root, "tag", "--", tag)
                    result["tag_created"] = True
                if args.push:
                    git_push(cfg.repo_root, tag)
                    result["pushed"] = True
        else:
            # Forced without a content change: there is nothing to commit, so the new tag goes on the
            # current HEAD and upstream-meta.json is left as it is. A metadata-only commit would be
            # noise in a history that is meant to show upstream changes.
            log("forced without content change: no commit; tagging the current HEAD")
            log(
                f"warning: {META_NAME} still records current_tag "
                f"{old_meta.get('current_tag') or '(none)'!r}; pass --tag {tag} when packaging this release"
            )
            if args.commit:
                if not tag_exists(cfg.repo_root, tag, in_git):
                    run_git(cfg.repo_root, "tag", "--", tag)
                    result["tag_created"] = True
                if args.push:
                    git_push(cfg.repo_root, tag)
                    result["pushed"] = True

        result.update(
            changed=changed,
            release=changed or forced,
            reason="content_changed" if changed else "forced",
            tag=tag,
            tag_source=tag_source,
            synced_at_utc=synced_at,
            commit_message=message,
        )
        log(
            f"{'changed' if changed else 'forced'}: +{result['files']['added']} "
            f"~{result['files']['updated']} -{result['files']['deleted']} -> {tag} ({tag_source})"
        )
        return result


def safe_name(value: str, default: str = "skill") -> str:
    """A file name that cannot be read as a command-line option: no leading dash or dot."""
    return SAFE_NAME_RE.sub("-", value).strip("-._") or default


def repo_name(cfg: Config, override: str = None) -> str:
    if override:
        return safe_name(override)
    slug = os.environ.get("GITHUB_REPOSITORY", "")
    if "/" in slug:
        return safe_name(slug.split("/", 1)[1])
    if git_repo(cfg.repo_root):
        proc = run_git(cfg.repo_root, "config", "--get", "remote.origin.url", check=False)
        if proc.returncode == 0 and proc.stdout.strip():
            return safe_name(proc.stdout.strip().rstrip("/").rsplit("/", 1)[-1].removesuffix(".git"))
    return safe_name(cfg.repo_root.name)


def zip_directory(source: Path, out_path: Path, top_name: str) -> None:
    """Deterministic zip: sorted entries, fixed timestamps, executable bits preserved."""
    # Sort by the POSIX path, not by Path: Path ordering is case-insensitive on Windows
    # and case-sensitive elsewhere, which would make the same tree zip differently per host.
    files = sorted(
        (p for p in source.rglob("*") if p.is_file() and not p.is_symlink()),
        key=lambda p: p.relative_to(source).as_posix(),
    )
    with zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            info = zipfile.ZipInfo(
                f"{top_name}/{path.relative_to(source).as_posix()}", date_time=(1980, 1, 1, 0, 0, 0)
            )
            mode = 0o755 if path.stat().st_mode & stat.S_IXUSR else 0o644
            info.external_attr = (mode | stat.S_IFREG) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, path.read_bytes())


def _original_archive(cfg: Config, meta: dict):
    """Return (path, None) for the upstream archive matching meta, or (None, reason)."""
    expected = meta.get("source_sha256")
    name = meta.get("source_filename")
    if name:
        cached = cfg.repo_root / CACHE_DIR / name
        if cached.is_file() and sha256_file(cached) == expected:
            return cached, None
    if not cfg.upstream_url:
        return None, "MIRROR_UPSTREAM_URL is not set"
    try:
        data, _ = _read_local(cfg) if is_local(cfg.upstream_url) else http_get(cfg.upstream_url, cfg)
    except MirrorError as exc:
        return None, f"download failed: {exc}"
    if sha256_bytes(data) != expected:
        return None, "the upstream archive no longer matches source_sha256"
    cached = cfg.repo_root / CACHE_DIR / (name or "upstream.archive")
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_bytes(data)
    return cached, None


def cmd_package(args, cfg: Config) -> dict:
    meta = read_json(cfg.repo_root / META_NAME)
    if not meta:
        raise MirrorError(f"{META_NAME} not found; run sync first")
    tag = args.tag or meta.get("current_tag")
    if not tag:
        raise MirrorError("no --tag given and upstream-meta.json has no current_tag", EXIT_USAGE)
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = cfg.repo_root / out_dir
    out_dir = out_dir.resolve()
    skill_path = (cfg.repo_root / cfg.skill_dir).resolve()
    # --clean deletes the output directory's contents, so it must never be (or contain)
    # the repository root, and must never sit inside the mirrored skill.
    if out_dir == cfg.repo_root or out_dir in cfg.repo_root.parents:
        raise MirrorError("--out-dir must not be the repository root or one of its parents", EXIT_USAGE)
    if out_dir == skill_path or skill_path in out_dir.parents:
        raise MirrorError("--out-dir must be outside the mirror directory", EXIT_USAGE)
    inside_repo = out_dir.is_relative_to(cfg.repo_root)
    if inside_repo and any(part in {".git", ".github"} for part in out_dir.relative_to(cfg.repo_root).parts):
        raise MirrorError("--out-dir must not be inside .git or .github", EXIT_USAGE)
    if out_dir.exists():
        if not out_dir.is_dir():
            raise MirrorError(f"{out_dir} exists and is not a directory")
        if any(out_dir.iterdir()):
            if not args.clean:
                raise MirrorError(f"{out_dir} is not empty (pass --clean to replace its contents)")
            shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    used_original = False
    fallback_reason = None
    if meta.get("upstream_type") == "archive":
        original, fallback_reason = _original_archive(cfg, meta)
        if original:
            shutil.copyfile(original, out_dir / original.name)
            used_original = True
    if not used_original:
        if fallback_reason:
            log(f"warning: original archive unavailable ({fallback_reason}); packaging the mirror directory instead")
        repo = repo_name(cfg, args.repo_name)
        zip_directory(cfg.repo_root / cfg.skill_dir, out_dir / f"{repo}-{tag}.zip", repo)

    assets = []
    for path in sorted(out_dir.iterdir()):
        if path.is_file():
            assets.append({"name": path.name, "sha256": sha256_file(path), "bytes": path.stat().st_size})
    with open(out_dir / "SHA256SUMS.txt", "w", encoding="utf-8", newline="\n") as handle:
        for asset in assets:
            handle.write(f"{asset['sha256']}  {asset['name']}\n")
    assets.append({"name": "SHA256SUMS.txt", "sha256": sha256_file(out_dir / "SHA256SUMS.txt"), "bytes": (out_dir / "SHA256SUMS.txt").stat().st_size})
    return {
        "ok": True,
        "tag": tag,
        "out_dir": str(out_dir),
        "assets": assets,
        "used_original_archive": used_original,
        "fallback_reason": fallback_reason,
    }


def diff_stat(root: Path, tag: str) -> str:
    if not git_repo(root):
        return "(git is not available)"
    if run_git(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}", check=False).returncode != 0:
        return f"(tag {tag} does not exist)"
    previous = run_git(root, "tag", "--merged", f"{tag}^", "--sort=-creatordate", check=False)
    candidates = [t for t in previous.stdout.split() if t != tag] if previous.returncode == 0 else []
    if candidates:
        stat_text = run_git(root, "diff", "--stat", f"{candidates[0]}..{tag}").stdout
    else:
        stat_text = run_git(root, "show", "--stat", "--format=", tag).stdout
    return stat_text.strip() or "(no file differences)"


def render_notes(cfg: Config, tag: str) -> str:
    meta = read_json(cfg.repo_root / META_NAME)
    lines = [f"## {tag}", ""]
    lines.append(f"- Upstream source: {meta.get('upstream_source') or public_source(cfg)}")
    lines.append(f"- Upstream type: `{meta.get('upstream_type', '')}`")
    if meta.get("upstream_commit"):
        label = "Upload commit" if str(meta.get("upstream_source") or "").startswith("upload:") else "Upstream commit"
        lines.append(f"- {label}: `{meta['upstream_commit']}`")
    lines.append(f"- Upstream SHA256: `{meta.get('source_sha256', '')}`")
    lines.append(f"- Content SHA256: `{meta.get('content_sha256', '')}`")
    lines.append(f"- Synced at (UTC): {meta.get('synced_at_utc', '')}")
    lines += ["", "### Change summary", "", "```", diff_stat(cfg.repo_root, tag), "```", ""]
    lines.append("Verify the assets with `sha256sum -c SHA256SUMS.txt`")
    lines += ["", "> Unofficial mirror: the content under `skill/` is copyrighted by its original authors; see the repository README.", ""]
    return "\n".join(lines)


def cmd_notes(args, cfg: Config):
    meta = read_json(cfg.repo_root / META_NAME)
    tag = args.tag or meta.get("current_tag")
    if not tag:
        raise MirrorError("no --tag given and upstream-meta.json has no current_tag", EXIT_USAGE)
    text = render_notes(cfg, tag)
    if not args.out:
        sys.stdout.write(text)
        return None
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return {"ok": True, "tag": tag, "notes_path": str(args.out)}


# --------------------------------------------------------------------------- cli


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mirror_sync.py",
        description="Mirror an upstream skill into this repository and publish it.",
        epilog=ENV_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help="repository root (default: parent of scripts/)")
    parser.add_argument("--version", action="version", version=SCRIPT_VERSION)
    sub = parser.add_subparsers(dest="command", metavar="{sync,package,notes}")

    def add(name, help_text):
        child = sub.add_parser(name, help=help_text, epilog=ENV_HELP, formatter_class=argparse.RawDescriptionHelpFormatter)
        child.add_argument("--repo-root", type=Path, default=argparse.SUPPRESS, help="repository root (default: parent of scripts/)")
        child.add_argument("--version", action="version", version=SCRIPT_VERSION)
        return child

    sync = add("sync", "fetch, normalize, mirror, and optionally commit / tag / push")
    sync.add_argument("--commit", action="store_true", help="commit the mirror and upstream-meta.json, then create the tag")
    sync.add_argument("--push", action="store_true", help="push the branch and the tag to origin (requires --commit)")
    sync.add_argument("--force", action="store_true", help="re-tag and re-release even without content changes")
    sync.add_argument("--dry-run", action="store_true", help="report what would change without writing anything")
    sync.add_argument("--no-strip", action="store_true", help="keep a single wrapper directory instead of stripping it")
    sync.add_argument("--github-output", type=Path, help="append key=value results to this GitHub Actions output file")

    package = add("package", "build release assets and SHA256SUMS.txt")
    package.add_argument("--tag", help="tag to package (default: current_tag from upstream-meta.json)")
    package.add_argument("--out-dir", default="dist", help="output directory (default: dist)")
    package.add_argument("--repo-name", help="repository name used in the zip file name")
    package.add_argument("--clean", action="store_true", help="replace the contents of the output directory")

    notes = add("notes", "render release notes (to stdout, or to --out as JSON result)")
    notes.add_argument("--tag", help="tag to describe (default: current_tag from upstream-meta.json)")
    notes.add_argument("--out", type=Path, help="write the notes to this file instead of stdout")
    return parser


def main(argv=None) -> int:
    use_utf8_stdio()
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        args = parser.parse_args(["sync", *argv])
    try:
        cfg = load_config(Path(args.repo_root).resolve())
        if args.command == "sync":
            result = cmd_sync(args, cfg)
            if args.github_output:
                write_github_output(args.github_output, result)
        elif args.command == "package":
            result = cmd_package(args, cfg)
        else:
            result = cmd_notes(args, cfg)
        if result is not None:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        return EXIT_OK
    except MirrorError as exc:
        log(f"error: {exc}")
        return exc.code
    except (zipfile.BadZipFile, tarfile.TarError, EOFError) as exc:
        log(f"error: cannot read the upstream archive: {exc}")
        return EXIT_ERROR
    except KeyboardInterrupt:
        return 130


REPO_ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    sys.exit(main())
