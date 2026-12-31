"""Opt-in local health history. The store is separate from exports and recovery records."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, time, timedelta, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import stat
import sys
from uuid import uuid4

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import SKILL_VERSION
from scripts.diagnosis_summary import build_summary, device_facts, test_info, validate_summary, SCHEMA as SUMMARY
from scripts.player_context import METRICS, SOURCES, readings, timestamp
from scripts.quality_advice import normalized_settings
from scripts.validate import ValidationError, is_reparse_or_link, private_folder

SCHEMA = "health_history.v1"
FOLDER = "HealthHistory"
LIMIT = 16 * 1024 * 1024
TRACE_SOURCES = set(SOURCES) | {"windows", "table", "hwinfo", "presentmon", "lhm", "ohm", "lhm_csv"}
REMIND_STATES = {"verified", "reboot_pending", "unverified"}
REPLIES = ("defer", "done", "recurred", "dismiss")
INVALID = "本机健康档案无法安全读取或写入，原记录保留。"


def _require(ok, message=INVALID):
    if not ok:
        raise ValidationError(message)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _ordinary(file, *, missing=False):
    try:
        info = file.lstat()
    except FileNotFoundError:
        _require(missing)
        return None
    _require(not is_reparse_or_link(file) and stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info


def _read(folder):
    if folder is None:
        return None
    file = folder / "history.json"
    info = _ordinary(file, missing=True)
    if info is None:
        return None
    _require(0 < info.st_size <= LIMIT)
    with file.open(mode="rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())))
        raw = stream.read(LIMIT + 1)
    _require(len(raw) == info.st_size)
    try:
        doc = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
        _require(isinstance(doc, dict) and doc.keys() == {"schema", "state", "entries"}
                 and doc["schema"] == SCHEMA and doc["state"] in ("active", "paused")
                 and isinstance(doc["entries"], list))
        ids = set()
        for entry in doc["entries"]:
            _validate_entry(entry)
            if entry.get("reminder"):
                key = entry["reminder"]["id"]
                _require(key not in ids)
                ids.add(key)
        return doc
    except (TypeError, ValueError, KeyError, RecursionError, OverflowError):
        raise ValidationError(INVALID) from None


@contextmanager
def _lock(folder):
    """Serialize writers. OS locks are released even if the host terminates."""
    file = folder / "history.lock"
    existing = _ordinary(file, missing=True)
    with (file.open(mode="r+b") if existing else file.open(mode="x+b")) as handle:
        _require(os.path.samestat(_ordinary(file), os.fstat(handle.fileno())))
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def _write(folder, old, doc):
    data = _bytes(doc)
    _require(len(data) <= LIMIT, "健康档案已满，请先查看并决定是否清除。")
    file = folder / "history.json"
    tmp = folder / ("pending-" + uuid4().hex + ".tmp")
    created = None
    try:
        with tmp.open(mode="xb") as out:
            created = os.fstat(out.fileno())
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        _require(private_folder(FOLDER) == folder and _read(folder) == old
                 and os.path.samestat(_ordinary(tmp), created))
        tmp.replace(file)
        _require(_read(folder) == doc)
    finally:
        if created and private_folder(FOLDER) == folder and tmp.exists() and os.path.samestat(_ordinary(tmp), created):
            tmp.unlink()


def _status(doc):
    return {"state": doc["state"] if doc else "off", "count": len(doc["entries"]) if doc else 0,
            "retention_months": 12}


def _now():
    # Entries and delivered diagnoses are both timestamped to the UTC second.
    return datetime.now(timezone.utc).replace(microsecond=0)


def _cutoff(now):
    try:
        return now.replace(year=now.year - 1)
    except ValueError:  # February 29
        return now.replace(year=now.year - 1, day=28)


def _current():
    folder = private_folder(FOLDER)
    doc = _read(folder)
    since = _cutoff(_now())
    if doc and any(timestamp(e["diagnosed_at"]) < since for e in doc["entries"]):
        with _lock(folder):
            old = _read(folder)
            _require(old is not None)
            doc = dict(old, entries=[e for e in old["entries"] if timestamp(e["diagnosed_at"]) >= since])
            if doc != old:
                _write(folder, old, doc)
    return doc


def status():
    return _status(_current())


def _switch(state, *, create=False):
    folder = private_folder(FOLDER, create=create)
    message = "请先明确开启健康档案。"
    _require(folder is not None, message)
    with _lock(folder):
        old = _read(folder)
        _require(create or old is not None, message)
        new = dict(schema=SCHEMA, state=state, entries=old["entries"] if old else [])
        if old != new:
            _write(folder, old, new)
        return _status(new)


def enable():
    """Call only after the player opts into local automatic retention."""
    return _switch("active", create=True)


def pause():
    return _switch("paused")


def resume():
    return _switch("active")


def _validate_entry(entry):
    _require(isinstance(entry, dict) and entry.get("kind") in ("diagnosis", "feedback", "quality", "trial", "update", "repair")
             and entry.get("region") in (None, "cn", "global"))
    core = entry.copy()
    core.pop("kind")
    core.pop("region")
    if "review" in core:
        from scripts.update_check import STATES, TOPICS
        review = core.pop("review")
        _require(entry["kind"] in ("diagnosis", "quality", "update") and isinstance(review, dict)
                 and review.keys() == TOPICS.keys() and all(value in STATES for value in review.values()))
    if entry["kind"] == "repair":
        reminder = core.pop("reminder")
        repair = core["repair"]
        _require(repair and not core["incident_at"] and core["test"]["outcome"] == "not_tested")
        if repair["state"] in REMIND_STATES and not core["system_stop"]:
            _require(isinstance(reminder, dict) and reminder.keys() == {"id", "status", "until"}
                     and re.fullmatch(r"[0-9a-f]{16}", reminder["id"])
                     and reminder["status"] in ("pending", "superseded", *REPLIES)
                     and (reminder["status"] not in ("done", "recurred") or repair["state"] == "verified"))
            if reminder["status"] == "defer":
                _require(timestamp(reminder["until"]) is not None
                         and timestamp(reminder["until"]).isoformat(timespec="seconds") == reminder["until"])
            else:
                _require(reminder["until"] is None)
        else:
            _require(reminder is None)
    if entry["kind"] == "trial":
        from scripts.quality_trial import CHANGES, FRAMES, SAMPLED
        trial = core.pop("trial")
        _require(isinstance(trial, dict) and trial.keys() == {"change", "before", "after", "comparable", "compared"}
                 and (trial["change"] is None or trial["change"] in CHANGES) and type(trial["comparable"]) is bool)
        for side in ("before", "after"):
            values = trial[side]
            _require(isinstance(values, dict) and values and values.keys() <= set(SAMPLED) | FRAMES.keys())
            for k, n in values.items():
                high = METRICS[k][3] if k in METRICS else (600000 if k == "p99_ms" else 1000000)
                _require(type(n) in (int, float) and 0 <= n <= high)
        compared = trial["compared"]
        _require(isinstance(compared, list) and len(compared) == len(set(compared))
                 and set(compared) <= trial["before"].keys() & trial["after"].keys()
                 and trial["comparable"] == bool(compared))
    traces = core.pop("readings")
    _require(isinstance(traces, list) and len(traces) <= 5 and not {"history", "schema_version"}.intersection(core))
    for trace in traces:
        _require(isinstance(trace, dict) and trace.keys() == {"source", "values"}
                 and trace["source"] in TRACE_SOURCES)
        readings(trace["values"])
    settings = core.pop("settings")
    _require(isinstance(settings, dict) and settings == normalized_settings({"values": settings})["values"])
    checked = validate_summary(dict(core, schema_version=SUMMARY, history=[]))
    _require(checked == dict(core, schema_version=SUMMARY, history=[]))


def summary_from_entry(entry):
    """Convert one player-selected diagnosis or retest into a permission-free comparison baseline."""
    _require(isinstance(entry, dict) and entry.get("kind") in ("diagnosis", "feedback"))
    try:
        _validate_entry(entry)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        raise ValidationError(INVALID) from None
    core = {key: value for key, value in entry.items() if key not in {"kind", "readings", "settings", "region", "review"}}
    return validate_summary(dict(core, schema_version=SUMMARY, history=[]))


def _averages(report, item):
    start = timestamp(item["test"]["test_at"])
    minutes = item["test"]["minutes"]
    incident = timestamp(item["incident_at"])
    traces = []
    for trace in report.get("monitoring", [])[:5]:
        origin = timestamp(trace.get("start_utc"))
        if start and (not origin or not minutes or origin + timedelta(seconds=trace.get("first_s", 0)) < start
                      or origin + timedelta(seconds=trace["duration_s"]) > start + timedelta(minutes=minutes)):
            continue
        if trace.get("source") not in TRACE_SOURCES:
            continue
        block = trace
        if incident:
            window = trace.get("window") or {}
            if timestamp(window.get("at_utc")) != incident:
                continue
            block = window.get("before", {})
        ambiguous = {"ambiguous", "mixed_gpu"}.intersection(trace.get("warnings", []))
        values = {key: stat["avg"] for key, stat in block.get("metrics", {}).items()
                  if key in METRICS and "avg" in stat and not (ambiguous and
                  (key.startswith("gpu_") or key in ("hotspot_c", "vram_mb")))}
        if values:
            traces.append({"source": trace["source"], "values": readings(values)})
    return traces


def _observation(report, kind):
    """Use common bounded measurements, with no invented fault or test result."""
    at = timestamp(report.get("generated_at_utc"))
    _require(at is not None)
    pref = report.get("input", {})
    test = report.get("test_info") or test_info(scenario=pref.get("scenario", "unknown"),
                                               game_version=pref.get("game_version"))
    settings = normalized_settings((report.get("game_config") or {}).get("user_settings"))["values"]
    metrics = report.get("trial") or pref
    performance = {key: metrics[key] for key in ("target_fps", "resolution") if metrics.get(key)}
    return dict(kind=kind, diagnosed_at=at.isoformat(timespec="seconds"), incident_at=None, region=None,
                branch="unknown", device=device_facts(report), settings=settings, test=test, monitor={}, budget={},
                performance=performance, readings=[], checks=[], repair={}, signals=[], system_stop=False)


def _with_review(item, report):
    if report.get("checkup"):
        item["review"] = {key: row["state"] for key, row in report["checkup"]["items"].items()}
    _validate_entry(item)
    return item


def health_entry(report):
    if ((report.get("redaction") or {}).get("applied") is not True
            or "incident_choices" in (report.get("analysis") or {})):
        return None
    plan = report.get("repair_plan") or {}
    if (report.get("mode") == "windows_repair" and plan.get("purpose") == "windows_repair"
            and report.get("schema_version") in ("m2.v1", "repair_request.v1")):
        if not report.get("repair_outcome") or plan.get("status") not in ("completed", "stopped"):
            return None
        item = _observation(report, "repair")
        row, = plan["agent"]
        state = row["repair_state"]
        scope = report.get("analysis", {}).get("scope", {})
        item["system_stop"] = bool(scope.get("system_stop") or scope.get("fatal_hardware_error"))
        item["repair"] = dict(action=row["id"], state=state, undo=row.get("undo", False))
        item["reminder"] = (dict(id=uuid4().hex[:16], status="pending", until=None)
                            if state in REMIND_STATES and not item["system_stop"] else None)
        # Hardware and settings in the preview predate the operation. Do not treat them as a new measurement.
        item.update(settings={}, device=device_facts({}), performance={})
        _validate_entry(item)
        return item
    if report.get("mode") == "update_check" and report.get("schema_version") == "update_check.v1":
        item = _observation(report, "update")
        item.update(device=report["device"], region=report.get("region"))
        return _with_review(item, report)
    if report.get("mode") == "quality" and report.get("schema_version") == "quality.v1":
        return _with_review(_observation(report, "quality"), report)
    if report.get("mode") == "quality_trial" and report.get("schema_version") == "quality_trial.v1":
        item = _observation(report, "trial")
        result = report["trial"]
        item["trial"] = dict(change=result["change"], comparable=result["comparable"], compared=list(result["deltas"]),
                             before=result["before"]["values"], after=result["after"]["values"])
        _validate_entry(item)
        return item
    if report.get("schema_version") != "m2.v1" or plan.get("purpose") != "diagnosis":
        return None
    item = build_summary(dict(report, prior_rounds=[]))
    del item["schema_version"], item["history"]
    settings = (report.get("game_config") or {}).get("user_settings")
    item.update(readings=_averages(report, item), kind="feedback" if report.get("mode") == "feedback" else "diagnosis",
                settings=normalized_settings(settings)["values"], region=(report.get("network") or {}).get("region"))
    analysis = report.get("analysis") or {}
    if analysis.get("status") == "historical" or (analysis.get("scope") or {}).get("historical"):
        # Retain the visit, but do not bind an older log or its samples to the current device or scene.
        item.update(incident_at=None, readings=[], signals=[], budget={}, monitor={},
                    performance={k: v for k, v in item["performance"].items() if k in ("resolution", "target_fps")})
    return _with_review(item, report)


def record(report):
    """Save only the current redacted observation, never its earlier rounds or plan."""
    folder = private_folder(FOLDER)
    doc = _current()
    if not doc or doc["state"] != "active":
        return _status(doc)["state"]
    item = health_entry(report)
    now = _now()
    if item is None or not _cutoff(now) <= timestamp(item["diagnosed_at"]) <= now:
        return "skipped"
    with _lock(folder):
        old = _read(folder)
        if not old or old["state"] != "active":
            return _status(old)["state"]
        entries = list(old["entries"])
        if item["kind"] == "repair":
            for n, other in enumerate(entries):
                if other["kind"] != "repair" or other["repair"]["action"] != item["repair"]["action"]:
                    continue
                if dict(other, reminder=item["reminder"]) == item:
                    return "duplicate"
                prior = other.get("reminder")
                if (prior and prior["status"] in ("pending", "defer")
                        and item["repair"]["state"] in ("restored", *REMIND_STATES)
                        and timestamp(other["diagnosed_at"]) <= timestamp(item["diagnosed_at"])):
                    entries[n] = dict(other, reminder=dict(prior, status="superseded", until=None))
        elif item in entries:
            return "duplicate"
        entries = sorted([*entries, item], key=lambda row: timestamp(row["diagnosed_at"]))
        _write(folder, old, dict(old, entries=entries))
    return "saved"


def respond(key, reply):
    """Update one outstanding note only. A reply cannot certify any Windows change."""
    _require(reply in REPLIES and isinstance(key, str) and re.fullmatch(r"[0-9a-f]{16}", key))
    folder = private_folder(FOLDER)
    _require(folder is not None)
    with _lock(folder):
        old = _read(folder)
        _require(old and old["state"] == "active")
        now = _now()
        entries = list(old["entries"])
        for n, entry in enumerate(entries):
            note = entry.get("reminder")
            if not note or note["id"] != key:
                continue
            _require(note["status"] in ("pending", "defer")
                     and _cutoff(now) <= timestamp(entry["diagnosed_at"]) <= now
                     and (reply in ("defer", "dismiss") or entry["repair"]["state"] == "verified"))
            until = (now + timedelta(days=7)).isoformat(timespec="seconds") if reply == "defer" else None
            updated = dict(note, status=reply, until=until)
            entries[n] = dict(entry, reminder=updated)
            _write(folder, old, dict(old, entries=entries))
            return updated
    raise ValidationError("这条提醒已失效。")


def due_reminders(entries):
    now = _now()
    result = []
    for entry in reversed(entries):
        note = entry.get("reminder")
        if (note and note["status"] in ("pending", "defer") and not entry["system_stop"]
                and (not note["until"] or timestamp(note["until"]) <= now)):
            result.append(dict(entry["repair"], id=note["id"], at=entry["diagnosed_at"]))
    return result


def _monthly(rows, events, tests, since, now):
    """Bucket the three independent clocks in local time. Empty data is not evidence of stability."""
    if not rows:
        return []
    first, last = since.astimezone(), now.astimezone()
    start = 12 * first.year + first.month - 1
    end = 12 * last.year + last.month - 1
    months = {}
    for n in range(start, end + 1):
        year, index = divmod(n, 12)
        key = f"{year:04d}-{index + 1:02d}"
        partial = n == end or (n == start and (first.day != 1 or first.time() != time.min))
        months[key] = dict(month=key, partial=partial, entries=0, crashes=None, retests=None)

    def month(stamp):
        return months[timestamp(stamp).astimezone().strftime("%Y-%m")]

    for row in rows:
        month(row["diagnosed_at"])["entries"] += 1
    for event in events:
        if event["type"] == "crash":
            bucket = month(event["at"])
            bucket["crashes"] = (bucket["crashes"] or 0) + 1
    for test in tests:
        bucket = month(test["at"])
        if bucket["retests"] is None:
            bucket["retests"] = dict(recurred=0, no_recurrence=0, inconclusive=0)
        bucket["retests"][test["outcome"]] += 1
    return list(months.values())


def show(*, days=None, lang="zh-CN"):
    """Return the selected local timeline. A repeat report is not a new crash."""
    from scripts.history_events import history_events, recurrence_notes, retest_events
    from scripts.history_performance import performance_series
    _require(days is None or type(days) is int and 1 <= days <= 366, "请指定 1–366 天。")
    doc = _current()
    now = _now()
    since = max(_cutoff(now), now - timedelta(days=days or 366))
    rows = [e for e in doc["entries"] if since <= timestamp(e["diagnosed_at"]) <= now] if doc else []
    events = history_events(rows, since=since, now=now)
    tests = retest_events(rows, since=since, now=now, events=events)
    months = _monthly(rows, events, tests, since, now)
    series = performance_series(rows, since=since, now=now)
    return dict(_status(doc), entries=rows, count=len(rows), days=days,
                crash_count=sum(m["crashes"] or 0 for m in months), trends=dict(months=months, series=series),
                recurrence=recurrence_notes(events, since=since, now=now),
                schema_version="health_view.v1", skill_version=SKILL_VERSION, lang=lang,
                mode="health_history", redaction={"applied": True})


def clear(*, confirmation=None):
    """Require a separate confirmation bound to this folder and exact revision."""
    folder = private_folder(FOLDER)
    if not folder or not _read(folder):
        _require(confirmation is None)
        return dict(_status(None), status="empty")
    with _lock(folder):
        old = _read(folder)
        _require(old is not None)
        if not old["entries"] and confirmation is None:
            return dict(_status(old), status="empty")
        meta = _ordinary(folder / "history.json")
        scope = _bytes([str(folder), meta.st_ino, meta.st_mtime_ns, old])
        token = "CLEAR-" + hashlib.sha256(scope).hexdigest()[:24]
        if confirmation is None:
            return dict(_status(old), status="preview", confirm_token=token)
        _require(old["entries"] and confirmation == token, "档案已变化，请重新预览。")
        new = dict(old, entries=[])
        _write(folder, old, new)
        return dict(_status(new), status="cleared")


def active_entries():
    """Only enabled histories participate in automatic reviews. A bad file never stops diagnosis."""
    try:
        doc = _current()
        if doc and doc["state"] == "active":
            now = _now()
            return [e for e in doc["entries"] if timestamp(e["diagnosed_at"]) <= now]
    except (ValidationError, OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError):
        pass
    return []


def save_completed(report):
    """Call at the delivery boundary. Persistence must not obscure a successful diagnosis."""
    try:
        code = record(report)
    except (ValidationError, OSError, TypeError, KeyError, AttributeError, ValueError, RuntimeError, OverflowError):
        code = "unavailable"
    if code == "unavailable":
        return ("Health history unavailable. This result could not be saved. Check the local store and permissions."
                if report.get("lang") == "en" else "本机健康档案不可用，本次记录未能确认保存。请检查档案和权限。")
    return ""


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(allow_abbrev=False, description="管理本机健康档案。开启后自动保存最近 12 个月的脱敏结果。")
    commands = parser.add_subparsers(dest="command", required=True)
    actions = {"enable": enable, "pause": pause, "resume": resume, "status": status}
    for action in actions:
        commands.add_parser(action)
    view = commands.add_parser("show", allow_abbrev=False)
    view.add_argument("--days", type=int)
    view.add_argument("--lang", choices=("zh-CN", "en"), default="zh-CN")
    view.add_argument("--format", choices=("json", "html", "markdown"), default="json")
    view.add_argument("--output", help="只可另存新的 HTML 或 Markdown 报告")
    commands.add_parser("clear", allow_abbrev=False).add_argument("--confirm")
    response = commands.add_parser("respond", allow_abbrev=False)
    response.add_argument("id")
    response.add_argument("reply", choices=REPLIES)
    try:
        args = parser.parse_args(argv)
        if args.command == "respond":
            print(json.dumps(respond(args.id, args.reply)))
        elif args.command == "show":
            report = show(days=args.days, lang=args.lang)
            if args.format == "html":
                from scripts.report_html_report import render_html_report
                text = render_html_report(report)
            elif args.format == "markdown":
                from scripts.report_markdown_report import render_markdown_report
                text = render_markdown_report(report)
            else:
                _require(not args.output, "请先选择 HTML 或 Markdown 格式。")
                text = json.dumps(report, ensure_ascii=False)
            if args.output:
                from scripts.report_writer import write_report_file
                write_report_file(args.output, text, fmt=args.format, local_appdata=os.environ.get("LOCALAPPDATA"))
            print(text)
        else:
            result = clear(confirmation=args.confirm) if args.command == "clear" else actions[args.command]()
            print(json.dumps(result, ensure_ascii=False))
        return 0
    except SystemExit as exc:
        return exc.code
    except (ValidationError, OSError, ValueError, RuntimeError):
        print("无法处理本机健康档案，请检查路径、权限及确认范围。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
