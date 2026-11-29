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
PROVIDER_NAMES = {'OpenAI', 'DeepInfra', 'Together', 'Fireworks', 'DeepSeek', 'Z.AI', 'Alibaba'}
CODES = {
    'requested': 'Request started', 'received': 'Response received',
    'timeout': 'Provider timed out', 'network': 'Connection failed',
    'http_error': 'Provider rejected the request', 'provider_error': 'Provider reported an error',
    'too_large': 'Provider response exceeded the size limit', 'response_json': 'Response was not valid JSON',
    'response_encoding': 'Provider content encoding was unsupported or invalid',
    'envelope': 'Response envelope was invalid', 'usage': 'Provider accounting was invalid',
    'finish': 'Model did not finish a final answer', 'refusal': 'Model refused the request',
    'empty_content': 'Model returned no answer text', 'answer_json': 'Answer was not a JSON object',
    'schema': 'Answer did not match the requested schema',
    'accepted': 'Validated result',
}
SCOPES = {'jev': 'Preliminary screening', 'text': 'Job evaluation', 'search': 'Search suggestions'}
LIMIT_SOURCES = {
    'openrouter_credits': 'Account credits',
    'openrouter_key_limit': 'Key spending limit',
    'openrouter_in_flight_budget': 'In-flight budget',
    'openrouter_guardrail_budget': 'Guardrail budget',
    'openrouter_workspace_budget': 'Workspace budget',
    'byok': 'BYOK provider',
    'other': 'Other limit',
}
ERROR_REASONS = {
    'in_flight_budget_exhausted': 'In-flight budget exhausted',
    'insufficient_credits': 'Insufficient credits',
    'weight_exceeds_budget': 'Request exceeds available credits',
    'key_limit_exceeded': 'Key limit exceeded',
    'other': 'Other reason',
}
PARSE_ERRORS = {
    'invalid_text': 'Answer text was missing or exceeded the size limit',
    'duplicate_key': 'Answer contained duplicate JSON keys',
    'non_finite': 'Answer contained a non-finite JSON number',
    'nesting': 'Answer exceeded the JSON nesting limit',
    'trailing_data': 'Answer contained extra data outside the JSON object',
    'json_syntax': 'Answer was not valid JSON',
    'non_object': 'Answer JSON was not an object',
}
SCHEMA_FIELDS = set(('value scope status findings criterion_id confidence evidence '
    'reason summary position_summary fit_summary concerns questions provider model stage bonus equity product_caution '
    'roles name query terms purpose categories fields seniority employment_types').split())


class Diagnostic(BaseModel):
    model_config = ConfigDict(extra='forbid')
    scope: Literal['jev', 'text', 'search']
    code: str
    http_status: int | None = Field(default=None, ge=100, le=999)
    finish: Literal['stop', 'length', 'tool_calls', 'content_filter', 'error', 'unknown'] | None = None
    response_bytes: int | None = Field(default=None, ge=0, le=MAX_RESPONSE_BYTES + 1)
    content_chars: int | None = Field(default=None, ge=0, le=MAX_RESPONSE_BYTES)
    schema_fields: list[str] = Field(default_factory=list, max_length=12)
    schema_errors: list[dict[str, str]] = Field(default_factory=list, max_length=12)
    schema_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    response_id: str | None = Field(default=None, pattern=r'^gen-[0-9]{1,20}-[A-Za-z0-9]{1,100}$')
    retry_after_seconds: int | None = Field(default=None, ge=0, le=86400)
    limit_source: Literal['openrouter_credits', 'openrouter_key_limit', 'openrouter_in_flight_budget', 'openrouter_guardrail_budget', 'openrouter_workspace_budget', 'byok', 'other'] | None = None
    error_reason: Literal['in_flight_budget_exhausted', 'insufficient_credits', 'weight_exceeds_budget', 'key_limit_exceeded', 'other'] | None = None
    parse_error: Literal['invalid_text', 'duplicate_key', 'non_finite', 'nesting', 'trailing_data', 'json_syntax', 'non_object'] | None = None
    job_id: int | None = Field(default=None, gt=0)
    recovery_of: int | None = Field(default=None, gt=0)
    evaluator_version: str | None = Field(default=None, pattern=r'^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$')
    application_version: str | None = Field(default=None, pattern=r'^[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$')
    prompt_hash: str | None = Field(default=None, pattern=r'^[a-f0-9]{64}$')
    response_format: Literal['json_schema'] | None = None
    max_output_tokens: int | None = Field(default=None, ge=1, le=32000)
    actual_model: str | None = None
    actual_provider: str | None = None
    native_finish: Literal['stop', 'length', 'tool_calls', 'content_filter', 'error', 'unknown'] | None = None
    parse_offset: int | None = Field(default=None, ge=0, le=MAX_RESPONSE_BYTES)
    trailing_chars: int | None = Field(default=None, ge=0, le=MAX_RESPONSE_BYTES)
    trailing_kind: Literal['json_value', 'text', 'unknown'] | None = None
    # Only fixed adapter codes and source names; never exception messages,
    # unknown JSON keys, headers, prompts, source bodies or generated prose.

    @field_validator('actual_model')
    @classmethod
    def known_model(cls, value):
        from .providers import OPENROUTER_MODELS, OPENROUTER_SEARCH_MODELS, OPENROUTER_JEV_MODELS
        if value is not None and value not in {*OPENROUTER_MODELS, *OPENROUTER_SEARCH_MODELS, *OPENROUTER_JEV_MODELS, 'other'}:
            raise ValueError('Unknown model reference')
        return value

    @field_validator('actual_provider')
    @classmethod
    def known_provider(cls, value):
        if value is not None and value not in PROVIDER_NAMES | {'other'}:
            raise ValueError('Unknown provider reference')
        return value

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


