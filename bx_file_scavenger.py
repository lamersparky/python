#!/usr/bin/env python3
"""
BX File Scavenger
=================

BitchX-style recursive file scavenger for Termux / Linux / aarch64.

Modes:
  Scan only:
    bx_file_scavenger --start /sdcard

  Scavenge:
    bx_file_scavenger --start /external_sd --output /sdcard/files

  Scavenge + Destroy:
    bx_file_scavenger --start /external_sd --output /sdcard/files --destroy

  Archive split into chunks (default 256 MB):
    bx_file_scavenger --start /external_sd --output /sdcard/files --archive
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import shutil
import sys
import tarfile
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

VERSION = "2.0"
DEFAULT_REPORT_ROOT = Path.home() / "scavenger_reports"
PROTECTED_PATHS = {
    Path("/").resolve(),
    Path("/sdcard").resolve() if Path("/sdcard").exists() else Path("/").resolve(),
    Path("/storage").resolve() if Path("/storage").exists() else Path("/").resolve(),
    Path("/system").resolve() if Path("/system").exists() else Path("/").resolve(),
    Path("/data").resolve() if Path("/data").exists() else Path("/").resolve(),
    Path("/vendor").resolve() if Path("/vendor").exists() else Path("/").resolve(),
    Path("/product").resolve() if Path("/product").exists() else Path("/").resolve(),
}

CATEGORY_MAP = {
    "audio": {".mp3", ".flac", ".wav", ".aac", ".m4a", ".ogg", ".opus", ".wma", ".aiff", ".mid", ".midi"},
    "video": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv", ".m4v", ".mpeg", ".mpg", ".3gp"},
    "images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif", ".heic", ".ico", ".svg"},
    "documents": {".txt", ".md", ".pdf", ".doc", ".docx", ".rtf", ".xls", ".xlsx", ".ppt", ".pptx", ".csv", ".tsv", ".json", ".xml", ".yaml", ".yml", ".html", ".htm"},
    "archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".cab", ".iso"},
    "android": {".apk", ".apks", ".xapk", ".aab"},
    "code": {".py", ".pyw", ".sh", ".bash", ".c", ".cpp", ".cc", ".h", ".hpp", ".java", ".class", ".js", ".ts", ".php", ".go", ".rs", ".lua", ".rb", ".pl", ".sql"},
}

HIDDEN_NAMES = {".nomedia", ".thumbnails", ".trash", ".Trash", ".cache", ".git", ".svn"}

ANSI = {
    "reset": "\033[0m",
    "bold": "\033[1m",
    "dim": "\033[2m",
    "red": "\033[91m",
    "green": "\033[92m",
    "yellow": "\033[93m",
    "blue": "\033[94m",
    "cyan": "\033[96m",
    "white": "\033[97m",
}


@dataclass
class CaseInfo:
    case_id: str
    case_dir: Path
    metadata_dir: Path
    logs_dir: Path
    archives_dir: Path
    report_root: Path


class UI:
    def __init__(self, use_color: bool = True):
        self.use_color = use_color and sys.stdout.isatty()

    def c(self, text: str, color: str) -> str:
        if not self.use_color:
            return text
        return f"{ANSI[color]}{text}{ANSI['reset']}"

    def width(self) -> int:
        try:
            return shutil.get_terminal_size().columns
        except Exception:
            return 80

    def clear(self) -> None:
        if os.name == "nt":
            os.system("cls")
        else:
            os.system("clear")

    def line(self, char: str = "=") -> None:
        print(char * self.width())

    def center(self, text: str) -> None:
        print(text.center(self.width()))

    def banner(self, source: str, output: Optional[str], destroy: bool, archive: bool) -> None:
        self.clear()
        print(self.c(r"""
