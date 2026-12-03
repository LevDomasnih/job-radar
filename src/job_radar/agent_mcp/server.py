"""Minimal MCP stdio server: newline-delimited JSON-RPC 2.0 on stdin/stdout.

Implements only lifecycle (`initialize`, `ping`) and tools (`tools/list`,
`tools/call`). stdout carries protocol messages only; diagnostics go to the
standard logger (stderr) without arguments, results or exception text.
"""
import json
import logging
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from job_radar.agent_mcp import tools

PROTOCOL_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26', '2024-11-05')
MAX_MESSAGE_BYTES = 1024 * 1024
INSTRUCTIONS = ('Access to one Job Radar account: AI-triaged Inbox positions, briefs with cited evidence, Tracking, '
                'notes and AI budget usage. Read tools never change anything. Write tools use the dashboard\'s guards: '
                'pass the decision, revision or note hash you last read, and on a conflict read again instead of '
                'retrying blindly. start_run spends AI credit within the user\'s budgets; ask before calling it. '
                'Nothing here applies to jobs or contacts employers. ' + tools.UNTRUSTED)
PARSE_ERROR, INVALID_REQUEST, METHOD_NOT_FOUND, INVALID_PARAMS, INTERNAL_ERROR = -32700, -32600, -32601, -32602, -32603
log = logging.getLogger(__name__)


def _server_version():
    try:
        return version('job-radar')
    except PackageNotFoundError:
        return '0'


class Server:
    def __init__(self, db_path, email):
        self.db_path, self.email = db_path, email

    def handle(self, message):
        """Return a response object for a request, or None for a notification."""
        if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
            return _error(None, INVALID_REQUEST, 'Invalid request')
        if 'id' not in message:
            return None  # Notifications (initialized, cancelled) need no reply.
        ident = message['id']
        if type(ident) not in {str, int}:
            return _error(None, INVALID_REQUEST, 'Invalid request id')
        params = message.get('params', {})
        if not isinstance(params, dict):
            return _error(ident, INVALID_PARAMS, 'Params must be an object')
        method = message['method']
        if method == 'initialize':
            requested = params.get('protocolVersion')
            return _result(ident, {
                'protocolVersion': requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
                'capabilities': {'tools': {'listChanged': False}},
                'serverInfo': {'name': 'job-radar', 'version': _server_version()},
                'instructions': INSTRUCTIONS,
            })
        if method == 'ping':
            return _result(ident, {})
        if method == 'tools/list':
            return _result(ident, {'tools': tools.definitions()})
        if method == 'tools/call':
            name = params.get('name')
            if not isinstance(name, str) or name not in tools.TOOLS:
                return _error(ident, INVALID_PARAMS, 'Unknown tool')
            try:
                data = tools.call(self.db_path, self.email, name, params.get('arguments'))
            except tools.ToolError as exc:
                return _result(ident, {'content': [{'type': 'text', 'text': str(exc)}], 'isError': True})
            except Exception as exc:  # Never leak database paths, SQL or private values to the client.
                log.warning('mcp tool %s failed: %s', name, type(exc).__name__)
                return _result(ident, {'content': [{'type': 'text', 'text': 'Tool failed; see server logs.'}], 'isError': True})
            return _result(ident, {'content': [{'type': 'text', 'text': json.dumps(data, ensure_ascii=False)}],
                                   'structuredContent': data})
        return _error(ident, METHOD_NOT_FOUND, 'Method not found')

    def serve(self, reader, writer):
        """Process messages until EOF. `reader`/`writer` are binary streams."""
        while True:
            line = reader.readline(MAX_MESSAGE_BYTES + 1)
            if not line:
                return
            if len(line) > MAX_MESSAGE_BYTES and not line.endswith(b'\n'):
                while line and not line.endswith(b'\n'):
                    line = reader.readline(MAX_MESSAGE_BYTES)
                _write(writer, _error(None, INVALID_REQUEST, 'Message too large'))
                continue
            if not line.strip():
                continue
            try:
                message = json.loads(line)
            except (UnicodeDecodeError, ValueError):
                _write(writer, _error(None, PARSE_ERROR, 'Parse error'))
                continue
            response = self.handle(message)
            if response is not None:
                _write(writer, response)


def _result(ident, result):
    return {'jsonrpc': '2.0', 'id': ident, 'result': result}


def _error(ident, code, message):
    return {'jsonrpc': '2.0', 'id': ident, 'error': {'code': code, 'message': message}}


def _write(writer, message):
    writer.write(json.dumps(message, ensure_ascii=False, separators=(',', ':')).encode() + b'\n')
    writer.flush()


def run(db_path, email, reader, writer):
    if str(db_path) != ':memory:' and not Path(db_path).is_file():
        raise FileNotFoundError('Database not found; pass --db or set JOB_RADAR_DB.')  # Never create a new database.
    # Fail fast on a wrong or inactive account before the client starts calling tools.
    with tools.read_snapshot(db_path, email):
        pass
    Server(db_path, email).serve(reader, writer)
