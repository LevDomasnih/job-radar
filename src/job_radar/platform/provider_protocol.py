"""Bounded provider responses and content-free, account-owned diagnostics."""
import json
import math
import re
import zlib
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_RESPONSE_BYTES = 2 * 1024 * 1024
CODES = {
    'requested': 'Request started', 'received': 'Response received',
    'timeout': 'Provider timed out', 'network': 'Connection failed',
    'http_error': 'Provider rejected the request', 'provider_error': 'Provider reported an error',
    'too_large': 'Provider response exceeded the size limit', 'response_json': 'Response was not valid JSON',
    'response_encoding': 'Provider content encoding was unsupported or invalid',
    'envelope': 'Response envelope was invalid', 'usage': 'Provider accounting was invalid',
    'finish': 'Model did not finish a final answer', 'refusal': 'Model refused the request',
    'empty_content': 'Model returned no answer text', 'answer_json': 'Answer was not a JSON object',
    'schema': 'Answer did not match the requested schema', 'citations': 'Source citations were missing or invalid',
    'identity': 'Employer identity could not be validated', 'evidence': 'Source quotation or metric could not be validated',
    'source_blocks': 'Requested source results were missing or duplicated',
    'not_searched': 'No completed search was confirmed',
    'no_data': 'No usable source data', 'accepted': 'Validated result', 'partial': 'Some source results were rejected',
}
SCOPES = {'company': 'Company research', 'official': 'Official website', 'ratings': 'Review and pay sources',
          'jev': 'Preliminary screening', 'text': 'Job evaluation', 'search': 'Search suggestions'}
SCHEMA_FIELDS = set(('identity website observations products name description labels source_url source_context field text value '
    'scale unit review_count scope as_of source_kind sources source status profile_url findings criterion_id confidence evidence '
    'reason summary concerns questions provider model stage').split())


