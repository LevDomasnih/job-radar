"""Pure Telegram HTML rendering. Never call providers or shorten job summaries."""
from datetime import UTC, datetime
from html import escape
import re
from urllib.parse import quote, urlsplit

from job_radar.platform.assessment_components import component_notice

UNSAFE_URL_CHAR = re.compile(r'[\s\x00-\x1f]')


def http_url(value):
    try:
        parts = urlsplit(value or "")
        if (parts.scheme not in {"https", "http"} or not parts.hostname
                or parts.username or parts.password or UNSAFE_URL_CHAR.search(value)):
            return None
        parts.port  # Validate malformed ports, too.
        return value
    except (ValueError, TypeError):
        return None


def run_url(origin, run_id):
    origin = http_url(origin)
    if not origin:
        raise ValueError("Configure a valid dashboard origin for Telegram links")
    parts = urlsplit(origin)
    if parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise ValueError("Dashboard origin must not contain a path, query or fragment")
    return origin.rstrip("/") + "/runs/" + quote(run_id, safe="")


def units(text):
    # Telegram entities use UTF-16; this also conservatively bounds message size
    # for non-BMP characters such as emoji. Count visible text, not HTML markup.
    return len(text.encode("utf-16-le")) // 2


def take_text(text, limit):
    used = end = 0
    for i, char in enumerate(text):
        used += units(char)
        if used > limit:
            break
        end = i + 1
    if end < len(text):
        boundary = max(text.rfind("\n", 0, end), *(text.rfind(mark, 0, end) + 1 for mark in (". ", "? ", "! ")))
        if boundary <= end // 2:
            boundary = text.rfind(" ", 0, end)
        if boundary > end // 2:
            end = boundary
    return text[:end].rstrip(), text[end:].lstrip()


def caption(text, limit):
    text = " ".join(text.split())
    return text if units(text) <= limit else take_text(text, limit - 1)[0] + "…"