██████╗ ██╗  ██╗
██╔══██╗╚██╗██╔╝
██████╔╝ ╚███╔╝ 
██╔══██╗ ██╔██╗ 
██████╔╝██╔╝ ██╗
╚═════╝ ╚═╝  ╚═╝
""".rstrip(), "cyan"))
        self.center(self.c("BX FILE SCAVENGER", "bold"))
        self.center(self.c("Digital Junk Drawer Recovery Engine", "dim"))
        self.line()
        print(self.c(f"Source : {source}", "green"))
        print(self.c(f"Output : {output if output else '(scan only)'}", "green"))
        print(self.c(f"Mode   : {'SCAVENGE + DESTROY' if output and destroy else 'SCAVENGE' if output else 'SCAN ONLY'}", "yellow" if output else "cyan"))
        print(self.c(f"Archive: {'ON' if archive else 'OFF'}", "yellow" if archive else "cyan"))
        self.line()

    def section(self, title: str) -> None:
        print()
        print(self.c(f"[ {title} ]", "blue"))
        self.line("-")

    def status(self, msg: str) -> None:
        print(self.c(f"[*] {msg}", "cyan"))

    def success(self, msg: str) -> None:
        print(self.c(f"[+] {msg}", "green"))

    def warning(self, msg: str) -> None:
        print(self.c(f"[!] {msg}", "yellow"))

    def error(self, msg: str) -> None:
        print(self.c(f"[-] {msg}", "red"))

    def summary(self, files: int, directories: int, total_size: int, stats: Dict[str, Dict[str, int]]) -> None:
        self.section("SCAN SUMMARY")
        print(f"Directories : {directories:,}")
        print(f"Files       : {files:,}")
        print(f"Size        : {human_size(total_size)}")
        print()
        for category in ["audio", "video", "images", "documents", "archives", "android", "code", "other"]:
            info = stats.get(category, {"count": 0, "bytes": 0})
            print(f"{category.upper():12} {info['count']:>8}  {human_size(info['bytes'])}")
        self.line()

    def completion(self) -> None:
        self.line()
        self.center(self.c("SCAVENGE COMPLETE", "green"))
        self.line()


class ProgressBar:
    def __init__(self, total: int, title: str = "WORK", ui: Optional[UI] = None):
        self.total = max(int(total), 1)
        self.title = title
        self.ui = ui or UI(False)
        self.start = time.time()
        self.last_len = 0

    def update(self, current: int) -> None:
        current = min(max(int(current), 0), self.total)
        pct = int((current / self.total) * 100)
        width = 34
        filled = int(width * current / self.total)
        bar = "█" * filled + "░" * (width - filled)
        elapsed = time.time() - self.start
        line = f"[{self.title}] [{bar}] {pct:3d}% ({current:,}/{self.total:,}) {elapsed:0.1f}s"
        pad = max(self.last_len - len(line), 0)
        sys.stdout.write("\r" + line + (" " * pad))
        sys.stdout.flush()
        self.last_len = len(line)
        if current >= self.total:
            sys.stdout.write("\n")
            sys.stdout.flush()

    def callback(self, current: int, total: Optional[int] = None) -> None:
        self.update(current)


def human_size(size: int) -> str:
    value = float(size)
    for unit in ["B", "KB", "MB", "GB", "TB", "PB"]:
        if value < 1024:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} EB"


def is_hidden(path: Path) -> bool:
    parts = path.parts
    for part in parts:
        if part.startswith(".") or part in HIDDEN_NAMES:
            return True
    return False


def get_extension(filepath: str) -> str:
    return Path(filepath).suffix.lower()


def get_category(filepath: str) -> str:
    ext = get_extension(filepath)
    for category, exts in CATEGORY_MAP.items():
        if ext in exts:
            return category
    return "other"


def safe_stat(path: Path):
    try:
        return path.lstat()
    except Exception:
        return None


def count_tree(start_path: Path) -> Tuple[int, int]:
    dirs = 0
    files = 0
    for root, dnames, fnames in os.walk(start_path, followlinks=False):
        dirs += len(dnames)
        files += len(fnames)
    return dirs, files


def build_record(path: Path, start_path: Path) -> Dict[str, object]:
    st = safe_stat(path)
    rel = str(path.relative_to(start_path)) if path.is_absolute() and str(path).startswith(str(start_path)) else os.path.relpath(str(path), str(start_path))
    if st is None:
        return {
            "filename": path.name,
            "extension": path.suffix.lower(),
            "full_path": str(path),
            "relative_path": rel,
            "hidden": is_hidden(path),
            "is_symlink": path.is_symlink(),
            "error": "stat failed",
        }
    return {
        "filename": path.name,
        "extension": path.suffix.lower(),
        "full_path": str(path),
        "relative_path": rel,
        "size_bytes": st.st_size,
        "hidden": is_hidden(path),
        "is_symlink": path.is_symlink(),
        "created_time": datetime.fromtimestamp(st.st_ctime).isoformat(),
        "modified_time": datetime.fromtimestamp(st.st_mtime).isoformat(),
        "accessed_time": datetime.fromtimestamp(st.st_atime).isoformat(),
    }


def scan_directory(start_path: Path, progress: Optional[ProgressBar] = None) -> Tuple[List[Dict[str, object]], int, int]:
    records: List[Dict[str, object]] = []
    dir_count = 0
    file_count = 0
    start_path = start_path.resolve()
    total_dirs, total_files = count_tree(start_path)
    progress = progress or ProgressBar(total_files, "SCAN")
    current = 0
    for root, dirs, files in os.walk(start_path, followlinks=False):
        dirs.sort(key=str.lower)
        files.sort(key=str.lower)
        dir_count += len(dirs)
        for name in files:
            current += 1
            file_count += 1
            path = Path(root) / name
            try:
                records.append(build_record(path, start_path))
            except Exception as exc:
                records.append({
                    "filename": name,
                    "extension": path.suffix.lower(),
                    "full_path": str(path),
                    "relative_path": os.path.relpath(str(path), str(start_path)),
                    "hidden": is_hidden(path),
                    "is_symlink": path.is_symlink(),
                    "error": str(exc),
                })
            progress.update(current)
    return records, dir_count, file_count


def categorize_records(records: List[Dict[str, object]]) -> List[Dict[str, object]]:
    for rec in records:
        if "error" in rec:
            rec.setdefault("category", "other")
            continue
        rec["category"] = get_category(str(rec.get("full_path", "")))
    return records


def category_summary(records: List[Dict[str, object]]) -> Dict[str, Dict[str, int]]:
    summary: Dict[str, Dict[str, int]] = defaultdict(lambda: {"count": 0, "bytes": 0})
    for rec in records:
        if "error" in rec:
            continue
        cat = str(rec.get("category", "other"))
        summary[cat]["count"] += 1
        summary[cat]["bytes"] += int(rec.get("size_bytes", 0) or 0)
    return dict(summary)


def total_files(records: List[Dict[str, object]]) -> int:
    return sum(1 for r in records if "error" not in r)


def total_size(records: List[Dict[str, object]]) -> int:
    return sum(int(r.get("size_bytes", 0) or 0) for r in records if "error" not in r)


def count_hidden(records: List[Dict[str, object]]) -> int:
    return sum(1 for r in records if r.get("hidden"))


def generate_bx_hash(source_path: str, file_count: int, directory_count: int, total_bytes: int) -> str:
    payload = f"{source_path}|{file_count}|{directory_count}|{total_bytes}|{time.time_ns()}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[::3][:10].upper()


def create_case_id(source_path: str, file_count: int, directory_count: int, total_bytes: int) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"BX-{stamp}-{generate_bx_hash(source_path, file_count, directory_count, total_bytes)}"


def create_case_directory(report_root: Path, source_path: str, file_count: int, directory_count: int, total_bytes: int) -> CaseInfo:
    now = datetime.now()
    year = now.strftime("%Y")
    month = now.strftime("%Y-%m")
    day = now.strftime("%Y-%m-%d")
    case_id = create_case_id(source_path, file_count, directory_count, total_bytes)
    case_dir = report_root / year / month / day / case_id
    metadata_dir = case_dir / "metadata"
    logs_dir = case_dir / "logs"
    archives_dir = case_dir / "archives"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    logs_dir.mkdir(parents=True, exist_ok=True)
    archives_dir.mkdir(parents=True, exist_ok=True)
    return CaseInfo(case_id=case_id, case_dir=case_dir, metadata_dir=metadata_dir, logs_dir=logs_dir, archives_dir=archives_dir, report_root=report_root)


def write_json(records: List[Dict[str, object]], case: CaseInfo) -> Path:
    out = case.metadata_dir / "scavenger_ledger.json"
    with out.open("w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2, ensure_ascii=False)
    return out


def write_csv(records: List[Dict[str, object]], case: CaseInfo) -> Path:
    out = case.metadata_dir / "scavenger_ledger.csv"
    fields = [
        "filename", "extension", "category", "size_bytes", "hidden", "is_symlink",
        "full_path", "relative_path", "new_path", "copied", "verified", "is_duplicate",
        "duplicate_of", "source_sha256", "destination_sha256", "copy_error", "verify_error",
        "created_time", "modified_time", "accessed_time", "error"
    ]
    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for rec in records:
            row = {k: rec.get(k, "") for k in fields}
            w.writerow(row)
    return out


def write_summary(records: List[Dict[str, object]], case: CaseInfo, source: str) -> Path:
    out = case.metadata_dir / "summary.txt"
    cats = category_summary(records)
    total = total_files(records)
    tsize = total_size(records)
    hidden = count_hidden(records)
    copied = sum(1 for r in records if r.get("copied"))
    verified = sum(1 for r in records if r.get("verified"))
    failed = sum(1 for r in records if r.get("copy_error") or r.get("verify_error") or r.get("error"))
    with out.open("w", encoding="utf-8") as fh:
        fh.write("BX FILE SCAVENGER\n")
        fh.write("=" * 70 + "\n\n")
        fh.write(f"Case ID       : {case.case_id}\n")
        fh.write(f"Generated     : {datetime.now().isoformat()}\n")
        fh.write(f"Source        : {source}\n")
        fh.write(f"Files Found   : {total:,}\n")
        fh.write(f"Hidden Files  : {hidden:,}\n")
        fh.write(f"Total Size    : {human_size(tsize)}\n")
        fh.write(f"Copied        : {copied:,}\n")
        fh.write(f"Verified      : {verified:,}\n")
        fh.write(f"Failures      : {failed:,}\n\n")
        fh.write("CATEGORY BREAKDOWN\n")
        fh.write("-" * 70 + "\n")
        for cat in ["audio", "video", "images", "documents", "archives", "android", "code", "other"]:
            info = cats.get(cat, {"count": 0, "bytes": 0})
            fh.write(f"{cat:<12} {info['count']:>8}  {human_size(info['bytes'])}\n")
    return out


def write_tree(root: str, case: CaseInfo) -> Path:
    out = case.metadata_dir / "directory_tree.txt"
    root_path = Path(root).resolve()
    lines: List[str] = [str(root_path)]

    def walk(path: Path, prefix: str = ""):
        try:
            entries = sorted(list(path.iterdir()), key=lambda p: (not p.is_dir(), p.name.lower()))
        except Exception as exc:
            lines.append(prefix + f"[ERROR: {exc}]")
            return
        for i, entry in enumerate(entries):
            last = i == len(entries) - 1
            connector = "└── " if last else "├── "
            lines.append(prefix + connector + entry.name)
            if entry.is_dir():
                ext = "    " if last else "│   "
                walk(entry, prefix + ext)

    walk(root_path)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


def write_manifest(records: List[Dict[str, object]], case: CaseInfo) -> Path:
    out = case.metadata_dir / "sha256_manifest.txt"
    with out.open("w", encoding="utf-8") as fh:
        for rec in records:
            if rec.get("verified") and rec.get("destination_sha256"):
                fh.write(f"{rec['destination_sha256']}  {rec['new_path']}\n")
    return out


def write_run_info(case: CaseInfo, source: str, output: Optional[str], destroy: bool, archive: bool, records: List[Dict[str, object]], directory_count: int, total_bytes: int) -> Path:
    out = case.case_dir / "run_info.json"
    data = {
        "case_id": case.case_id,
        "version": VERSION,
        "generated": datetime.now().isoformat(),
        "source": source,
        "output": output,
        "destroy": destroy,
        "archive": archive,
        "files_found": total_files(records),
        "directories_found": directory_count,
        "total_bytes": total_bytes,
    }
    out.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return out


def write_source_fingerprint(case: CaseInfo, source: str, records: List[Dict[str, object]], directory_count: int, total_bytes: int) -> Path:
    out = case.case_dir / "source_fingerprint.txt"
    out.write_text(
        "BX FILE SCAVENGER\n" +
        "=" * 70 + "\n\n" +
        f"Case ID:\n{case.case_id}\n\n" +
        f"Source:\n{source}\n\n" +
        f"Directories:\n{directory_count:,}\n\n" +
        f"Files:\n{total_files(records):,}\n\n" +
        f"Total Bytes:\n{total_bytes:,}\n",
        encoding="utf-8",
    )
    return out


def ensure_output_structure(output_root: Path) -> None:
    for cat in ["audio", "video", "images", "documents", "archives", "android", "code", "other", "duplicates", "metadata"]:
        (output_root / cat).mkdir(parents=True, exist_ok=True)


def unique_destination(dest: Path) -> Path:
    if not dest.exists():
        return dest
    stem = dest.stem
    suffix = dest.suffix
    parent = dest.parent
    for i in range(1, 1000000):
        candidate = parent / f"{stem}_{i:03d}{suffix}"
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Could not generate unique filename for {dest}")


def copy_records(records: List[Dict[str, object]], output_root: Path, progress: Optional[ProgressBar] = None) -> List[Dict[str, object]]:
    ensure_output_structure(output_root)
    total = len(records)
    progress = progress or ProgressBar(total, "COPY")
    current = 0
    for rec in records:
        current += 1
        if rec.get("error"):
            rec["copied"] = False
            rec["new_path"] = ""
            rec["copy_error"] = str(rec.get("error"))
            progress.update(current)
            continue
        src = Path(str(rec["full_path"]))
        category = str(rec.get("category", "other"))
        dest_dir = output_root / category
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = unique_destination(dest_dir / src.name)
        try:
            shutil.copy2(src, dest)
            rec["copied"] = True
            rec["new_path"] = str(dest)
            rec["copy_error"] = ""
        except Exception as exc:
            rec["copied"] = False
            rec["new_path"] = ""
            rec["copy_error"] = str(exc)
        progress.update(current)
    return records


def sha256_file(path: Path, block_size: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(block_size), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_records(records: List[Dict[str, object]], progress: Optional[ProgressBar] = None) -> List[Dict[str, object]]:
    total = len(records)
    progress = progress or ProgressBar(total, "VERIFY")
    current = 0
    seen: Dict[str, str] = {}
    for rec in records:
        current += 1
        if not rec.get("copied"):
            rec["verified"] = False
            rec["verify_error"] = "file not copied"
            rec["source_sha256"] = ""
            rec["destination_sha256"] = ""
            rec["is_duplicate"] = False
            rec["duplicate_of"] = ""
            progress.update(current)
            continue
        try:
            src = Path(str(rec["full_path"]))
            dst = Path(str(rec["new_path"]))
            src_hash = sha256_file(src)
            dst_hash = sha256_file(dst)
            rec["source_sha256"] = src_hash
            rec["destination_sha256"] = dst_hash
            rec["verified"] = src_hash == dst_hash
            rec["verify_error"] = "" if rec["verified"] else "sha256 mismatch"
            if src_hash in seen:
                rec["is_duplicate"] = True
                rec["duplicate_of"] = seen[src_hash]
            else:
                rec["is_duplicate"] = False
                rec["duplicate_of"] = ""
                seen[src_hash] = str(rec["full_path"])
        except Exception as exc:
            rec["verified"] = False
            rec["verify_error"] = str(exc)
            rec["source_sha256"] = ""
            rec["destination_sha256"] = ""
            rec["is_duplicate"] = False
            rec["duplicate_of"] = ""
        progress.update(current)
    return records


def verification_stats(records: List[Dict[str, object]]) -> Dict[str, int]:
    copied = sum(1 for r in records if r.get("copied"))
    verified = sum(1 for r in records if r.get("verified"))
    failed = sum(1 for r in records if r.get("copied") and not r.get("verified"))
    duplicates = sum(1 for r in records if r.get("is_duplicate"))
    return {"copied": copied, "verified": verified, "failed": failed, "duplicates": duplicates}


def all_verified(records: List[Dict[str, object]]) -> bool:
    copied = [r for r in records if r.get("copied")]
    return bool(copied) and all(r.get("verified") for r in copied)


def archive_output(output_root: Path, case: CaseInfo, chunk_mb: int = 256) -> List[Path]:
    case.archives_dir.mkdir(parents=True, exist_ok=True)
    tar_path = case.archives_dir / f"{case.case_id}.tar"
    parts: List[Path] = []
    with tarfile.open(tar_path, "w") as tar:
        tar.add(output_root, arcname=output_root.name)
    chunk_size = max(1, int(chunk_mb)) * 1024 * 1024
    with tar_path.open("rb") as src:
        part = 0
        while True:
            buf = src.read(chunk_size)
            if not buf:
                break
            part_path = case.archives_dir / f"{case.case_id}.tar.part{part:03d}"
            with part_path.open("wb") as dst:
                dst.write(buf)
            parts.append(part_path)
            part += 1
    try:
        tar_path.unlink()
    except Exception:
        pass
    manifest = case.archives_dir / "archive_parts.txt"
    with manifest.open("w", encoding="utf-8") as fh:
        for p in parts:
            fh.write(f"{p.name}\t{p.stat().st_size}\n")
    return parts


def protected_path(path: Path) -> bool:
    try:
        real = path.resolve()
    except Exception:
        real = path.absolute()
    return any(real == p for p in PROTECTED_PATHS)


def destroy_source(source: Path) -> None:
    if protected_path(source):
        raise ValueError(f"Refusing to destroy protected path: {source}")
    shutil.rmtree(source)


def make_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bx_file_scavenger", description="BitchX-style recursive file scavenger for Termux / Linux")
    p.add_argument("--start", required=True, help="Starting directory to scan")
    p.add_argument("--output", help="Destination directory for categorized copies")
    p.add_argument("--destroy", action="store_true", help="Destroy source after successful verification (requires --output)")
    p.add_argument("--archive", action="store_true", help="Create tar archive of output and split into chunks")
    p.add_argument("--chunk-size", type=int, default=256, help="Archive chunk size in MB (default 256)")
    p.add_argument("--report-root", default=str(DEFAULT_REPORT_ROOT), help="Base directory for BX case reports")
    p.add_argument("--no-color", action="store_true", help="Disable ANSI colors")
    return p


def validate_args(args: argparse.Namespace, ui: UI) -> None:
    source = Path(args.start)
    if not source.exists():
        ui.error(f"Source does not exist: {source}")
        raise SystemExit(1)
    if args.destroy and not args.output:
        ui.error("--destroy requires --output")
        raise SystemExit(1)
    if args.archive and not args.output:
        ui.error("--archive requires --output")
        raise SystemExit(1)


def emit_log(case: CaseInfo, name: str, text: str) -> None:
    try:
        p = case.logs_dir / name
        with p.open("a", encoding="utf-8") as fh:
            fh.write(text.rstrip() + "\n")
    except Exception:
        pass


def main(argv: Optional[List[str]] = None) -> int:
    args = make_parser().parse_args(argv)
    ui = UI(use_color=not args.no_color)
    validate_args(args, ui)

    source = Path(args.start).expanduser().resolve()
    output = Path(args.output).expanduser().resolve() if args.output else None
    report_root = Path(args.report_root).expanduser().resolve()

    ui.banner(str(source), str(output) if output else None, args.destroy, args.archive)
    ui.section("COUNT")
    ui.status("Counting files and directories")
    dir_count, file_count_est = count_tree(source)
    ui.success(f"Discovered {file_count_est:,} files in {dir_count:,} directories")

    ui.section("SCAN")
    scan_progress = ProgressBar(file_count_est, "SCAN", ui)
    records, scanned_dirs, scanned_files = scan_directory(source, scan_progress)
    categorize_records(records)
    tbytes = total_size(records)
    hidden = count_hidden(records)

    ui.summary(total_files(records), scanned_dirs, tbytes, category_summary(records))

    case = create_case_directory(report_root, str(source), total_files(records), scanned_dirs, tbytes)
    emit_log(case, "session.log", f"CASE {case.case_id} START {datetime.now().isoformat()} SOURCE={source}")

    if not output:
        ui.section("REPORTS")
        write_tree(str(source), case)
        write_json(records, case)
        write_csv(records, case)
        write_summary(records, case, str(source))
        write_run_info(case, str(source), None, False, False, records, scanned_dirs, tbytes)
        write_source_fingerprint(case, str(source), records, scanned_dirs, tbytes)
        ui.success(f"Reports saved to {case.case_dir}")
        ui.completion()
        return 0

    ui.section("COPY")
    copy_progress = ProgressBar(len(records), "COPY", ui)
    records = copy_records(records, output, copy_progress)
    copy_stats = {"copied": sum(1 for r in records if r.get("copied")), "failed": sum(1 for r in records if r.get("error") or r.get("copy_error"))}
    ui.success(f"Copied {copy_stats['copied']:,} files")
    if copy_stats["failed"]:
        ui.warning(f"{copy_stats['failed']:,} copy failures")

    ui.section("VERIFY")
    verify_progress = ProgressBar(len(records), "VERIFY", ui)
    records = verify_records(records, verify_progress)
    vstats = verification_stats(records)
    ui.success(f"Verified {vstats['verified']:,} files")
    if vstats["failed"]:
        ui.warning(f"{vstats['failed']:,} verification failures")
    if vstats["duplicates"]:
        ui.warning(f"{vstats['duplicates']:,} duplicate hashes detected")

    ui.section("REPORTS")
    write_tree(str(source), case)
    write_json(records, case)
    write_csv(records, case)
    write_summary(records, case, str(source))
    write_manifest(records, case)
    write_run_info(case, str(source), str(output), args.destroy, args.archive, records, scanned_dirs, tbytes)
    write_source_fingerprint(case, str(source), records, scanned_dirs, tbytes)
    ui.success(f"Reports saved to {case.case_dir}")

    if args.archive:
        ui.section("ARCHIVE")
        archive_progress = ProgressBar(100, "ARCHIVE", ui)
        archive_progress.update(1)
        parts = archive_output(output, case, args.chunk_size)
        archive_progress.update(100)
        ui.success(f"Archive split into {len(parts):,} chunks of up to {args.chunk_size} MB")

    if args.destroy:
        ui.section("DESTROY")
        if all_verified(records):
            try:
                destroy_source(source)
                ui.success(f"Destroyed source: {source}")
            except Exception as exc:
                ui.error(str(exc))
                ui.warning("Source preserved")
                return 2
        else:
            ui.error("Verification failed; source preserved")
            return 3

    ui.completion()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
