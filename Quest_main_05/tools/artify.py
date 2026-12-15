#!/usr/bin/env python3
"""사진 → 스케치 / 스케치 + 파스텔 / 스케치 + 유화  (소렉스튜디오 photo-art 엔진)

이 컴퓨터에서 결정적으로 처리한다(같은 입력이면 같은 결과, 외부 전송 없음).
필수: numpy, Pillow   선택: opencv-contrib-python (있으면 유화 필터·경계 보존 평활화를 더 좋게 처리)

사용:
  python tools/artify.py --input 사진.jpg --out art/2026-12-15_고양이 [--styles sketch,sketch_pastel,sketch_oil] [--max 1600]

표준 출력: 결과 JSON 한 줄 (ASCII 이스케이프). 모든 결과가 검증을 통과하면 종료 코드 0, 아니면 1, 입력 오류는 2.
"""
import argparse
import json
import os
import sys
import time

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

try:
    import cv2  # type: ignore
except Exception:  # OpenCV가 없어도 동작한다
    cv2 = None

HAS_OIL = bool(cv2 is not None and hasattr(cv2, "xphoto") and hasattr(cv2.xphoto, "oilPainting"))

STYLES = {
    "sketch": {"label": "스케치", "file": "sketch.jpg"},
    "sketch_pastel": {"label": "스케치 + 파스텔", "file": "sketch_pastel.jpg"},
    "sketch_oil": {"label": "스케치 + 유화", "file": "sketch_oil.jpg"},
}
EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


# ---------------------------------------------------------------- 공통 도구
def load(path, max_side):
    im = Image.open(path)
    im = ImageOps.exif_transpose(im).convert("RGB")
    ow, oh = im.size
    s = min(1.0, max_side / float(max(ow, oh)))
    if s < 1.0:
        im = im.resize((max(1, round(ow * s)), max(1, round(oh * s))), Image.LANCZOS)
    return im, (ow, oh)