def digest_messages(jobs, *, url, status, progress, mode, created_at):
    """Pack whole job cards where possible; split oversized cards at text boundaries.

    A job is attached to the page containing its last paragraph. Only acceptance
    of that page marks it notified. Every page has its own run-results button.
    """
    root = url.rsplit("/runs/", 1)[0]
    overview_url = root + "/overview"
    matches = sum(not j.get("review") for j in jobs)
    reviews = len(jobs) - matches
    counts = []
    if matches:
        counts.append(f"{matches} match" + ("es" if matches != 1 else ""))
    if reviews:
        counts.append(f"{reviews} for review")
    title = " · ".join(counts) or "No new matches"
    from .run_alerts import status_label
    label = status_label(status, progress)
    task = "Digest" if mode == "notify" else "Run"
    timestamp = datetime.fromisoformat(created_at).astimezone(UTC).strftime("%d %b %Y · %H:%M UTC")
    activity = " · ".join(f"{progress.get(k, 0)} {name}" for k, name in [("new", "new"), ("evaluated", "evaluated"), ("cached", "cached"), ("pending", "pending"), ("deferred", "deferred"), ("failed", "failed")] if progress.get(k))
    header = f"<b>JOB RADAR</b> · {escape(title)}\n{task} {escape(label.lower())} · {timestamp}"
    if activity:
        header += "\n" + escape(activity)
    from job_radar.platform.run_alerts import message, failure_code
    if failure := failure_code(progress):
        header += "\n\n<b>Action needed</b>\n" + escape(message(failure))
    if jobs:
        header += "\n<i>Based on unverified posting claims.</i>"
    pages = [{"body": [], "used": 0, "jobs": []}]
    # Leave room for the header, footer and part label, measured in visible UTF-16.
    capacity = 3400

    def page_break():
        pages.append({"body": [], "used": 0, "jobs": []})

    def append(html, length, gap="\n\n"):
        page = pages[-1]
        prefix = gap if page["body"] else ""
        page["body"].append(prefix + html)
        page["used"] += units(prefix) + length

    for index, job in enumerate(jobs, 1):
        rank = job["ranking"]
        state = "Needs review" if job.get("review") else "Provisional match" if rank["provisional"] else "Match"
        marker = "🟡" if job.get("review") else "🟢"
        scope = [caption(job["company"], 200)]
        if job.get("work_mode"):
            scope.append(job["work_mode"].capitalize())
        score_line = f"{marker} {job['match']:.1f}/10 · {state}"
        rating_line = " · ".join(f"{c['name']} {c['value']:g}/10" for c in rank["components"] if c["id"] in {"technical_fit"})
        evidence = f"{rank['coverage']:.0%} evidence coverage"
        # (visible text, HTML wrapper). User/model data is escaped only here.
        segments = [(score_line, "b", "\n\n"), (caption(job["title"], 500), "b", "\n"), (" · ".join(scope), "", "\n"),
                    (job["summary"] or "No summary available. Open the assessment for evidence.", "", "\n\n")]
        fit_summary = job.get("fit_summary") or (job.get("assessment") or {}).get("fit_summary") or ""
        if fit_summary:
            segments.append(("Fit: " + fit_summary, "", "\n\n"))
        if rating_line:
            segments.append((rating_line, "i", "\n\n"))
        assessment = job.get('assessment') or {}
        if notice := component_notice(assessment):
            segments.append((notice, 'i', '\n'))
        if 'bonus' in assessment or 'equity' in assessment:
            benefits = ' · '.join(f"{label}: " + {'yes': 'Yes', 'no': 'No'}.get(assessment.get(name, {}).get('value'), 'Unknown')
                                  for name, label in [('bonus', 'Bonuses'), ('equity', 'Equity')])
            segments.append((benefits, '', '\n'))
        segments.append((evidence, "i", "\n"))
        if job.get("review"):
            issues = rank["unmet"] + rank["unknown"] + rank.get("cautions", [])
            if issues:
                text = "Check: " + ", ".join(issues[:3])
                if len(issues) > 3:
                    text += f" and {len(issues)-3} more"
                segments.append((text, "i", "\n"))
        detail = f"{root}/jobs/{job['id']}"
        links = f'<a href="{escape(detail, quote=True)}">View assessment</a>'
        link_length = units("View assessment")
        original = http_url(job.get("url"))
        if original and len(original) <= 2000:
            links += f' · <a href="{escape(original, quote=True)}">Original posting ↗</a>'
            link_length += units(" · Original posting ↗")
        total = sum(units(text) + units(gap) for text, _, gap in segments) + link_length
        if pages[-1]["body"] and total > capacity - pages[-1]["used"] - 2:
            page_break()
        for text, tag, gap in segments:
            while text:
                remaining = capacity - pages[-1]["used"] - (units(gap) if pages[-1]["body"] else 0)
                if remaining < 16:
                    page_break()
                    append(f"<i>Job {index} · continued</i>", units(f"Job {index} · continued"))
                    continue
                chunk, rest = take_text(text, remaining)
                rendered = escape(chunk)
                append(f"<{tag}>{rendered}</{tag}>" if tag else rendered, units(chunk), gap)
                text = rest
                if text:
                    page_break()
                    append(f"<i>Job {index} · continued</i>", units(f"Job {index} · continued"))
        if pages[-1]["used"] + 2 + link_length > capacity:
            page_break()
            append(f"<i>Job {index} · continued</i>", units(f"Job {index} · continued"))
        append(links, link_length)
        pages[-1]["jobs"].append(job)
    if not jobs:
        append("No new vacancies meet your notification settings.", units("No new vacancies meet your notification settings."))
    messages = []
    for i, page in enumerate(pages, 1):
        part = f"\n<i>Part {i} of {len(pages)}</i>" if len(pages) > 1 else ""
        messages.append({"text": header + part + "\n\n" + "".join(page["body"]),
                         "parse_mode": "HTML", "reply_markup": {"inline_keyboard": [[{"text": "Open Overview →", "url": overview_url}]]}, "jobs": page["jobs"]})
    return messages
