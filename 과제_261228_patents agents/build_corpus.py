"""특허 공보 PDF 1,000건 → data/corpus.jsonl

공보 PDF에서 글자를 뽑아 청구항·기술분야·과제·해결수단·효과·실시예·도면 설명으로 나누고,
운전 조건 숫자(전압·전류밀도·체류시간·pH·농도·제거율)가 들어 있는 문장을 따로 모아 둔다.
LLM은 쓰지 않는다. 한 번만 돌리면 된다.

  python build_corpus.py                      # 기본: 이 폴더의 침출수_데이터셋_1000건
  python build_corpus.py --dataset "<폴더>"

pdftotext(poppler)가 있으면 그것을 쓰고, 없으면 pypdf를 쓴다(pip install pypdf).
"""
import argparse, json, re, shutil, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent

HEADINGS = {
    "claims": ["특허청구의 범위", "특허청구범위", "청구범위", "청구의 범위"],
    "field": ["기 술 분 야", "기술분야", "발명이 속하는 기술분야", "발명이 속하는 기술 및 그 분야의 종래기술"],
    "background": ["배 경 기 술", "배경기술", "종래기술"],
    "problem": ["해결하려는 과제", "발명이 이루고자 하는 기술적 과제", "발명의 목적"],
    "solution": ["과제의 해결 수단", "발명의 구성 및 작용", "발명의 구성"],
    "effects": ["발명의 효과"],
    "drawings": ["도면의 간단한 설명"],
    "embodiment": ["발명을 실시하기 위한 구체적인 내용", "발명의 실시를 위한 구체적인 내용", "실시예", "실 시 예"],
    "signs": ["부호의 설명"],
    "_desc": ["명 세 서", "발명의 상세한 설명"],
    "_figs": ["도면", "도면1", "도면 1"],
}
KEEP = ["claims", "field", "problem", "solution", "effects", "embodiment", "drawings"]

UNIT = (r"(?:mA/㎠|mA/cm2|mA/cm²|㎃/㎠|A/㎡|A/m2|A/m²|A/dm2|kWh/㎥|kWh|㎾|kW|W|V|볼트|암페어|A|"
        r"mg/[lL]|㎎/[lL]|㎎/ℓ|mg/ℓ|ppm|%|℃|°C|분|시간|hr|min|초|"
        r"L/min|L/분|L/hr|L/h|L/일|ℓ/min|㎥/일|㎥/d|㎥/hr|㎥/h|m3/일|m3/d|㎖/분|ml/min|rpm|kPa|MPa|bar|㎚|nm|㎛|μm|mW/㎠|mJ/㎠)")
NUM_UNIT = re.compile(r"\d+(?:[.,]\d+)?\s*(?:~|∼|-|내지|에서)?\s*(?:\d+(?:[.,]\d+)?)?\s*" + UNIT)
PH = re.compile(r"pH\s*\d")
KEYS = re.compile(r"전압|전류|체류|유량|유속|제거|효율|pH|농도|COD|BOD|암모니아|질소|T-N|TN|NH|색도|SS|전극|막|자외선|UV|오존")
IPC = re.compile(r"\b([A-H]\d{2}[A-Z])\s*(\d{1,4}/\d{1,6})")
NOISE = re.compile(r"^\s*(?:등록특허|공개특허|등록실용신안|공개실용신안)\s*(?:10|20)-[\d-]+\s*$|^\s*-\s*\d+\s*-\s*$")


def pdf_text(pdf: Path) -> str:
    if shutil.which("pdftotext"):
        out = subprocess.run(["pdftotext", "-enc", "UTF-8", str(pdf), "-"], capture_output=True)
        return out.stdout.decode("utf-8", "ignore")
    from pypdf import PdfReader  # pip install pypdf
    return "\n".join((p.extract_text() or "") for p in PdfReader(str(pdf)).pages)


def clean_lines(raw: str) -> list[str]:
    lines = []
    for ln in raw.replace("\x0c", "\n").splitlines():
        if NOISE.match(ln):
            continue
        lines.append(ln.rstrip())
    return lines


