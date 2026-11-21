import hashlib
import html
import json
import re
from html.parser import HTMLParser

from job_radar.models import Enrichment, WireJob
from job_radar.platform.locations import clean_location


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in {"p", "br", "div", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in {"p", "div", "li", "h1", "h2", "h3"}:
            self.parts.append("\n")


def plain_text(value: str) -> str:
    parser = TextParser()
    parser.feed(value)
    return re.sub(r"[ \t]+", " ", html.unescape(" ".join(parser.parts))).strip()


def normalize(job: WireJob, raw: dict) -> dict:
    e = job.enrichment or Enrichment()
    row = {
        "source": "freehire", "source_job_id": job.external_id,
        "public_slug": job.public_slug, "company": job.company, "title": job.title,
        "description": plain_text(job.description or ""), "original_url": job.url,
        "location": clean_location(job.location), "countries": json.dumps(sorted({c.upper() for c in job.countries})),
        "regions": json.dumps(sorted(set(job.regions))), "work_mode": job.work_mode,
        "seniority": e.seniority, "category": e.category, "employment_type": e.employment_type,
        "company_type": e.company_type,
        "salary_min": e.salary_min, "salary_max": e.salary_max,
        "salary_currency": e.salary_currency, "salary_period": e.salary_period,
        # Upstream ranges have no guaranteed base/bonus/TC discriminator. Never relabel as base.
        "salary_kind": "unspecified" if e.salary_min is not None or e.salary_max is not None else None,
        "posted_at": job.posted_at.isoformat() if job.posted_at else None,
        "source_created_at": job.created_at.isoformat() if job.created_at else None,
        "source_updated_at": job.updated_at.isoformat() if job.updated_at else None,
        "closed_at": job.closed_at.isoformat() if job.closed_at else None,
        "raw_payload": json.dumps(raw, sort_keys=True, ensure_ascii=False),
    }
    material = {k: v for k, v in row.items() if k not in {"raw_payload", "source_updated_at"}}
    row["content_hash"] = hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()
    return row