def metadata(data):
    """Project an untrusted response into bounded counts and fixed enums."""
    if not isinstance(data, dict):
        return {}
    result = {}
    from .providers import OPENROUTER_MODELS, OPENROUTER_SEARCH_MODELS, OPENROUTER_JEV_MODELS
    for key, allowed in (('model', {*OPENROUTER_MODELS, *OPENROUTER_SEARCH_MODELS, *OPENROUTER_JEV_MODELS}), ('provider', PROVIDER_NAMES)):
        value = data.get(key)
        if isinstance(value, str):
            result['actual_' + key] = value if value in allowed else 'other'
    response_id = data.get('id')
    if isinstance(response_id, str) and re.fullmatch(r'gen-[0-9]{1,20}-[A-Za-z0-9]{1,100}', response_id):
        result['response_id'] = response_id
    choices = data.get('choices')
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        choice = choices[0]
        finish = choice.get('finish_reason')
        result['finish'] = finish if isinstance(finish, str) and finish in {'stop', 'length', 'tool_calls', 'content_filter', 'error'} else 'unknown'
        native = choice.get('native_finish_reason')
        if isinstance(native, str):
            result['native_finish'] = native if native in {'stop', 'length', 'tool_calls', 'content_filter', 'error'} else 'unknown'
        message = choice.get('message')
        if isinstance(message, dict):
            content = message.get('content')
            if isinstance(content, str):
                result['content_chars'] = min(len(content), MAX_RESPONSE_BYTES)
    error = data.get('error')
    if isinstance(error, dict):
        err_meta = error.get('metadata')
        if isinstance(err_meta, dict):
            source = err_meta.get('limit_source')
            if isinstance(source, str) and source.strip():
                result['limit_source'] = source if source in LIMIT_SOURCES else 'other'
            reason = err_meta.get('reason')
            if isinstance(reason, str) and reason.strip():
                result['error_reason'] = reason if reason in ERROR_REASONS else 'other'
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


class ObjectJSONError(ValueError):
    def __init__(self, message, *, reason='json_syntax', counts=None):
        super().__init__(message)
        self.reason = reason if reason in PARSE_ERRORS else 'json_syntax'
        self.counts = counts or {}


def object_json(content):
    """Parse a complete object, including a harmless standalone JSON fence.

    Never salvage a fragment, repair claims, ignore trailing prose, allow
    duplicate keys or accept JavaScript NaN/Infinity as JSON numbers.
    """
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ObjectJSONError('Duplicate JSON key', reason='duplicate_key')
            result[key] = value
        return result
    def constant(_):
        raise ObjectJSONError('Non-finite JSON number', reason='non_finite')
    def number(value):
        result = float(value)
        if not math.isfinite(result):
            raise ObjectJSONError('Non-finite JSON number', reason='non_finite')
        return result
    if not isinstance(content, str) or len(content.encode()) > MAX_RESPONSE_BYTES:
        raise ObjectJSONError('Invalid answer text', reason='invalid_text')
    content = content.lstrip('\ufeff').strip()
    fenced = re.fullmatch(r'```(?:json)?[ \t]*\r?\n(.*?)\r?\n?[ \t]*```', content, re.S | re.I)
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
                raise ObjectJSONError('JSON nesting exceeds the parser limit', reason='nesting')
        elif char in '}]':
            depth -= 1
    try:
        result = json.loads(content, strict=False, object_pairs_hook=pairs, parse_constant=constant, parse_float=number)
    except ObjectJSONError:
        raise
    except json.JSONDecodeError as exc:
        reason = 'trailing_data' if exc.msg == 'Extra data' else 'json_syntax'
        counts = {'parse_offset': exc.pos}
        if reason == 'trailing_data':
            suffix = content[exc.pos:]
            kind = 'text'
            # Diagnostic only: never accept the first object or repair a suffix.
            try:
                json.JSONDecoder().raw_decode(suffix)
                kind = 'json_value'
            except (ValueError, RecursionError):
                pass
            counts.update(trailing_chars=len(suffix), trailing_kind=kind)
        raise ObjectJSONError('Invalid JSON answer', reason=reason, counts=counts) from None
    except RecursionError:
        raise ObjectJSONError('JSON nesting exceeds the parser limit', reason='nesting') from None
    if not isinstance(result, dict):
        raise ObjectJSONError('Expected a JSON object', reason='non_object')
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
                from job_radar.platform.deadlines import check_http_deadline
                for chunk in response.iter_raw():
                    check_http_deadline()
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
