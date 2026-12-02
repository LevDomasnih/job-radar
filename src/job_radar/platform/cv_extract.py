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
                if entry.file_size > 4 * 1024 * 1024 or entry.file_size > max(1024, entry.compress_size * 200): raise CVError('limits')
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
                                target = relationship.attrib.get('Target', '').strip().lower()
                                if not relationship.attrib.get('Type', '').endswith('/hyperlink'): raise CVError('unsafe')
                                first_sep = min((idx for idx in (target.find('/'), target.find('?'), target.find('#')) if idx != -1), default=len(target))
                                colon = target.find(':')
                                if colon != -1 and colon < first_sep and re.fullmatch(r'[a-z][a-z0-9+.-]*', target[:colon]):
                                    if not target.startswith(('https://', 'http://', 'mailto:', 'tel:')): raise CVError('unsafe')
                    if re.fullmatch(r'word/(?:document|header[0-9]*|footer[0-9]*)\.xml', name):
                        w_namespaces = (
                            '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}',
                            '{http://purl.oclc.org/ooxml/wordprocessingml/main}',
                        )
                        p_tags = {f'{ns}p' for ns in w_namespaces}
                        t_tags = {f'{ns}t' for ns in w_namespaces}
                        tab_tags = {f'{ns}tab' for ns in w_namespaces}
                        br_tags = {f'{ns}br' for ns in w_namespaces}
                        paragraphs = []
                        for para in root.iter():
                            if para.tag in p_tags:
                                chunks = []
                                for node in para.iter():
                                    if node.tag in t_tags and node.text: chunks.append(node.text)
                                    elif node.tag in tab_tags: chunks.append('\t')
                                    elif node.tag in br_tags: chunks.append('\n')
                                paragraphs.append(''.join(chunks))
                        documents[name] = '\n'.join(paragraphs)
            if not {'[Content_Types].xml', '_rels/.rels', 'word/document.xml'} <= names: raise CVError('format')
            text = documents.pop('word/document.xml', '')
            return clean_text('\n'.join([text, *documents.values()]))
    except CVError: raise
    except Exception: raise CVError('format') from None


