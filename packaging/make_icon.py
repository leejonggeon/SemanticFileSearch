"""아이콘 시안 생성기 (개발용). 외부 이미지 없이 도형만으로 그려 저작권 문제가 없다.

사용:  python packaging/make_icon.py            -> packaging/icon_preview.png (3안 비교) + 각 안의 .ico
       python packaging/make_icon.py --select B -> packaging/app.ico 로 채택
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent
S = 512  # 작업 해상도 (고해상도로 그린 뒤 축소)

# 색상: Windows 11 Fluent 느낌의 청록 계열 + 문서 흰색 + 포인트 주황
BG_TOP, BG_BOT = (26, 115, 232), (16, 70, 160)
PAPER = (255, 255, 255)
PAPER_LINE = (205, 215, 230)
LENS = (120, 200, 255, 140)
RING = (28, 40, 70)
ACCENT = (255, 150, 40)
NODE = (255, 255, 255)


def _lerp(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _bg(img: Image.Image, radius=110):
    """둥근 사각 그라데이션 배경."""
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    for y in range(S):
        gd.line([(0, y), (S, y)], fill=_lerp(BG_TOP, BG_BOT, y / S) + (255,))
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)


def _paper(d: ImageDraw.ImageDraw, box, fold=46):
    x0, y0, x1, y1 = box
    d.polygon([(x0, y0), (x1 - fold, y0), (x1, y0 + fold), (x1, y1), (x0, y1)], fill=PAPER)
    d.polygon([(x1 - fold, y0), (x1 - fold, y0 + fold), (x1, y0 + fold)], fill=PAPER_LINE)
    for i, w in enumerate((0.55, 0.75, 0.65, 0.7)):
        yy = y0 + 95 + i * 42
        d.rounded_rectangle([x0 + 34, yy, x0 + 34 + (x1 - x0 - 68) * w, yy + 16], radius=8, fill=PAPER_LINE)


def _magnifier(img: Image.Image, cx, cy, r, handle_len=150, ring_w=26):
    """렌즈(반투명) + 테두리 + 손잡이. 렌즈 내부는 호출자가 그린다."""
    overlay = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    od.ellipse([cx - r, cy - r, cx + r, cy + r], fill=LENS)
    img.alpha_composite(overlay)
    d = ImageDraw.Draw(img)
    ang = math.radians(45)
    hx0, hy0 = cx + (r + ring_w * 0.3) * math.cos(ang), cy + (r + ring_w * 0.3) * math.sin(ang)
    hx1, hy1 = cx + (r + handle_len) * math.cos(ang), cy + (r + handle_len) * math.sin(ang)
    d.line([(hx0, hy0), (hx1, hy1)], fill=RING, width=ring_w + 18)
    d.ellipse([hx1 - (ring_w + 18) / 2, hy1 - (ring_w + 18) / 2, hx1 + (ring_w + 18) / 2, hy1 + (ring_w + 18) / 2], fill=RING)
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=RING, width=ring_w)


def concept_a() -> Image.Image:
    """A. 문서 + 돋보기, 렌즈 안에 '연결된 의미 노드'."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    _bg(img)
    d = ImageDraw.Draw(img)
    _paper(d, (96, 70, 330, 400))
    cx, cy, r = 300, 290, 118
    _magnifier(img, cx, cy, r)
    d = ImageDraw.Draw(img)
    pts = [(cx - 50, cy + 30), (cx + 10, cy - 50), (cx + 58, cy + 38), (cx - 5, cy + 5)]
    for a, b in [(0, 1), (1, 2), (0, 3), (3, 2), (1, 3)]:
        d.line([pts[a], pts[b]], fill=NODE, width=9)
    for i, (x, y) in enumerate(pts):
        rr = 20 if i == 3 else 15
        d.ellipse([x - rr, y - rr, x + rr, y + rr], fill=ACCENT if i == 3 else NODE)
    return img


