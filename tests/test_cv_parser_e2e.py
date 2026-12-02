"""End-to-end CV parser socket/fork/seccomp/rlimit tests with real PDF & DOCX bytes."""
import subprocess
import sys
import time

import pytest

from job_radar.platform import cv, cv_parser
from job_radar.platform.cv_contract import CVError
from test_cv_profiles import CV_TEXT, docx_bytes, odt_bytes, pdf_bytes


def test_cv_parser_service_handles_health_pdf_docx_and_malformed_input(tmp_path, monkeypatch):
    sock = tmp_path / "cv-parser.sock"
    proc = subprocess.Popen(
        [sys.executable, "-c", f"from job_radar.platform.cv_parser import serve; serve({str(sock)!r})"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    try:
        deadline = time.monotonic() + 5
        while not sock.exists():
            assert proc.poll() is None, proc.stderr.read().decode(errors="replace")
            if time.monotonic() >= deadline:
                pytest.fail("cv_parser socket did not bind in time")
            time.sleep(0.02)
        monkeypatch.setattr(cv_parser, "SOCKET", str(sock))
        monkeypatch.setattr(cv, "SOCKET", str(sock))

        cv_parser.check()
        assert "Built distributed Python services" in cv.parse("docx", docx_bytes(CV_TEXT))
        assert "Built Python services and PostgreSQL platforms." in cv.parse("pdf", pdf_bytes())
        assert "Built distributed Python services" in cv.parse("odt", odt_bytes(CV_TEXT))
        assert "Built distributed Python services" in cv.parse("txt", CV_TEXT.encode("utf-8"))
        assert "Built distributed Python services" in cv.parse("txt", b"\xff\xfe" + CV_TEXT.encode("utf-16-le"))
        assert "# Resume" in cv.parse("md", f"# Resume\n\n{CV_TEXT}".encode("utf-8"))

        # Permissions-only (empty user password) PDF decrypts cleanly inside the seccomp sandbox.
        import io as _io
        from pypdf import PdfReader, PdfWriter
        writer = PdfWriter()
        writer.append(PdfReader(_io.BytesIO(pdf_bytes())))
        writer.encrypt(user_password="", owner_password="owner-only")
        owner_locked = _io.BytesIO()
        writer.write(owner_locked)
        assert "Built Python services and PostgreSQL platforms." in cv.parse("pdf", owner_locked.getvalue())

        with pytest.raises(CVError):
            cv.parse("pdf", b"not-a-valid-pdf")
        with pytest.raises(CVError):
            cv.parse("pdf", pdf_bytes(active=True))
        with pytest.raises(CVError):
            cv.parse("pdf", pdf_bytes(encrypted=True))
        with pytest.raises(CVError):
            cv.parse("odt", odt_bytes(extra={"Basic/Standard/Module1.xml": "<x/>"}))
        with pytest.raises(CVError):
            cv.parse("txt", b"binary\x00file")

        # Service remains healthy after rejecting hostile documents.
        cv_parser.check()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
