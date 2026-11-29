"""Untrusted document parsing. Called only inside the isolated parser child."""
import io
import re
import unicodedata
import zipfile
from pathlib import PurePosixPath

from .cv_contract import CVError, MAX_TEXT, MAX_UPLOAD


def clean_text(text):
    text = unicodedata.normalize('NFKC', text).replace('\r\n', '\n').replace('\r', '\n')
    text = ''.join(c for c in text if c in '\n\t' or unicodedata.category(c) not in {'Cc', 'Cf', 'Cs'})
    text = re.sub(r'[ \t]+', ' ', text)
    text = re.sub(r'\n{3,}', '\n\n', text).strip()
    if len(text) > MAX_TEXT: raise CVError('limits')
    if len(text) < 10 or sum(c.isalnum() for c in text) < 10: raise CVError('empty')
    return text


def docx(data):
    from defusedxml.ElementTree import fromstring
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 500 or sum(e.file_size for e in entries) > 20 * 1024 * 1024: raise CVError('limits')
            names = set()
            documents = {}
            for entry in entries:
                name = entry.filename
                path = PurePosixPath(name)
                if name in names or name.startswith('/') or '\\' in name or ':' in name or '..' in path.parts or '\x00' in name: raise CVError('unsafe')
                names.add(name)
                if entry.flag_bits & 1: raise CVError('encrypted')
                if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}: raise CVError('format')
                if entry.file_size > 4 * 1024 * 1024 or entry.file_size > max(1024, entry.compress_size * 100): raise CVError('limits')
                lower = name.lower()
                if any(v in lower for v in ('vbaproject', 'activex', 'embeddings/', 'altchunk')): raise CVError('unsafe')
                if lower.endswith(('.xml', '.rels')):
                    if entry.file_size > 2 * 1024 * 1024: raise CVError('limits')
                    with archive.open(entry) as stream:
                        xml_bytes = stream.read(2 * 1024 * 1024 + 1)
                    if len(xml_bytes) > 2 * 1024 * 1024: raise CVError('limits')
                    root = fromstring(xml_bytes)
                    if any(node.tag.rsplit('}', 1)[-1] in {'altChunk','OLEObject','object'} for node in root.iter()): raise CVError('unsafe')
                    if name == '[Content_Types].xml':
                        types = [v.attrib.get('ContentType', '').lower() for v in root]
                        if any(any(t in v for t in ('macroenabled', 'vba', 'activex', 'oleobject')) for v in types): raise CVError('unsafe')
                        if 'application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml' not in types: raise CVError('format')
                    if lower.endswith('.rels'):
                        for relationship in root:
                            if relationship.attrib.get('Type', '').rsplit('/', 1)[-1].lower() in {'afchunk','oleobject','package','attachedtemplate','control'}: raise CVError('unsafe')
                            if relationship.attrib.get('TargetMode', '').lower() == 'external':
                                target = relationship.attrib.get('Target', '').lower()
                                if not relationship.attrib.get('Type', '').endswith('/hyperlink') or not target.startswith(('https://', 'http://', 'mailto:', 'tel:')): raise CVError('unsafe')
                    if re.fullmatch(r'word/(?:document|header[0-9]*|footer[0-9]*)\.xml', name):
                        paragraphs = []
                        for para in root.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}p'):
                            paragraphs.append(''.join(n.text or '' for n in para.iter('{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t')))
                        documents[name] = '\n'.join(paragraphs)
            if not {'[Content_Types].xml', '_rels/.rels', 'word/document.xml'} <= names: raise CVError('format')
            text = documents.pop('word/document.xml', '')
            return clean_text('\n'.join([text, *documents.values()]))
    except CVError: raise
    except Exception: raise CVError('format') from None


def pdf(data):
    from pypdf import PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject
    if not re.match(rb'%PDF-(?:1\.[0-9]|2\.0)[\r\n]', data) or not data.rstrip().endswith(b'%%EOF'): raise CVError('format')
    try:
        reader = PdfReader(io.BytesIO(data), strict=True)
        if reader.is_encrypted: raise CVError('encrypted')
        if not 1 <= len(reader.pages) <= 20: raise CVError('limits')
        # Inspect resolved object names, including encoded PDF names; never
        # execute actions, follow links, render fonts or open embedded files.
        forbidden = {'/AA', '/JavaScript', '/JS', '/Launch', '/EmbeddedFiles', '/EmbeddedFile', '/RichMedia', '/XFA'}
        seen, count = set(), 0
        def resolve(obj):
            return obj.get_object() if isinstance(obj, IndirectObject) else obj
        def walk(value, depth=0, action=False):
            nonlocal count
            count += 1
            if count > 20000 or depth > 40: raise CVError('limits')
            if isinstance(value, IndirectObject):
                key = value.idnum, value.generation, action
                if key in seen: return
                seen.add(key); walk(value.get_object(), depth+1, action)
            elif isinstance(value, DictionaryObject):
                if forbidden.intersection(value.keys()) or str(value.get('/Type', '')) == '/EmbeddedFile': raise CVError('unsafe')
                if str(value.get('/Subtype', '')) in {'/RichMedia','/Screen','/Movie','/Sound','/FileAttachment','/Widget'}: raise CVError('unsafe')
                if '/OpenAction' in value:
                    oa = resolve(value['/OpenAction'])
                    if isinstance(oa, DictionaryObject):
                        if str(oa.get('/S', '')) != '/GoTo': raise CVError('unsafe')
                    elif not isinstance(oa, ArrayObject):
                        raise CVError('unsafe')
                if '/AcroForm' in value:
                    af = resolve(value['/AcroForm'])
                    if not isinstance(af, DictionaryObject) or '/CO' in af: raise CVError('unsafe')
                    fields = resolve(af.get('/Fields')) if '/Fields' in af else None
                    if fields is not None and (not isinstance(fields, ArrayObject) or len(fields) > 0): raise CVError('unsafe')
                if (action or str(value.get('/Type', '')) == '/Action') and str(value.get('/S', '')) not in {'/URI', '/GoTo'}: raise CVError('unsafe')
                if '/URI' in value:
                    uri = str(value['/URI']).strip().lower()
                    if ':' in uri and not uri.startswith(('https://', 'http://', 'mailto:', 'tel:')):
                        if re.fullmatch(r'[a-z][a-z0-9+.-]*', uri.split(':', 1)[0]):
                            raise CVError('unsafe')
                for key, child in value.items(): walk(child, depth+1, key in {'/A','/Next','/OpenAction'} and isinstance(resolve(child), DictionaryObject))
            elif isinstance(value, ArrayObject):
                for child in value: walk(child, depth+1, action)
        walk(reader.trailer)
        text = []
        for page in reader.pages:
            content = page.get_contents()
            if content is not None and len(content.get_data()) > 4 * 1024 * 1024: raise CVError('limits')
            text.append(page.extract_text() or '')
            if sum(map(len, text)) > MAX_TEXT: raise CVError('limits')
        return clean_text('\n'.join(text))
    except CVError: raise
    except Exception: raise CVError('format') from None


def extract(kind, data):
    if not 0 < len(data) <= MAX_UPLOAD: raise CVError('size')
    if kind == 'pdf': return pdf(data)
    if kind == 'docx' and data.startswith(b'PK\x03\x04'): return docx(data)
    raise CVError('format')