class Diagnostic(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scope: Literal['company', 'official', 'ratings', 'jev', 'text', 'search']
    code: str
    http_status: int | None = Field(default=None, ge=100, le=999)
    finish: Literal['stop', 'length', 'tool_calls', 'content_filter', 'error', 'unknown'] | None = None
    response_bytes: int | None = Field(default=None, ge=0, le=MAX_RESPONSE_BYTES + 1)
    content_chars: int | None = Field(default=None, ge=0, le=MAX_RESPONSE_BYTES)
    citation_count: int | None = Field(default=None, ge=0, le=100000)
    citation_content_count: int | None = Field(default=None, ge=0, le=100000)
    search_count: int | None = Field(default=None, ge=0, le=1000)
    schema_fields: list[str] = Field(default_factory=list, max_length=12)
    schema_errors: list[dict[str, str]] = Field(default_factory=list, max_length=12)
    schema_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    step: Literal['discovery', 'extraction'] | None = None
    cached_excerpts: bool = False
    response_id: str | None = Field(default=None, pattern=r'^gen-[0-9]{1,20}-[A-Za-z0-9]{1,100}$')
    retry_after_seconds: int | None = Field(default=None, ge=0, le=86400)
    # Only fixed adapter codes and source names; never exception messages,
    # unknown JSON keys, headers, prompts, source bodies or generated prose.
    issues: list[dict[str, str]] = Field(default_factory=list, max_length=12)

    @field_validator('code')
    @classmethod
    def known_code(cls, value):
        if value not in CODES:
            raise ValueError('Unknown diagnostic code')
        return value

    @field_validator('schema_fields')
    @classmethod
    def known_fields(cls, fields):
        if any(name not in SCHEMA_FIELDS for name in fields):
            raise ValueError('Unknown schema field')
        return fields

    @field_validator('schema_errors')
    @classmethod
    def fixed_schema_errors(cls, errors):
        for item in errors:
            if set(item) != {'path', 'type'} or item['type'] not in SCHEMA_ERROR_TYPES:
                raise ValueError('Invalid schema diagnostic')
            parts = item['path'].split('.')
            if not 1 <= len(parts) <= 8 or any(p not in SCHEMA_FIELDS | {'unknown'} and not re.fullmatch(r'[0-9]{1,3}', p) for p in parts):
                raise ValueError('Invalid schema path')
        return errors

    @field_validator('issues')
    @classmethod
    def fixed_issues(cls, issues):
        for item in issues:
            if set(item) != {'source', 'code'} or item['source'] not in {'official', 'indeed', 'comparably', 'levels'} or item['code'] not in CODES:
                raise ValueError('Invalid source diagnostic')
        return issues


def metadata(data):
    """Project an untrusted response into bounded counts and fixed enums."""
    if not isinstance(data, dict):
        return {}
    result = {}
    usage = data.get('usage')
    tool_use = usage.get('server_tool_use_details') if isinstance(usage, dict) else None
    searches = tool_use.get('web_search_requests') if isinstance(tool_use, dict) else None
    if type(searches) is int and 0 <= searches <= 1000:
        result['search_count'] = searches
    response_id = data.get('id')
    if isinstance(response_id, str) and re.fullmatch(r'gen-[0-9]{1,20}-[A-Za-z0-9]{1,100}', response_id):
        result['response_id'] = response_id
    choices = data.get('choices')
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        choice = choices[0]
        finish = choice.get('finish_reason')
        result['finish'] = finish if isinstance(finish, str) and finish in {'stop', 'length', 'tool_calls', 'content_filter', 'error'} else 'unknown'
        message = choice.get('message')
        if isinstance(message, dict):
            content, annotations = message.get('content'), message.get('annotations')
            if isinstance(content, str):
                result['content_chars'] = min(len(content), MAX_RESPONSE_BYTES)
            if isinstance(annotations, list):
                result['citation_count'] = min(sum(isinstance(x, dict) and x.get('type') == 'url_citation' for x in annotations), 100000)
                citations = [x.get('url_citation') for x in annotations if isinstance(x, dict) and x.get('type') == 'url_citation']
                result['citation_content_count'] = min(sum(isinstance(x, dict) and isinstance(x.get('content'), str)
                    and bool(x['content'].strip()) for x in citations), 100000)
    return result


SCHEMA_ERROR_TYPES = {'missing', 'extra_forbidden', 'literal_error', 'string_type', 'string_too_short', 'string_too_long',
    'list_type', 'dict_type', 'model_type', 'float_type', 'float_parsing', 'int_type', 'int_parsing', 'int_from_float',
    'greater_than', 'greater_than_equal', 'less_than_equal', 'finite_number', 'too_long', 'too_short', 'value_error',
    'date_from_datetime_parsing', 'date_type', 'other'}


def schema_metadata(exc):
    """Keep schema-owned names, never arbitrary extra keys or input values."""
    errors = exc.errors(include_input=False, include_url=False, include_context=False)
    return {'schema_fields': sorted({part for item in errors for part in item['loc']
                                    if isinstance(part, str) and part in SCHEMA_FIELDS})[:12],
            'schema_errors': [{'path': '.'.join(str(p) if type(p) is int and 0 <= p <= 999 else
                p if isinstance(p, str) and p in SCHEMA_FIELDS else 'unknown' for p in item['loc'][:8]) or 'unknown',
                'type': item['type'] if item['type'] in SCHEMA_ERROR_TYPES else 'other'} for item in errors[:12]]}


def object_json(content):
    """Parse a complete object, including a harmless standalone JSON fence.

    Never salvage a fragment, repair claims, ignore trailing prose, allow
    duplicate keys or accept JavaScript NaN/Infinity as JSON numbers.
    """
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON key')
            result[key] = value
        return result
    def constant(_):
        raise ValueError('Non-finite JSON number')
    def number(value):
        result = float(value)
        if not math.isfinite(result):
            raise ValueError('Non-finite JSON number')
        return result
    if not isinstance(content, str) or len(content.encode()) > MAX_RESPONSE_BYTES:
        raise ValueError('Invalid answer text')
    content = content.lstrip('\ufeff').strip()
    fenced = re.fullmatch(r'```(?:json)?\s*\n(.*)\n```', content, re.S | re.I)
    if fenced:
        content = fenced[1].strip()
    depth, quoted, escaped = 0, False, False
    for char in content:
        if quoted:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == '"':
                quoted = False
        elif char == '"':
            quoted = True
        elif char in '{[':
            depth += 1
            if depth > 64:
                raise ValueError('JSON nesting exceeds the parser limit')
        elif char in '}]':
            depth -= 1
    try:
        result = json.loads(content, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    except RecursionError:
        raise ValueError('JSON nesting exceeds the parser limit') from None
    if not isinstance(result, dict):
        raise ValueError('Expected a JSON object')
    return result


class ResponseTooLarge(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__('Provider response exceeded the size limit')


class ResponseEncodingError(ValueError):
    def __init__(self, status):
        self.status = status
        super().__init__('Provider content encoding was unsupported or invalid')


def retry_delay(value):
    """Optional metadata must never prevent settlement of a valid bill."""
    if not isinstance(value, str) or len(value) > 128:
        return None
    value = value.strip()
    if re.fullmatch(r'[0-9]{1,10}', value):
        return min(int(value), 86400)
    try:
        date = parsedate_to_datetime(value)
        if date.tzinfo is None:
            return None
        return min(max(math.ceil((date - datetime.now(UTC)).total_seconds()), 0), 86400)
    except (ValueError, TypeError, OverflowError):
        return None


def bounded_response(client, url, secret, payload, *, seconds=90):
    from job_radar.platform.deadlines import http_deadline
    with http_deadline(seconds):
        return _bounded_response(client, url, secret, payload)


def _bounded_response(client, url, secret, payload):
    # Force redirect refusal even when an injected client enables redirects.
    with client.stream('POST', url, headers={'Authorization': f'Bearer {secret}', 'Accept-Encoding': 'identity'},
                       json=payload, follow_redirects=False) as response:
        body = bytearray()

        def append(chunk):
            if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                raise ResponseTooLarge(response.status_code)
            body.extend(chunk)

        if response.is_stream_consumed:
            # Prebuffered test/custom transports have already decoded content.
            for chunk in response.iter_bytes(chunk_size=65536):
                append(chunk)
        else:
            encoding = response.headers.get('Content-Encoding', 'identity').strip().lower()
            if encoding not in {'identity', 'gzip', 'deflate'}:
                raise ResponseEncodingError(response.status_code)
            decoder = zlib.decompressobj(16 + zlib.MAX_WBITS if encoding == 'gzip' else zlib.MAX_WBITS) if encoding != 'identity' else None
            wire_bytes = 0
            try:
                for chunk in response.iter_raw():
                    wire_bytes += len(chunk)
                    if wire_bytes > MAX_RESPONSE_BYTES:
                        raise ResponseTooLarge(response.status_code)
                    # HTTPX iter_bytes expands gzip before yielding a chunk.
                    # Bound decoder output itself, before any expanded copy.
                    append(decoder.decompress(chunk, MAX_RESPONSE_BYTES - len(body) + 1) if decoder else chunk)
                    if decoder and decoder.unused_data:
                        raise ResponseEncodingError(response.status_code)
                if decoder and not decoder.eof:
                    raise ResponseEncodingError(response.status_code)
            except zlib.error:
                raise ResponseEncodingError(response.status_code) from None
        delay = retry_delay(response.headers.get('Retry-After', ''))
        # Copy only a normalized ASCII delay. No original header can interfere
        # with reconstruction or accounting, and decoded bytes stay decoded.
        headers = {'Retry-After': str(delay)} if delay is not None else {}
        return httpx.Response(response.status_code, headers=headers,
                              content=bytes(body), request=response.request)


def report(evaluator, code, source=None):
    """Pure adapter test doubles need not implement persistence."""
    callback = getattr(evaluator, 'diagnostic', None)
    if callback:
        callback(code, source=source)