def concept_b() -> Image.Image:
    """B. 돋보기 렌즈 안에 '가A' — 한국어·영어 다국어 의미 검색 강조."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    _bg(img)
    d = ImageDraw.Draw(img)
    _paper(d, (70, 60, 290, 380))
    cx, cy, r = 285, 265, 135
    _magnifier(img, cx, cy, r)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(r"C:\Windows\Fonts\malgunbd.ttf", 128)
    for txt, dx, color in (("가", -78, NODE), ("A", 30, ACCENT)):
        bbox = d.textbbox((0, 0), txt, font=font)
        w, h = bbox[2] - bbox[0], bbox[3] - bbox[1]
        d.text((cx + dx - w / 2 - bbox[0], cy - h / 2 - bbox[1]), txt, font=font, fill=color)
    return img


def concept_c() -> Image.Image:
    """C. 폴더 + 돋보기, 렌즈 안에 '≈'(유사) 물결 — 폴더 단위 의미 검색."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    _bg(img)
    d = ImageDraw.Draw(img)
    # 폴더
    d.rounded_rectangle([70, 150, 350, 390], radius=28, fill=(255, 205, 90))
    d.rounded_rectangle([70, 120, 200, 180], radius=22, fill=(255, 205, 90))
    d.rounded_rectangle([70, 190, 350, 390], radius=28, fill=(255, 225, 140))
    cx, cy, r = 320, 300, 120
    _magnifier(img, cx, cy, r)
    d = ImageDraw.Draw(img)
    for k, (dy, color) in enumerate(((-32, NODE), (12, ACCENT), (56, NODE))):
        pts = []
        for i in range(0, 121):
            x = cx - 70 + i * 140 / 120
            y = cy + dy + 14 * math.sin(i / 120 * math.pi * 2)
            pts.append((x, y))
        d.line(pts, fill=color, width=14, joint="curve")
    return img


CONCEPTS = {"A": ("문서+돋보기+의미 노드", concept_a), "B": ("돋보기 속 '가A' (다국어)", concept_b),
            "C": ("폴더+돋보기+유사 물결", concept_c)}
ICO_SIZES = [(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (24, 24), (16, 16)]


def save_ico(img: Image.Image, path: Path):
    base = img.resize((256, 256), Image.LANCZOS)
    base.save(path, format="ICO", sizes=ICO_SIZES)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--select", choices=list(CONCEPTS), help="해당 안을 packaging/app.ico 로 채택")
    args = ap.parse_args()

    rendered = {k: fn() for k, (_, fn) in CONCEPTS.items()}
    for k, im in rendered.items():
        save_ico(im, HERE / f"icon_{k}.ico")

    # 비교용 프리뷰: 각 안을 256 / 48 / 32 / 16 px 로 나란히
    font = ImageFont.truetype(r"C:\Windows\Fonts\malgunbd.ttf", 22)
    sheet = Image.new("RGBA", (3 * 360, 420), (240, 240, 240, 255))
    sd = ImageDraw.Draw(sheet)
    for col, (k, im) in enumerate(rendered.items()):
        x = col * 360 + 20
        sd.text((x, 10), f"{k}. {CONCEPTS[k][0]}", font=font, fill=(30, 30, 30))
        sheet.alpha_composite(im.resize((256, 256), Image.LANCZOS), (x, 50))
        xx = x
        for sz in (48, 32, 24, 16):
            sheet.alpha_composite(im.resize((sz, sz), Image.LANCZOS), (xx, 330 + (48 - sz)))
            xx += sz + 18
        # 작업표시줄 느낌의 어두운 배경에서도 확인
        sd.rectangle([x + 180, 320, x + 320, 390], fill=(32, 32, 32))
        sheet.alpha_composite(im.resize((32, 32), Image.LANCZOS), (x + 200, 339))
        sheet.alpha_composite(im.resize((16, 16), Image.LANCZOS), (x + 260, 347))
    sheet.save(HERE / "icon_preview.png")
    print("프리뷰:", HERE / "icon_preview.png")

    if args.select:
        save_ico(rendered[args.select], HERE / "app.ico")
        rendered[args.select].resize((256, 256), Image.LANCZOS).save(HERE / "app.png")
        print(f"채택: {args.select} -> {HERE / 'app.ico'}")


if __name__ == "__main__":
    main()