def pdf(data):
    from collections import deque
    from pypdf import PasswordType, PdfReader
    from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject, NumberObject
    if not re.match(rb'%PDF-(?:1\.[0-9]|2\.0)[ \t]*[\r\n]', data) or not data.rstrip().endswith(b'%%EOF'): raise CVError('format')

    def parse_pdf(*, strict):
        reader = PdfReader(io.BytesIO(data), strict=strict)
        if reader.is_encrypted:
            try:
                unlocked = reader.decrypt('') != PasswordType.NOT_DECRYPTED
            except Exception:
                unlocked = False
            if not unlocked:
                raise CVError('encrypted')
        if not 1 <= len(reader.pages) <= 20: raise CVError('limits')
        # Inspect resolved object names, including encoded PDF names; never
        # execute actions, follow links, render fonts or open embedded files.
        forbidden = {'/AA', '/JavaScript', '/JS', '/Launch', '/EmbeddedFiles', '/EmbeddedFile', '/RichMedia', '/XFA'}
        struct_keys = {'/StructTreeRoot', '/K', '/P', '/ParentTree', '/IDTree', '/Nums', '/Names', '/Kids', '/RoleMap', '/ClassMap'}
        outline_keys = {'/First', '/Last', '/Next', '/Prev'}
        def resolve(obj):
            return obj.get_object() if isinstance(obj, IndirectObject) else obj
        def check_uri(raw):
            uri = str(resolve(raw)).strip().lower()
            first_sep = min((idx for idx in (uri.find('/'), uri.find('?'), uri.find('#')) if idx != -1), default=len(uri))
            colon = uri.find(':')
            if colon != -1 and colon < first_sep and re.fullmatch(r'[a-z][a-z0-9+.-]*', uri[:colon]):
                if not uri.startswith(('https://', 'http://', 'mailto:', 'tel:')):
                    raise CVError('unsafe')
        def is_struct_attr(obj):
            val = resolve(obj)
            if isinstance(val, DictionaryObject):
                return '/O' in val and '/S' not in val and str(val.get('/Type', '')) != '/Action'
            if isinstance(val, ArrayObject):
                if len(val) > 64: return False
                for item in val:
                    resolved = resolve(item)
                    if isinstance(resolved, NumberObject): continue
                    if isinstance(resolved, DictionaryObject) and '/O' in resolved and '/S' not in resolved and str(resolved.get('/Type', '')) != '/Action': continue
                    return False
                return True
            return False

        seen, count = set(), 0
        # Iterative BFS over (value, inline_depth, action, in_annots, in_outlines, in_struct).
        # Indirect hops reset inline_depth so long /Outlines linked lists and deep
        # /StructTreeRoot trees never hit a recursion/depth cap, while total work
        # stays bounded by `count` and direct container nesting by `inline_depth`.
        queue = deque([(reader.trailer, 0, False, False, False, False)])
        while queue:
            value, depth, action, in_annots, in_outlines, in_struct = queue.popleft()
            count += 1
            if count > 50000 or depth > 40: raise CVError('limits')
            if isinstance(value, IndirectObject):
                key = value.idnum, value.generation, action, in_annots, in_outlines, in_struct
                if key in seen: continue
                seen.add(key)
                queue.append((value.get_object(), 0, action, in_annots, in_outlines, in_struct))
            elif isinstance(value, DictionaryObject):
                if forbidden.intersection(value.keys()) or str(value.get('/Type', '')) == '/EmbeddedFile': raise CVError('unsafe')
                if str(value.get('/Subtype', '')) in {'/RichMedia','/Screen','/Movie','/Sound','/FileAttachment','/Widget'}: raise CVError('unsafe')
                if '/OpenAction' in value:
                    oa = resolve(value['/OpenAction'])
                    if isinstance(oa, DictionaryObject):
                        if str(oa.get('/S', '')) != '/GoTo' or '/Next' in oa: raise CVError('unsafe')
                    elif not isinstance(oa, ArrayObject):
                        raise CVError('unsafe')
                if '/AcroForm' in value:
                    af = resolve(value['/AcroForm'])
                    if not isinstance(af, DictionaryObject) or '/CO' in af: raise CVError('unsafe')
                    fields = resolve(af.get('/Fields')) if '/Fields' in af else None
                    if fields is not None and (not isinstance(fields, ArrayObject) or len(fields) > 0): raise CVError('unsafe')
                dtype = str(value.get('/Type', ''))
                is_action = action or dtype == '/Action'
                if is_action and str(value.get('/S', '')) not in {'/URI', '/GoTo'}: raise CVError('unsafe')
                if '/URI' in value:
                    uri_val = resolve(value['/URI'])
                    if isinstance(uri_val, DictionaryObject):
                        if dtype != '/Catalog' or '/Base' not in uri_val:
                            raise CVError('unsafe')
                        check_uri(uri_val['/Base'])
                    else:
                        check_uri(uri_val)
                is_struct_elem = (
                    not in_annots and not in_outlines and dtype != '/Annot'
                    and (dtype == '/StructElem' or (in_struct and dtype == '' and '/S' in value and '/P' in value and '/Subtype' not in value and '/Rect' not in value))
                )
                for key, child in value.items():
                    resolved_child = resolve(child)
                    child_action = False
                    if key == '/OpenAction':
                        child_action = isinstance(resolved_child, DictionaryObject)
                    elif key == '/Next':
                        child_action = is_action
                    elif key == '/A':
                        if not (is_struct_elem and is_struct_attr(child)):
                            child_action = isinstance(resolved_child, (DictionaryObject, ArrayObject))
                    elif key == '/PA' and (in_annots or dtype == '/Annot'):
                        child_action = isinstance(resolved_child, (DictionaryObject, ArrayObject))
                    child_annots = key == '/Annots'
                    child_outlines = key == '/Outlines' or (in_outlines and key in outline_keys)
                    child_struct = key == '/StructTreeRoot' or (in_struct and key in struct_keys)
                    queue.append((child, depth + 1, child_action, child_annots, child_outlines, child_struct))
            elif isinstance(value, ArrayObject):
                for child in value:
                    queue.append((child, depth + 1, action, in_annots, in_outlines, in_struct))
        text = []
        for page in reader.pages:
            content = page.get_contents()
            if content is not None and len(content.get_data()) > 4 * 1024 * 1024: raise CVError('limits')
            text.append(page.extract_text() or '')
            if sum(map(len, text)) > MAX_TEXT * 4: raise CVError('limits')
        return clean_text('\n'.join(text))

    try:
        return parse_pdf(strict=True)
    except CVError:
        raise
    except Exception:
        try:
            return parse_pdf(strict=False)
        except CVError:
            raise
        except Exception:
            raise CVError('format') from None


