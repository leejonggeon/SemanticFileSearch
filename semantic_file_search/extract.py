"""파일 내용 텍스트 추출 (옵트인 내용 색인용).

원칙
- 복호화·DRM 우회 시도를 하지 않는다. 포맷 검증에 실패하거나(확장자와 실제 구조 불일치 = DRM 가능성),
  암호화 표식이 있으면 ``encrypted`` 로 분류하고 파일명 색인으로만 처리한다.
- 추출한 평문은 호출자가 임베딩 계산에만 쓰고 저장하지 않는다.
- 읽기는 공유 모드·읽기 전용이며 텍스트 계열은 앞부분 일부만 읽는다.

status 값: ok | empty | encrypted | denied | unreadable | unsupported | too_large
"""

from __future__ import annotations

import html
import io
import logging
import re
import unicodedata
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

logging.getLogger("pypdf").setLevel(logging.ERROR)

TEXT_EXTS = {
    "txt", "md", "markdown", "rst", "csv", "tsv", "json", "yaml", "yml", "xml", "html", "htm", "log",
    "py", "js", "ts", "tsx", "jsx", "java", "kt", "c", "cpp", "cc", "h", "hpp", "cs", "go", "rs", "rb", "php",
    "swift", "r", "sql", "sh", "ps1", "psm1", "bat", "cmd", "ini", "cfg", "conf", "toml", "properties",
    "vm", "ftl", "css", "scss", "less", "vue", "svelte", "ipynb", "tex", "bib", "srt", "vtt",
}
OFFICE_EXTS = {"docx", "xlsx", "pptx", "hwpx"}
PDF_EXTS = {"pdf"}
HWP_EXTS = {"hwp"}
SUPPORTED_EXTS = TEXT_EXTS | OFFICE_EXTS | PDF_EXTS | HWP_EXTS

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ZIP_MAGIC = b"PK\x03\x04"
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"[ \t\r\f\v]+")
_NL_RE = re.compile(r"\n{3,}")


@dataclass
class ExtractResult:
    status: str
    text: str = ""
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "ok"


def is_supported(ext: str) -> bool:
    return ext.lower() in SUPPORTED_EXTS


def extract_text(path: str, ext: str, max_chars: int = 1500, text_read_bytes: int = 65536,
                 max_file_bytes: int = 512 * 1024 * 1024) -> ExtractResult:
    ext = ext.lower()
    if ext not in SUPPORTED_EXTS:
        return ExtractResult("unsupported")
    try:
        p = Path(path)
        size = p.stat().st_size
        if size == 0:
            return ExtractResult("empty")
        if ext in TEXT_EXTS:
            with open(p, "rb") as fh:
                data = fh.read(text_read_bytes)
            res = _extract_plain(data)
        else:
            if size > max_file_bytes:
                return ExtractResult("too_large")
            # 컨테이너 포맷은 파일 핸들을 넘겨 필요한 부분만 읽는다 (zip 중앙 디렉터리, PDF xref 등)
            with open(p, "rb") as fh:
                head = fh.read(1024)
                fh.seek(0)
                if ext in OFFICE_EXTS:
                    res = _extract_office_zip(fh, head, ext)
                elif ext in PDF_EXTS:
                    res = _extract_pdf(fh, head, max_chars)
                else:
                    res = _extract_hwp(fh, head)
    except PermissionError as e:
        return ExtractResult("denied", detail=str(e))
    except OSError as e:
        return ExtractResult("denied" if getattr(e, "winerror", 0) in (5, 32, 33) else "unreadable", detail=str(e))
    except Exception as e:  # noqa: BLE001 - 파서 오류는 모두 '읽을 수 없음' 으로 폴백
        return ExtractResult("unreadable", detail=f"{type(e).__name__}: {e}")
    return _finalize(res, max_chars)


# ----------------------------------------------------------------------------- 공통

def _finalize(res: ExtractResult, max_chars: int) -> ExtractResult:
    if res.status != "ok":
        return res
    text = _clean(res.text)
    if not text:
        return ExtractResult("empty")
    if not _looks_like_text(text):
        return ExtractResult("unreadable", detail="garbled")
    return ExtractResult("ok", text[:max_chars])


