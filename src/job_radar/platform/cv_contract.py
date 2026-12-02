"""Small shared CV contract; no document parser or account access on import."""
from pydantic import BaseModel, ConfigDict, Field

MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 30000
MAX_RESPONSE = MAX_TEXT * 6 + 2048
SOCKET = '/run/job-radar-cv/parser.sock'


class CVSnapshot(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    text_ciphertext: str = Field(min_length=100, max_length=200000)
    text_bytes: int = Field(ge=10, le=MAX_TEXT * 4)


class CVError(ValueError):
    """Only fixed, public messages may cross the parser boundary."""


ERRORS = {
    'format': 'Choose a valid PDF, DOCX, ODT, TXT, or MD file.',
    'size': 'Keep your CV below 5 MiB.',
    'unsafe': 'This document contains unsupported active or embedded content. Export a plain PDF, DOCX, ODT, TXT, or MD file.',
    'limits': 'This document is too complex. Use a simpler CV with at most 20 PDF pages and 30,000 text characters.',
    'encrypted': 'Password-protected documents are not supported. Upload an unlocked copy.',
    'empty': 'No readable text found. Export a text-based PDF, DOCX, ODT, TXT, or MD file; scanned images are not supported.',
    'unavailable': 'CV processing is unavailable or timed out. Your previous CV is unchanged. Try again later.',
}