def odt(data):
    from defusedxml.ElementTree import fromstring
    text_ns = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
    office_ns = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'
    style_ns = '{urn:oasis:names:tc:opendocument:xmlns:style:1.0}'
    xlink_href = '{http://www.w3.org/1999/xlink}href'
    forbidden_tags = {
        'script', 'event-listener', 'object', 'object-ole', 'applet', 'plugin',
        'floating-frame', 'form', 'dde-source', 'dde-connection',
        'dde-connection-decl', 'dde-link', 'section-source', 'table-source',
    }
    container_script_tags = {'scripts', 'event-listeners'}
    header_footer_tags = {
        f'{style_ns}header', f'{style_ns}header-left', f'{style_ns}header-first',
        f'{style_ns}footer', f'{style_ns}footer-left', f'{style_ns}footer-first',
    }

    def collect_blocks(node, out, depth=0):
        if depth > 128: raise CVError('limits')
        tag = node.tag
        if tag == f'{office_ns}annotation':
            return
        if tag in {f'{text_ns}p', f'{text_ns}h'}:
            parts, nested = [], []
            if node.text: parts.append(node.text)
            def walk_inline(parent, idepth):
                if idepth > 128: raise CVError('limits')
                for child in parent:
                    ctag = child.tag
                    if ctag == f'{office_ns}annotation':
                        pass
                    elif ctag in {f'{text_ns}p', f'{text_ns}h'}:
                        nested.append(child)
                    elif ctag == f'{text_ns}s':
                        try: count = int(child.attrib.get(f'{text_ns}c', '1'))
                        except ValueError: count = 1
                        parts.append(' ' * min(max(count, 1), 64))
                    elif ctag == f'{text_ns}tab':
                        parts.append('\t')
                    elif ctag == f'{text_ns}line-break':
                        parts.append('\n')
                    else:
                        if child.text: parts.append(child.text)
                        walk_inline(child, idepth + 1)
                    if child.tail: parts.append(child.tail)
            walk_inline(node, depth + 1)
            out.append(''.join(parts))
            for item in nested:
                collect_blocks(item, out, depth + 1)
            return
        for child in node:
            collect_blocks(child, out, depth + 1)

    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > 500 or sum(e.file_size for e in entries) > 20 * 1024 * 1024: raise CVError('limits')
            names = set()
            total_xml_bytes = 0
            mimetype_ok = False
            body_paragraphs = []
            extra_paragraphs = []
            has_office_text = False
            for entry in entries:
                name = entry.filename
                path = PurePosixPath(name)
                if name in names or name.startswith('/') or '\\' in name or ':' in name or '..' in path.parts or '\x00' in name: raise CVError('unsafe')
                names.add(name)
                if entry.flag_bits & 1: raise CVError('encrypted')
                if entry.compress_type not in {zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED}: raise CVError('format')
                if entry.file_size > 4 * 1024 * 1024 or entry.file_size > max(1024, entry.compress_size * 200): raise CVError('limits')
                lower = name.lower()
                parts_lower = tuple(p.lower() for p in path.parts)
                if (any(p in {'basic', 'scripts', 'dialogs', 'objectreplacements', 'embeddings'} or p.startswith('object ') for p in parts_lower)
                        or any(v in lower for v in ('vbaproject', 'activex'))):
                    raise CVError('unsafe')
                if name == 'mimetype':
                    with archive.open(entry) as stream:
                        mime_bytes = stream.read(129)
                    if len(mime_bytes) > 128: raise CVError('format')
                    mimetype_ok = mime_bytes.strip() == b'application/vnd.oasis.opendocument.text'
                if lower.endswith('.xml'):
                    if entry.file_size > 2 * 1024 * 1024: raise CVError('limits')
                    with archive.open(entry) as stream:
                        xml_bytes = stream.read(2 * 1024 * 1024 + 1)
                    if len(xml_bytes) > 2 * 1024 * 1024: raise CVError('limits')
                    total_xml_bytes += len(xml_bytes)
                    if total_xml_bytes > 8 * 1024 * 1024: raise CVError('limits')
                    # LibreOffice emits a 0-byte Configurations2/accelerator/current.xml.
                    if lower.startswith('configurations2/') and not xml_bytes.strip():
                        continue
                    root = fromstring(xml_bytes)
                    for node in root.iter():
                        local = node.tag.rsplit('}', 1)[-1]
                        if local == 'encryption-data': raise CVError('encrypted')
                        if local in forbidden_tags: raise CVError('unsafe')
                        if local in container_script_tags and (len(node) > 0 or (node.text and node.text.strip())): raise CVError('unsafe')
                        if xlink_href in node.attrib:
                            href = node.attrib[xlink_href].strip()
                            lower_href = href.lower()
                            first_sep = min((idx for idx in (lower_href.find('/'), lower_href.find('?'), lower_href.find('#')) if idx != -1), default=len(lower_href))
                            colon = lower_href.find(':')
                            if colon != -1 and colon < first_sep and re.fullmatch(r'[a-z][a-z0-9+.-]*', lower_href[:colon]):
                                if local != 'a' or not lower_href.startswith(('https://', 'http://', 'mailto:', 'tel:')):
                                    raise CVError('unsafe')
                            elif '..' in PurePosixPath(href).parts:
                                raise CVError('unsafe')
                    if name == 'content.xml':
                        office_text = root.find(f'.//{office_ns}text')
                        if office_text is not None:
                            has_office_text = True
                            collect_blocks(office_text, body_paragraphs)
                    elif name == 'styles.xml':
                        for node in root.iter():
                            if node.tag in header_footer_tags:
                                collect_blocks(node, extra_paragraphs)
            if not mimetype_ok or not has_office_text or not {'mimetype', 'content.xml', 'META-INF/manifest.xml'} <= names:
                raise CVError('format')
            return clean_text('\n'.join([*body_paragraphs, *extra_paragraphs]))
    except CVError: raise
    except Exception: raise CVError('format') from None