def _clean(text: str) -> str:
    text = text.replace("\x00", "")
    text = _WS_RE.sub(" ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    return _NL_RE.sub("\n\n", text).strip()


def _looks_like_text(text: str, sample: int = 4000) -> bool:
    """제어문자·치환문자·비할당 코드포인트 비율로 암호문/바이너리를 걸러낸다."""
    s = text[:sample]
    if not s:
        return False
    bad = 0
    for ch in s:
        if ch in "\n\t ":
            continue
        if ch == "\ufffd":
            bad += 1
            continue
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Cn", "Co", "Cs"):
            bad += 1
    return bad / max(len(s), 1) < 0.05


def _decode(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8", errors="replace")
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    try:
        return data.decode("cp949")
    except UnicodeDecodeError:
        return data.decode("utf-8", errors="replace")


# ----------------------------------------------------------------------------- 텍스트

def _extract_plain(data: bytes) -> ExtractResult:
    head = data[:8192]
    if b"\x00" in head and not head.startswith((b"\xff\xfe", b"\xfe\xff")):
        return ExtractResult("unreadable", detail="binary")
    text = _decode(data)
    # 마지막 줄은 바이트 경계에서 잘렸을 수 있으므로 버린다
    if len(data) >= 65536 and "\n" in text:
        text = text[:text.rfind("\n")]
    return ExtractResult("ok", text)


# ----------------------------------------------------------------------------- Office(OOXML/HWPX)

# 네임스페이스 접두사 유무(<w:t>, <x:t>, <t>)에 모두 대응
_OFFICE_PARTS = {
    "docx": (re.compile(r"^word/(document|header\d*|footer\d*)\.xml$"),
             re.compile(r"<(?:\w+:)?t(?:\s[^>]*)?>([^<]*)</(?:\w+:)?t>|<(?:\w+:)?p[\s>]")),
    "xlsx": (re.compile(r"^xl/sharedStrings\.xml$"),
             re.compile(r"<(?:\w+:)?t(?:\s[^>]*)?>([^<]*)</(?:\w+:)?t>|<(?:\w+:)?si>")),
    "pptx": (re.compile(r"^ppt/slides/slide\d+\.xml$"),
             re.compile(r"<(?:\w+:)?t(?:\s[^>]*)?>([^<]*)</(?:\w+:)?t>|<(?:\w+:)?p[\s>]")),
    "hwpx": (re.compile(r"^Contents/section\d+\.xml$"),
             re.compile(r"<(?:\w+:)?t(?:\s[^>]*)?>([^<]*)</(?:\w+:)?t>|<(?:\w+:)?p[\s>]")),
}


def _slide_key(name: str) -> tuple:
    m = re.search(r"(\d+)", name)
    return (int(m.group(1)) if m else 0, name)


def _extract_office_zip(fh, head: bytes, ext: str) -> ExtractResult:
    if head.startswith(_OLE_MAGIC):
        # 최신 Office 암호 문서는 OLE 컨테이너(EncryptionInfo/EncryptedPackage) 로 저장된다
        return ExtractResult("encrypted", detail="ole-encrypted-package")
    if not head.startswith(_ZIP_MAGIC):
        return ExtractResult("encrypted", detail="container-mismatch")
    part_re, text_re = _OFFICE_PARTS[ext]
    try:
        zf = zipfile.ZipFile(fh)
    except zipfile.BadZipFile:
        return ExtractResult("encrypted", detail="bad-zip")
    with zf:
        names = sorted((n for n in zf.namelist() if part_re.match(n)), key=_slide_key)
        if not names:
            return ExtractResult("unreadable", detail="no-text-part")
        out: list[str] = []
        total = 0
        for name in names:
            try:
                xml = zf.read(name).decode("utf-8", errors="replace")
            except (RuntimeError, zipfile.BadZipFile):
                return ExtractResult("encrypted", detail="zip-encrypted-entry")
            for m in text_re.finditer(xml):
                if m.group(1) is None:
                    out.append("\n")
                else:
                    out.append(html.unescape(m.group(1)))
                    total += len(m.group(1))
            if total > 20000:
                break
    return ExtractResult("ok", "".join(out))


# ----------------------------------------------------------------------------- PDF

def _extract_pdf(fh, head: bytes, max_chars: int, max_pages: int = 8) -> ExtractResult:
    if b"%PDF-" not in head:
        return ExtractResult("encrypted", detail="container-mismatch")
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(fh, strict=False)
        if reader.is_encrypted:
            try:
                # 사용자 암호 없이 권한 암호만 걸린 PDF 는 빈 암호로 열린다. 그 외는 시도하지 않는다.
                if not reader.decrypt(""):
                    return ExtractResult("encrypted", detail="user-password")
            except Exception as e:  # noqa: BLE001 - AES 등 복호화 모듈 부재 포함
                return ExtractResult("encrypted", detail=type(e).__name__)
        out: list[str] = []
        total = 0
        for i, page in enumerate(reader.pages):
            if i >= max_pages or total >= max_chars * 2:
                break
            t = page.extract_text() or ""
            out.append(t)
            total += len(t)
    except PdfReadError as e:
        return ExtractResult("unreadable", detail=f"PdfReadError: {e}")
    return ExtractResult("ok", "\n".join(out))


# ----------------------------------------------------------------------------- HWP 5.x

_HWPTAG_PARA_TEXT = 67


def _hwp_para_text(payload: bytes) -> str:
    """HWP 문단 텍스트(UTF-16LE). 인라인/확장 컨트롤 문자는 8 WCHAR 를 차지하므로 건너뛴다."""
    units = len(payload) // 2
    out: list[str] = []
    i = 0
    while i < units:
        code = int.from_bytes(payload[2 * i:2 * i + 2], "little")
        if code < 32:
            if code in (0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31):
                if code in (10, 13):
                    out.append("\n")
                i += 1
            else:
                i += 8
            continue
        out.append(chr(code))
        i += 1
    return "".join(out)


def _extract_hwp(fh, head: bytes) -> ExtractResult:
    if not head.startswith(_OLE_MAGIC):
        return ExtractResult("encrypted", detail="container-mismatch")
    import olefile

    with olefile.OleFileIO(fh) as ole:
        if not ole.exists("FileHeader"):
            return ExtractResult("unreadable", detail="no-fileheader")
        header = ole.openstream("FileHeader").read()
        if not header.startswith(b"HWP Document File"):
            return ExtractResult("unreadable", detail="not-hwp5")
        flags = int.from_bytes(header[36:40], "little")
        compressed = bool(flags & 0x1)
        if flags & 0x2:
            return ExtractResult("encrypted", detail="hwp-password")
        if flags & 0x4:
            return ExtractResult("encrypted", detail="hwp-distribution")
        sections = sorted((e for e in ole.listdir() if len(e) == 2 and e[0] == "BodyText" and e[1].startswith("Section")),
                          key=lambda e: _slide_key(e[1]))
        out: list[str] = []
        total = 0
        for entry in sections:
            raw = ole.openstream(entry).read()
            if compressed:
                try:
                    raw = zlib.decompress(raw, -15)
                except zlib.error:
                    return ExtractResult("unreadable", detail="hwp-inflate")
            i = 0
            n = len(raw)
            while i + 4 <= n:
                h = int.from_bytes(raw[i:i + 4], "little")
                tag = h & 0x3FF
                size = (h >> 20) & 0xFFF
                i += 4
                if size == 0xFFF:
                    if i + 4 > n:
                        break
                    size = int.from_bytes(raw[i:i + 4], "little")
                    i += 4
                if tag == _HWPTAG_PARA_TEXT:
                    t = _hwp_para_text(raw[i:i + size])
                    out.append(t + "\n")
                    total += len(t)
                i += size
            if total > 20000:
                break
    return ExtractResult("ok", "".join(out))