def heading_of(line: str):
    s = line.strip()
    if not s or len(s) > 40:
        return None
    for key, names in HEADINGS.items():
        for n in names:
            if s == n or s.replace(" ", "") == n.replace(" ", ""):
                return key
    return None


def join(lines: list[str]) -> str:
    """줄바꿈으로 끊긴 문단을 잇는다. 빈 줄은 문단 경계."""
    paras, cur = [], []
    for ln in lines:
        if ln.strip():
            cur.append(ln.strip())
        elif cur:
            paras.append(" ".join(cur)); cur = []
    if cur:
        paras.append(" ".join(cur))
    return "\n".join(paras)


def split_sections(lines: list[str]) -> dict:
    marks = [(i, heading_of(ln)) for i, ln in enumerate(lines)]
    marks = [(i, k) for i, k in marks if k]
    sec = {}
    for n, (i, k) in enumerate(marks):
        end = marks[n + 1][0] if n + 1 < len(marks) else len(lines)
        if k.startswith("_"):
            continue
        body = join(lines[i + 1:end])
        if k == "claims" and not body.lstrip().startswith("청구항") and "청구항" not in body[:200]:
            pass
        if body and k not in sec:
            sec[k] = body
        elif body and k in sec:
            sec[k] += "\n" + body
    return sec


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[다음함됨임])\.\s+|(?<=\.)\s+(?=[가-힣A-Z(])|\n", text)
    return [p.strip() for p in parts if p and p.strip()]


def condition_sentences(sec: dict, limit=40) -> list[str]:
    seen, out = set(), []
    for k in ["embodiment", "solution", "effects", "claims"]:
        for s in sentences(sec.get(k, "")):
            if len(s) > 320 or len(s) < 12:
                continue
            if not (NUM_UNIT.search(s) or PH.search(s)):
                continue
            key = re.sub(r"\s", "", s)
            if key in seen:
                continue
            seen.add(key)
            out.append((0 if KEYS.search(s) else 1, len(out), s))
    out.sort()
    return [s for _, _, s in out[:limit]]


def build_one(meta: dict, dataset: Path):
    pdf = dataset / meta["파일명"]
    raw = pdf_text(pdf)
    lines = clean_lines(raw)
    first = "\n".join(lines[:60])
    ipc = sorted({f"{a} {b}" for a, b in IPC.findall(first)})
    sec = split_sections(lines)
    full = join(lines)
    claims = sec.get("claims", "")
    if not claims:
        m = re.search(r"청구항\s*1\b.*", full, re.S)
        claims = m.group(0)[:8000] if m else ""
    rec = {
        "id": meta["문헌번호"], "no": int(meta["번호"]), "title": meta["발명의명칭"], "kind": meta["공보종류"],
        "date": meta["출원일"], "pages": int(meta.get("쪽수") or 0), "ipc": ipc, "where": meta.get("침출수_위치", ""),
        "abstract": meta.get("요약", ""), "source": meta.get("원문출처", ""), "file": meta["파일명"],
        "claims": claims[:12000],
        **{k: sec.get(k, "")[:12000] for k in KEEP if k != "claims"},
        "conditions": condition_sentences({**sec, "claims": claims}),
        "text": full,
    }
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default=str(ROOT / "침출수_데이터셋_1000건"), help="침출수_데이터셋_1000건 폴더 (metadata.jsonl, PDF/)")
    ap.add_argument("--out", default=str(ROOT / "data" / "corpus.jsonl"))
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    ds = Path(a.dataset)
    metas = [json.loads(l) for l in (ds / "metadata.jsonl").read_text(encoding="utf-8-sig").splitlines() if l.strip()]
    t0 = time.time()
    with ThreadPoolExecutor(a.workers) as ex:
        recs = list(ex.map(lambda m: build_one(m, ds), metas))
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    chars = sum(len(re.sub(r"\s", "", r["text"])) for r in recs)
    have = {k: sum(1 for r in recs if r.get(k)) for k in KEEP}
    stats = {"patents": len(recs), "pages": sum(r["pages"] for r in recs), "chars_no_space": chars,
             "with_conditions": sum(1 for r in recs if r["conditions"]), "sections_found": have,
             "seconds": round(time.time() - t0, 1)}
    (out.parent / "corpus_stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.exit(main())