def plain_text(data):
    is_utf16 = data.startswith((b'\xff\xfe', b'\xfe\xff'))
    if not is_utf16 and b'\x00' in data: raise CVError('format')
    if len(data) > 512 * 1024:
        encoding = 'utf-16' if is_utf16 else 'utf-8-sig'
        try:
            sample = data[:65536].decode(encoding)
        except UnicodeDecodeError:
            try: sample = data[:65536 - (2 if is_utf16 else 3)].decode(encoding)
            except UnicodeDecodeError: raise CVError('format') from None
        if '\x00' in sample or any(ord(c) < 32 and c not in '\t\n\r\f' for c in sample):
            raise CVError('format')
        raise CVError('limits')
    try:
        text = data.decode('utf-16' if is_utf16 else 'utf-8-sig')
    except UnicodeDecodeError:
        raise CVError('format') from None
    if '\x00' in text or any(ord(c) < 32 and c not in '\t\n\r\f' for c in text):
        raise CVError('format')
    return clean_text(text)


def extract(kind, data):
    if not 0 < len(data) <= MAX_UPLOAD: raise CVError('size')
    if kind == 'pdf': return pdf(data)
    if kind == 'docx' and data.startswith(b'PK\x03\x04'): return docx(data)
    if kind == 'odt' and data.startswith(b'PK\x03\x04'): return odt(data)
    if kind in {'txt', 'md'}: return plain_text(data)
    raise CVError('format')
