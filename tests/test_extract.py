import io
import zipfile

from semantic_file_search.extract import extract_text

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 504


def _write(tmp_path, name, data: bytes):
    p = tmp_path / name
    p.write_bytes(data)
    return str(p)


def _docx(paragraphs):
    buf = io.BytesIO()
    body = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in paragraphs)
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", f'<w:document xmlns:w="x"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


def _xlsx(strings):
    buf = io.BytesIO()
    si = "".join(f"<si><t>{s}</t></si>" for s in strings)
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/sharedStrings.xml", f"<sst>{si}</sst>")
    return buf.getvalue()


def _pptx(slides):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for i, texts in enumerate(slides, 1):
            runs = "".join(f"<a:p><a:r><a:t>{t}</a:t></a:r></a:p>" for t in texts)
            z.writestr(f"ppt/slides/slide{i}.xml", f"<p:sld>{runs}</p:sld>")
    return buf.getvalue()


def _pdf(text: str) -> bytes:
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    w = PdfWriter()
    page = w.add_blank_page(width=300, height=300)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): w._add_object(font)})})
    stream = DecodedStreamObject()
    stream.set_data(f"BT /F1 12 Tf 20 200 Td ({text}) Tj ET".encode("latin-1"))
    page[NameObject("/Contents")] = w._add_object(stream)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def test_plain_text_utf8_and_cp949(tmp_path):
    p = _write(tmp_path, "a.md", "# 아파트 실거래가 수집기\n부동산 시세".encode("utf-8"))
    r = extract_text(p, "md")
    assert r.ok and "부동산 시세" in r.text
    p = _write(tmp_path, "b.txt", "한글 cp949 문서".encode("cp949"))
    assert extract_text(p, "txt").text == "한글 cp949 문서"


def test_binary_with_text_extension_is_unreadable(tmp_path):
    p = _write(tmp_path, "weird.txt", bytes(range(256)) * 4)
    assert extract_text(p, "txt").status == "unreadable"


def test_office_formats(tmp_path):
    assert "두 번째 문단" in extract_text(_write(tmp_path, "d.docx", _docx(["첫 문단", "두 번째 문단"])), "docx").text
    assert "매출 합계" in extract_text(_write(tmp_path, "x.xlsx", _xlsx(["매출 합계", "Q1"])), "xlsx").text
    r = extract_text(_write(tmp_path, "p.pptx", _pptx([["제목"], ["본문 슬라이드"]])), "pptx")
    assert r.ok and r.text.index("제목") < r.text.index("본문 슬라이드")


def test_encrypted_office_detected_without_decrypting(tmp_path):
    # 최신 Office 암호 문서 = OLE 컨테이너
    assert extract_text(_write(tmp_path, "secret.docx", OLE_MAGIC), "docx").status == "encrypted"
    # DRM: 확장자는 docx 지만 zip 도 OLE 도 아닌 임의 바이트
    assert extract_text(_write(tmp_path, "drm.xlsx", b"FASOO-DRM\x01\x02" + bytes(range(200))), "xlsx").status == "encrypted"
    assert extract_text(_write(tmp_path, "drm.pdf", b"\x89DRM" + b"\x00" * 2000), "pdf").status == "encrypted"
    assert extract_text(_write(tmp_path, "drm.hwp", b"\x00\x01" * 600), "hwp").status == "encrypted"


def test_pdf_text_and_password_pdf(tmp_path):
    r = extract_text(_write(tmp_path, "r.pdf", _pdf("Quarterly Revenue Report")), "pdf")
    assert r.ok and "Quarterly Revenue Report" in r.text

    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_pdf("top secret"))))
    w.encrypt(user_password="pw", algorithm="RC4-128")
    out = io.BytesIO()
    w.write(out)
    assert extract_text(_write(tmp_path, "locked.pdf", out.getvalue()), "pdf").status == "encrypted"


def test_hwp_para_text_skips_inline_controls():
    from semantic_file_search.extract import _hwp_para_text
    # 인라인 컨트롤(코드 3)은 8 WCHAR(16바이트)를 차지하므로 뒤따르는 14바이트 파라미터를 건너뛰어야 한다
    txt = _hwp_para_text("한글\r".encode("utf-16le") + b"\x03\x00" + b"\x00" * 14 + "끝".encode("utf-16le"))
    assert txt == "한글\n끝"


def test_unsupported_empty_and_denied(tmp_path):
    assert extract_text(_write(tmp_path, "img.jpg", b"\xff\xd8"), "jpg").status == "unsupported"
    assert extract_text(_write(tmp_path, "e.txt", b""), "txt").status == "empty"
    assert extract_text(str(tmp_path / "missing.txt"), "txt").status in ("denied", "unreadable")
