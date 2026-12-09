"""Atomic local persistence and compact daily Markdown archives."""

from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid

LOCAL_TIMEZONE = timezone(timedelta(hours=8))
REFRESH_POLICY = "07:00-empty-v1"


def local_now():
    return datetime.now(LOCAL_TIMEZONE)


def current_day():
    return local_now().date().isoformat()


def record_day(now=None):
    moment = now or local_now()
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=LOCAL_TIMEZONE)
    moment = moment.astimezone(LOCAL_TIMEZONE)
    return (moment - timedelta(hours=7)).date().isoformat()


def date_title(day):
    value = date.fromisoformat(day)
    return f"{value.year}年{value.month}月{value.day}日"


def normalise_items(items):
    if items is None:
        return []
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        raise ValueError("待办列表格式不正确，原数据未修改。")
    result, identities = [], set()
    for item in items:
        identity = str(item.get("id") or uuid.uuid4().hex)
        if identity in identities:
            identity = uuid.uuid4().hex
        identities.add(identity)
        result.append({"id": identity, "text": str(item.get("text", "")),
                       "checked": bool(item.get("checked", False))})
    return result


def atomic_write(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def record_items(record):
    result, seen = [], set()
    for item in record.get("items", []) + record.get("completed_archive", []) + record.get("earlier_items", []):
        if not item.get("text", "").strip():
            continue
        identity = item.get("id")
        if identity and identity in seen:
            continue
        seen.add(identity)
        result.append(item)
    return result


def record_notes(record):
    notes = list(record.get("earlier_notes", []))
    notes.append(record.get("note", ""))
    return list(dict.fromkeys(note for note in notes if isinstance(note, str) and note.strip()))


def to_markdown(record):
    lines = ["# " + record["date"], ""]
    title = record.get("title", "")
    if record.get("title_mode") == "custom" and title.strip():
        lines += [title.replace("\n", " "), ""]
    for item in record_items(record):
        text = item["text"].replace("\r", "").replace("\n", "\n  ")
        lines.append(f"- [{'x' if item.get('checked') else ' '}] {text}")
    notes = record_notes(record)
    if notes:
        lines += ["", "## 随记", "", "\n\n".join(notes)]
    return "\n".join(lines).rstrip() + "\n"


class DayStore:
    def __init__(self, data_file):
        self.data_file = Path(data_file)
        self.history_dir = self.data_file.parent / "history"
        self.legacy_records_dir = self.history_dir / ".records"

    def day_folder(self, day):
        value = date.fromisoformat(day)
        monday = value - timedelta(days=value.weekday())
        sunday = date.fromordinal(min(monday.toordinal() + 6, date.max.toordinal()))
        week = f"周_{monday.isoformat()}至{sunday.isoformat()}"
        return self.history_dir / f"{value.year:04d}年" / f"{value.month:02d}月" / week

    def markdown_path(self, day):
        day = date.fromisoformat(day).isoformat()
        return self.day_folder(day) / (day + ".md")

    def record_path(self, day):
        day = date.fromisoformat(day).isoformat()
        return self.day_folder(day) / ".records" / (day + ".json")

    def migrate_legacy_history(self):
        """Move old flat archives into year/month/week folders, keeping backups."""
        sources = list(self.history_dir.glob("*.md")) + list(self.legacy_records_dir.glob("*.json"))
        planned = []
        history_root = self.history_dir.resolve()
        for source in sources:
            try:
                day = date.fromisoformat(source.stem).isoformat()
            except ValueError:
                continue  # Leave unrelated files alone.
            destination = self.markdown_path(day) if source.suffix == ".md" else self.record_path(day)
            if not source.resolve().is_relative_to(history_root) or not destination.resolve().is_relative_to(history_root):
                raise ValueError("历史记录路径超出 history 目录，整理已停止。")
            planned.append((source, destination))
        if not planned:
            return 0
        stamp = datetime.now(timezone(timedelta(hours=8))).strftime("%Y%m%d-%H%M%S")
        backup = self.data_file.parent / "backups" / f"history-layout-{stamp}-{uuid.uuid4().hex[:8]}"
        # Back up every source and any existing destination before moving files.
        for source, destination in planned:
            for candidate in (source, destination):
                if candidate.exists():
                    copy = backup / candidate.relative_to(self.history_dir)
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(candidate, copy)
                    if candidate.read_bytes() != copy.read_bytes():
                        raise OSError("备份校验失败，原记录尚未移动。")
        for source, destination in planned:
            destination.parent.mkdir(parents=True, exist_ok=True)
            if destination.exists() and destination.stat().st_mtime_ns > source.stat().st_mtime_ns:
                # A newer record already exists; preserve it and retain the old copy in backups.
                source.unlink()
            else:
                os.replace(source, destination)
        if self.legacy_records_dir.exists() and not any(self.legacy_records_dir.iterdir()):
            if self.legacy_records_dir.resolve().parent == history_root:
                self.legacy_records_dir.rmdir()
        return len(planned)

    def load_state(self):
        self.migrate_legacy_history()
        if not self.data_file.exists():
            return {}
        state = json.loads(self.data_file.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise ValueError("data.json 的内容格式不正确，原文件未修改。")
        return state

    def save_day(self, record):
        day = date.fromisoformat(record["date"]).isoformat()
        atomic_write(self.record_path(day), json.dumps(record, ensure_ascii=False, indent=2))
        atomic_write(self.markdown_path(day), to_markdown(record))

    def save(self, record):
        # The current state remains recoverable even if exporting Markdown fails.
        atomic_write(self.data_file, json.dumps(record, ensure_ascii=False, indent=2))
        self.save_day(record)

    def read_day(self, day):
        day = date.fromisoformat(day).isoformat()
        source = self.record_path(day)
        if not source.exists():
            source = self.legacy_records_dir / (day + ".json")
        if source.exists():
            record = json.loads(source.read_text(encoding="utf-8"))
            if not isinstance(record, dict):
                raise ValueError("这一天的记录格式不正确。")
            return record
        markdown = self.markdown_path(day)
        if not markdown.exists():
            markdown = self.history_dir / (day + ".md")
        if markdown.exists():
            return {"date": day, "markdown": markdown.read_text(encoding="utf-8")}
        return None

    def has_day(self, day):
        day = date.fromisoformat(day).isoformat()
        return any(path.exists() for path in (
            self.markdown_path(day), self.record_path(day),
            self.history_dir / (day + ".md"), self.legacy_records_dir / (day + ".json")))

    def prepare_state(self, state, today, reset_legacy=True):
        state = dict(state)
        saved_day = state.get("date", today)
        date.fromisoformat(saved_day)
        state["date"] = saved_day
        state["items"] = normalise_items(state.get("items"))
        state["completed_archive"] = normalise_items(state.get("completed_archive"))
        state["earlier_items"] = normalise_items(state.get("earlier_items"))
        state["earlier_notes"] = record_notes({"earlier_notes": state.get("earlier_notes", [])})
        known_policy = state.get("refresh_policy") == REFRESH_POLICY
        if saved_day == today and known_policy:
            return state
        if not known_policy and not reset_legacy:
            return state  # Before 07:00, keep the old session until the morning boundary.
        has_content = bool(record_items(state) or record_notes(state) or state.get("title_mode") == "custom")
        if has_content or self.has_day(saved_day):
            self.save_day(state)
        # If a previous save was interrupted, recover today's existing record.
        existing = self.read_day(today)
        if existing and "items" in existing and existing.get("refresh_policy") == REFRESH_POLICY:
            for key in ("date", "title", "title_mode", "note", "items", "completed_archive", "earlier_items", "earlier_notes", "refresh_policy"):
                if key in existing:
                    state[key] = existing[key]
            return state
        # One-time upgrade: an old version may already have called today's stale
        # cache "today". Keep that content in history, without restoring it on screen.
        earlier_items, earlier_notes, seen = [], [], set()
        snapshots = [state] if saved_day == today else []
        if existing and "items" in existing:
            snapshots.append(existing)
        for snapshot in snapshots:
            for item in record_items(snapshot):
                if item["id"] not in seen:
                    earlier_items.append(dict(item))
                    seen.add(item["id"])
            earlier_notes.extend(record_notes(snapshot))
            if snapshot.get("title_mode") == "custom" and snapshot.get("title", "").strip():
                earlier_notes.append("原标题：" + snapshot["title"])
        state.update(date=today, title=date_title(today), title_mode="date", note="",
                     refresh_policy=REFRESH_POLICY, completed_archive=[], items=[],
                     earlier_items=earlier_items, earlier_notes=list(dict.fromkeys(earlier_notes)))
        return state