def grain(h, w, cell, seed):
    """-1..1 범위의 부드러운 종이·분필 결 노이즈."""
    rng = np.random.default_rng(seed)
    n = rng.standard_normal((max(2, h // cell), max(2, w // cell))).astype(np.float32)
    n = np.asarray(Image.fromarray(n).resize((w, h), Image.BICUBIC), dtype=np.float32)
    return n / (float(np.abs(n).max()) + 1e-6)


def box_mean(a, r):
    """(2r+1)² 상자 평균 (적분 영상)."""
    k = 2 * r + 1
    pad = ((r + 1, r), (r + 1, r)) + ((0, 0),) * (a.ndim - 2)
    c = np.pad(a, pad, mode="edge").cumsum(0).cumsum(1)
    return (c[k:, k:] - c[:-k, k:] - c[k:, :-k] + c[:-k, :-k]) / (k * k)


def shift(a, dy, dx):
    """out[y, x] = a[y+dy, x+dx] (가장자리는 늘려 채움)."""
    p = max(abs(dy), abs(dx))
    pad = ((p, p), (p, p)) + ((0, 0),) * (a.ndim - 2)
    b = np.pad(a, pad, mode="edge")
    h, w = a.shape[:2]
    return b[p + dy:p + dy + h, p + dx:p + dx + w]


def kuwahara(rgb, r):
    """OpenCV 유화 필터가 없을 때 쓰는 쿠와하라 필터 (붓 자국 같은 평면화)."""
    q = max(1, r // 2)
    lum = rgb.mean(2)
    m, ml, ml2 = box_mean(rgb, q), box_mean(lum, q), box_mean(lum * lum, q)
    var = ml2 - ml * ml
    out, best = None, None
    for dy, dx in ((-q, -q), (-q, q), (q, -q), (q, q)):
        v, mm = shift(var, dy, dx), shift(m, dy, dx)
        if out is None:
            out, best = mm.copy(), v
        else:
            sel = v < best
            out[sel] = mm[sel]
            best = np.where(sel, v, best)
    return out


def smooth_color(im, long_side):
    """경계는 살리고 면은 고르게 (파스텔·유화 바탕)."""
    if cv2 is not None:
        a = np.asarray(im)
        d = 9 if long_side > 1000 else 7
        for _ in range(2):
            a = cv2.bilateralFilter(a, d, 45, 7)
        return Image.fromarray(a)
    return im.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.SMOOTH_MORE)


# ---------------------------------------------------------------- 스타일
def pencil_lines(im, long_side):
    """연필 선 (회색조 0~255, 흰 종이에 어두운 선). 색 닷지 방식."""
    gray = im.convert("L")
    if cv2 is not None:  # 잡티를 먼저 지워 어두운 면이 지저분해지지 않게
        gray = Image.fromarray(cv2.bilateralFilter(np.asarray(gray), 9, 40, 9))
    else:
        gray = gray.filter(ImageFilter.MedianFilter(3))
    g = np.asarray(gray, dtype=np.float32)
    r = max(3, round(long_side / 160))
    inv_blur = np.asarray(Image.fromarray((255 - g).astype(np.uint8)).filter(ImageFilter.GaussianBlur(r)), dtype=np.float32)
    dodge = np.clip(g * 255.0 / np.maximum(255.0 - inv_blur, 1.0), 0, 255)
    lines = 255.0 * (dodge / 255.0) ** 1.4  # 중간 톤 선을 진하게
    lines = np.asarray(Image.fromarray(np.clip(lines, 0, 255).astype(np.uint8)).filter(ImageFilter.MedianFilter(3)), dtype=np.float32)
    return lines


def style_sketch(im, lines, long_side):
    h, w = lines.shape
    paper = grain(h, w, max(2, long_side // 400), 11)
    out = lines * (0.975 + 0.025 * paper)
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "L").convert("RGB")


def style_pastel(im, lines, long_side):
    base = smooth_color(im, long_side).filter(ImageFilter.GaussianBlur(max(2, long_side // 350)))
    hsv = np.asarray(base.convert("HSV"), dtype=np.float32)
    dark = np.clip(hsv[..., 2] / 110.0, 0, 1) ** 1.5            # 어두운 잡티가 색 얼룩이 되지 않게
    hsv[..., 1] = np.clip(hsv[..., 1] * 0.58 * dark + 8, 0, 255)  # 채도를 낮춰 부드럽게
    hsv[..., 2] = np.clip(155 + hsv[..., 2] * 0.42, 0, 255)    # 밝게 띄워 파스텔 톤
    col = np.asarray(Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB"), dtype=np.float32)
    h, w = lines.shape
    chalk = grain(h, w, max(2, long_side // 300), 23)
    col *= (1.0 + 0.045 * chalk)[..., None]
    soft = 1.0 - (1.0 - lines / 255.0) * 0.7                   # 연필 선을 70% 세기로
    out = col * soft[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def style_oil(im, lines, long_side):
    base = smooth_color(im, long_side)
    size = max(4, round(long_side / 230))
    if HAS_OIL:
        bgr = cv2.cvtColor(np.asarray(base), cv2.COLOR_RGB2BGR)
        oil = cv2.cvtColor(cv2.xphoto.oilPainting(bgr, size, 1), cv2.COLOR_BGR2RGB).astype(np.float32)
    else:
        oil = kuwahara(np.asarray(base, dtype=np.float32), size)
    img = Image.fromarray(np.clip(oil, 0, 255).astype(np.uint8))
    img = ImageEnhance.Brightness(ImageEnhance.Color(img).enhance(1.25)).enhance(1.05)
    a = np.asarray(img, dtype=np.float32)
    g = a.mean(2)
    relief = g - np.roll(np.roll(g, 1, 0), 1, 1)               # 붓 자국 같은 약한 요철
    a += 0.28 * np.clip(relief, -40, 40)[..., None]
    h, w = lines.shape
    canvas = grain(h, w, max(2, long_side // 500), 37)
    a *= (1.0 + 0.02 * canvas)[..., None]
    out = a * (0.55 + 0.45 * lines / 255.0)[..., None]           # 스케치 선은 연하게
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


RUN = {"sketch": style_sketch, "sketch_pastel": style_pastel, "sketch_oil": style_oil}


# ---------------------------------------------------------------- 검증
def verify(style, out, src):
    a = np.asarray(out, dtype=np.float32)
    s = np.asarray(src, dtype=np.float32)
    checks = [
        {"id": "size", "label": "원본(축소본)과 같은 크기", "ok": a.shape == s.shape, "value": "%dx%d" % (a.shape[1], a.shape[0])},
        {"id": "not_blank", "label": "빈 그림 아님 (명암 표준편차 > 8)", "ok": float(a.std()) > 8, "value": round(float(a.std()), 1)},
        {"id": "changed", "label": "원본과 달라짐 (평균 차이 > 6)", "ok": float(np.abs(a - s).mean()) > 6, "value": round(float(np.abs(a - s).mean()), 1)},
    ]
    if style == "sketch":
        sat = float((a.max(2) - a.min(2)).mean())
        checks.append({"id": "paper", "label": "흰 종이 바탕 (평균 밝기 > 150)", "ok": float(a.mean()) > 150, "value": round(float(a.mean()), 1)})
        checks.append({"id": "mono", "label": "무채색", "ok": sat < 2, "value": round(sat, 2)})
    else:
        sat = float((a.max(2) - a.min(2)).mean())
        checks.append({"id": "color", "label": "색이 남아 있음 (채도 > 6)", "ok": sat > 6, "value": round(sat, 1)})
    return checks


# ---------------------------------------------------------------- 실행
def main():
    ap = argparse.ArgumentParser(description="사진 → 스케치 / 스케치+파스텔 / 스케치+유화")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--styles", default=",".join(STYLES))
    ap.add_argument("--max", type=int, default=1600, help="긴 변 최대 픽셀 (512~4096)")
    ap.add_argument("--quality", type=int, default=93)
    args = ap.parse_args()

    def fail(msg, code=2):
        print(json.dumps({"ok": False, "error": msg}))
        sys.exit(code)

    styles = [s.strip() for s in args.styles.split(",") if s.strip()]
    bad = [s for s in styles if s not in STYLES]
    if not styles or bad:
        fail("알 수 없는 스타일: %s (가능: %s)" % (", ".join(bad) or "(없음)", ", ".join(STYLES)))
    if not os.path.isfile(args.input):
        fail("입력 파일이 없습니다: %s" % args.input)
    if os.path.splitext(args.input)[1].lower() not in EXTS:
        fail("지원하지 않는 형식입니다 (jpg, png, webp, bmp)")
    max_side = max(512, min(4096, args.max))
    os.makedirs(args.out, exist_ok=True)

    t0 = time.time()
    try:
        im, (ow, oh) = load(args.input, max_side)
    except Exception as e:  # 손상된 파일 등
        fail("사진을 열지 못했습니다: %s" % e)
    long_side = max(im.size)
    lines = pencil_lines(im, long_side)

    outputs = []
    for st in styles:
        t = time.time()
        res = {"style": st, "label": STYLES[st]["label"], "file": STYLES[st]["file"]}
        try:
            out = RUN[st](im, lines, long_side)
            out.save(os.path.join(args.out, STYLES[st]["file"]), "JPEG", quality=args.quality, optimize=True)
            res["checks"] = verify(st, out, im)
            res["ok"] = all(c["ok"] for c in res["checks"])
        except Exception as e:
            res["ok"], res["error"], res["checks"] = False, "%s: %s" % (type(e).__name__, e), []
        res["ms"] = round((time.time() - t) * 1000)
        outputs.append(res)

    result = {
        "ok": all(o["ok"] for o in outputs),
        "engine": {"python": sys.version.split()[0], "opencv": bool(cv2 is not None), "oil": "cv2.xphoto.oilPainting" if HAS_OIL else "kuwahara(numpy)"},
        "input": {"width": im.size[0], "height": im.size[1], "orig_width": ow, "orig_height": oh},
        "outputs": outputs,
        "ms": round((time.time() - t0) * 1000),
    }
    print(json.dumps(result))
    sys.exit(0 if result["ok"] else 1)


if __name__ == "__main__":
    main()
