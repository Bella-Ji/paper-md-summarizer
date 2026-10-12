"""Build the literature matrix Excel from the classification md + vault summaries.

Sources (the md files are the source of truth; the xlsx is a derived file):
  - classification md: one row per reference with tab, citation type (A/B/C/D),
    summary path and memo (e.g. 01. 논문 작성/literature_matrix/WM_참고문헌_분류.md)
  - vault *_요약.md files under 02. reference/
  - optional manuscript docx: used to pull the sentences that cite each reference

Usage:
  python build_matrix.py                # default paths below
  python build_matrix.py --cls X.md --docx Y.docx --out Z.xlsx
"""
import argparse
import html
import re
import zipfile
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path("/mnt/c/Users/user/Documents/00.seohyun/Doctor/0. 졸업논문 준비")
REF_ROOT = ROOT / "02. reference"
MATRIX_DIR = ROOT / "01. 논문 작성" / "literature_matrix"
DEFAULT_CLS = MATRIX_DIR / "WM_참고문헌_분류.md"
DEFAULT_DOCX = ROOT / "01. 논문 작성" / "01. 투고 논문 작성(WM)" / "submission" / "Meaning_submission.docx"
DEFAULT_OUT = MATRIX_DIR / "literature_matrix.xlsx"

TAB_ORDER = ["WM", "MT", "EE", "THEORY", "COR", "JDR", "RECOVERY", "PRACTICE", "MEASURE", "METHOD"]
# Theory tabs built from a principle-table md (one row per tenet/proposition), not from the classification md
THEORY_SRCS = {"COR": MATRIX_DIR / "COR_Hobfoll2018_원리.md", "JDR": MATRIX_DIR / "JDR_Bakker2023_원리.md"}
CELL_MAX = 32000  # Excel cell limit is 32767

STANDARD_COLS = [
    ("유형", 6), ("#", 5), ("author/year", 28), ("title", 40), ("journal", 22),
    ("research context_study area", 40), ("objectives", 40), ("methodology", 45),
    ("key variables_parameters", 30), ("key findings", 60),
    ("research gap_future directions", 45), ("핵심 인용문 (원문, 쪽수)", 60),
    ("대조 여부", 10), ("인용 주의", 45), ("본 연구에서의 용도 (투고본 인용 문장)", 60),
    ("투고본 인용 섹션", 18), ("요약 파일", 40),
]
PROCEDURE_COLS = [
    ("유형", 6), ("#", 5), ("author/year", 28), ("title", 40),
    ("무엇을 근거로 인용했나 (투고본 인용 문장)", 60), ("권고·절차 핵심", 60),
    ("원문 문장 (쪽수)", 60), ("대조 여부", 10), ("인용 주의", 45),
    ("투고본 인용 섹션", 18), ("요약 파일", 40),
]
THEORY_COLS = [
    ("이론 / 원리", 28), ("원전", 30), ("원 주장 (원문, 쪽수)", 60), ("대조 여부", 10),
    ("원래 적용 범위", 35), ("본 연구 연결 경로", 30), ("연결 방식", 14),
    ("연결의 거리와 주의", 45), ("이 연결을 쓴 선행 실증", 40),
    ("투고본 인용 문장", 60), ("인용 주의", 45), ("요약 파일", 40),
]
TODO = "작성 필요"


# ---------- classification md ----------
def parse_classification(path):
    rows, tab = [], None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        m = re.match(r"^## (\w+)\s*$", line)
        if m:
            tab = m.group(1)
            continue
        if tab and re.match(r"^\| [ABCD] \|", line):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            typ, num, ref, sec, summ, memo = (cells + [""] * 6)[:6]
            rows.append(dict(tab=tab, type=typ, num=num, ref=ref, sections=sec,
                             summary=summ, memo=memo))
    return rows


# ---------- summary md ----------
def read_summary(rel):
    """Return parsed summary dict, or None when there is no usable file."""
    if not rel or rel.startswith("요약 없음"):
        return None
    rel = re.sub(r"\s*\(요약 생성 실패\)\s*$", "", rel)
    p = REF_ROOT / rel
    if not p.exists():
        return {"missing": str(rel)}
    text = p.read_text(encoding="utf-8", errors="ignore")
    fm = {}
    m = re.match(r"^---\n(.*?)\n---", text, re.S)
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            fm[k.strip()] = v.strip().strip('"')
    # A section runs until the next heading of the same or higher level,
    # so "## 📎 ..." keeps its "### ..." subsections.
    heads = [(m.start(), m.end(), len(m.group(1)), m.group(2).strip())
             for m in re.finditer(r"^(#{2,4}) (.+)$", text, flags=re.M)]
    secs = {}
    for i, (_, end, lvl, name) in enumerate(heads):
        stop = next((h[0] for h in heads[i + 1:] if h[2] <= lvl), len(text))
        secs.setdefault(name, text[end:stop].strip())

    def sec(*keys):
        for name, body in secs.items():
            if any(k in name for k in keys):
                return body
        return ""

    failed = "요약 생성 실패" in text
    gap_file = p.with_name(p.name.replace("_요약.md", "_갭분석.md"))
    return dict(
        fm=fm, failed=failed, path=rel,
        oneline=sec("한줄 요약"),
        method=sec("연구 방법"),
        findings=sec("핵심 주장 (English)"),
        quotes=sec("인용 가능한 문장"),
        verified=sec("원문 대조 인용"),
        caution=sec("원문 대조 메모"),
        gap=gap_file.read_text(encoding="utf-8", errors="ignore") if gap_file.exists() else "",
    )


def tags_as_variables(fm):
    tags = re.findall(r"[\w\-]+", fm.get("tags", ""))
    return ", ".join(t for t in tags if t not in {"literature", "paper"})


SAMPLE_PAT = re.compile(r"\d+\s*(명|편|개|organizations|participants|employees|nurses)|N\s*=|n\s*=|표본|대상|sample", re.I)


def split_method(method):
    """Heuristic split of the method section into sample/context vs procedure."""
    sents = re.split(r"(?<=[.다])\s+", method)
    ctx = [s for s in sents if SAMPLE_PAT.search(s)]
    rest = [s for s in sents if s not in ctx]
    return " ".join(ctx), " ".join(rest) or method


# ---------- manuscript citing sentences ----------
def manuscript_sentences(docx):
    if not docx or not Path(docx).exists():
        return [], []
    xml = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8")
    paras = [html.unescape(re.sub(r"<[^>]+>", "", p)).strip()
             for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S)]
    paras = [p for p in paras if p]
    cut = max(k for k, p in enumerate(paras) if p.lower().startswith("references"))
    return paras[:cut], paras[cut + 1:]


def citing_sentences(ref, body, all_refs):
    m = re.match(r"([^,(]+?),", ref)
    if not m:
        return []
    sur = m.group(1).strip()
    yr = re.search(r"\((\d{4}[a-z]?|in press)", ref)
    if not yr:
        return []
    yr = yr.group(1)
    # second author, used when several references share first author + year
    authors = re.findall(r"([A-Z][\w\-’'é]+), [A-Z]\.", ref.split("(")[0])
    second = authors[1] if len(authors) > 1 else None
    twins = [r for r in all_refs if r.startswith(sur + ",") and f"({yr}" in r]
    out = []
    for p in body:
        for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", p):
            if sur in s and yr in s and (len(twins) < 2 or (second and second in s)):
                out.append(s.strip())
    return out


# ---------- rows ----------
def clip(x):
    x = x or ""
    return x if len(x) <= CELL_MAX else x[:CELL_MAX] + " …(잘림)"


def author_year(r, s):
    if s and s.get("fm"):
        return f"{s['fm'].get('author', '')} ({s['fm'].get('year', '')})"
    return r["ref"].split(")")[0] + ")"


def quote_cols(s):
    if s and s.get("verified"):
        return s["verified"], "✅ 대조"
    if s and s.get("quotes"):
        return s["quotes"], "미대조"
    return "요약에 없음", "-"


def caution_col(r, s):
    parts = []
    if s is None:
        parts.append("요약 없음")
    elif s.get("missing"):
        parts.append(f"요약 파일 경로 없음: {s['missing']}")
    elif s.get("failed"):
        parts.append("요약 생성 실패: 재생성 필요")
    if s and s.get("caution"):
        parts.append(s["caution"])
    elif s and not s.get("verified"):
        parts.append("원문 미대조")
    if r["memo"]:
        parts.append("[분류 메모] " + r["memo"])
    return "\n".join(parts)


def usage_col(r, cites):
    if cites:
        return "\n".join(f"· {c}" for c in cites[:3]) + (f"\n(외 {len(cites) - 3}건)" if len(cites) > 3 else "")
    return "투고본 미인용" if r["num"].startswith("X") else "본문 인용 문장 못 찾음(표·각주 확인)"


def standard_row(r, s, cites):
    ok = s and not s.get("missing") and not s.get("failed")
    ctx, meth = split_method(s["method"]) if ok else ("", "")
    if r["type"] == "A":
        gap = (s or {}).get("gap") or "갭분석 없음"
    else:
        gap = f"해당 없음 ({r['type']} 유형)"
    q, qstate = quote_cols(s if ok else None)
    return [
        r["type"], r["num"], author_year(r, s if ok else None),
        (s["fm"].get("title") if ok else ""), (s["fm"].get("journal") if ok else ""),
        ctx or ("요약에 없음" if ok else ""), (s["oneline"] if ok else ""), meth if ok else "",
        (tags_as_variables(s["fm"]) + " (태그 기반, 검토 필요)") if ok else "",
        (s["findings"] if ok else ""), gap, q, qstate, caution_col(r, s),
        usage_col(r, cites), r["sections"], r["summary"],
    ]


def procedure_row(r, s, cites):
    ok = s and not s.get("missing") and not s.get("failed")
    q, qstate = quote_cols(s if ok else None)
    return [
        r["type"], r["num"], author_year(r, s if ok else None),
        (s["fm"].get("title") if ok else r["ref"]), usage_col(r, cites),
        (s["findings"] if ok else "요약 없음 (인용 목적만 기록)"), q, qstate,
        caution_col(r, s), r["sections"], r["summary"],
    ]


def theory_rows(rows, summaries, cites_of):
    out = []
    for r in rows:
        m = re.search(r"THEORY 원리행: ([^;|]+)", r["memo"])
        if not m:
            continue
        theory, _, principles = m.group(1).partition(":")
        s = summaries[r["num"]]
        ok = s and not s.get("missing") and not s.get("failed")
        q, qstate = quote_cols(s if ok else None)
        if not ok:
            q = caution_col(r, s)
        names = [p.strip() for p in re.split(r",|，", principles) if p.strip()] or [""]
        for pr in names:
            label = f"{theory.strip()}: {pr}" if pr else theory.strip()
            out.append([
                label, author_year(r, s if ok else None), q, qstate,
                TODO, TODO, TODO, TODO, TODO,
                usage_col(r, cites_of[r["num"]]), caution_col(r, s), r["summary"],
            ])
    return out



def cor_rows(path):
    """Read the principle table of the COR source md (one row per tenet/principle/corollary)."""
    if not Path(path).exists():
        return [], []
    text = Path(path).read_text(encoding="utf-8")
    sec = text.split("## 원리 표", 1)[-1].split("\n## ", 1)[0]
    lines = [l for l in sec.splitlines() if l.startswith("| ")]
    if not lines:
        return [], []
    head = [c.strip() for c in lines[0].strip().strip("|").split(" | ")]
    rows = [[c.strip() for c in l.strip().strip("|").split(" | ")] for l in lines[1:] if not l.startswith("|---")]
    return head, rows


# ---------- excel ----------
HEAD_FILL = PatternFill("solid", fgColor="DDE6F0")


def write_sheet(wb, name, cols, data):
    ws = wb.create_sheet(name)
    ws.append([c for c, _ in cols])
    for row in data:
        ws.append([clip(str(v)) if v is not None else "" for v in row])
    for i, (_, w) in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
        ws.cell(1, i).font = Font(bold=True)
        ws.cell(1, i).fill = HEAD_FILL
    for row in ws.iter_rows():
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "C2" if name != "THEORY" else "B2"
    ws.auto_filter.ref = ws.dimensions
    return ws


GUIDE = [
    ["항목", "설명"],
    ["원천", "분류 md(WM_참고문헌_분류.md) + 각 *_요약.md. 이 엑셀은 스크립트로 재생성하는 파생물이다. 고칠 내용은 md에서 고친다."],
    ["재생성", "python research-agents/scripts/build_matrix.py"],
    ["유형 A", "논증·공백 근거. gap 열까지 채운다(같은 폴더의 _갭분석.md)."],
    ["유형 B", "결과 근거. gap 열은 '해당 없음'."],
    ["유형 C", "방법·측정 절차 근거. METHOD·MEASURE 탭에서 '무엇을 근거로 인용했나' 중심."],
    ["유형 D", "도구·기타(소프트웨어, AI 등)."],
    ["대조 여부", "✅ 대조 = 요약 md에 '원문 대조 인용' 섹션이 있음. 미대조 = '인용 가능한 문장'만 있음. 미대조 문장을 직접 인용하면 쪽수 확인 필요."],
    ["자동 추출 한계", "research context는 연구 방법 섹션에서 표본 관련 문장을 휴리스틱으로 뽑은 것이고, key variables는 태그 기반이다. 검토 필요."],
    ["COR 탭", "COR 이론의 기본 전제·원리·중간 개념·따름정리를 Hobfoll et al. (2018) 원문 기준으로 한 행씩 정리. 원천은 literature_matrix/COR_Hobfoll2018_원리.md. 원문 문장은 모두 PDF와 대조함."],
    ["JDR 탭", "JD-R 이론의 핵심 개념·9개 명제·확장(사람×상황, 만성 ill-being 조절 등)을 Bakker, Demerouti, & Sanz-Vergel (2023) 원문 기준으로 한 행씩 정리. 원천은 literature_matrix/JDR_Bakker2023_원리.md."],
    ["THEORY 탭", "행 단위 = 원리. 원래 적용 범위·연결 경로·연결 방식·거리·선행 실증은 직접 작성한다(이론 끼워맞추기 방지)."],
    ["#", "투고본 참고문헌 순번. X로 시작하면 박사논문에서 추가한 문헌."],
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cls", default=str(DEFAULT_CLS))
    ap.add_argument("--docx", default=str(DEFAULT_DOCX))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    a = ap.parse_args()

    rows = parse_classification(a.cls)
    body, refs_full = manuscript_sentences(a.docx)
    summaries, cites_of = {}, {}
    for r in rows:
        summaries[r["num"]] = read_summary(r["summary"])
        full = next((f for f in refs_full if f.startswith(r["ref"][:60])), r["ref"])
        cites_of[r["num"]] = citing_sentences(full, body, refs_full)

    wb = Workbook()
    wb.remove(wb.active)
    for tab in TAB_ORDER:
        trs = [r for r in rows if r["tab"] == tab]
        if tab == "THEORY":
            write_sheet(wb, tab, THEORY_COLS, theory_rows(rows, summaries, cites_of))
        elif tab in THEORY_SRCS:
            head, crow = cor_rows(THEORY_SRCS[tab])
            if head:
                widths = {"원문 (쪽수)": 70, "한국어 정리": 45, "연결의 거리와 주의": 55, "다른 요소와의 관계": 40}
                write_sheet(wb, tab, [(h, widths.get(h, 22)) for h in head], crow)
        elif tab in ("METHOD", "MEASURE"):
            write_sheet(wb, tab, PROCEDURE_COLS,
                        [procedure_row(r, summaries[r["num"]], cites_of[r["num"]]) for r in trs])
        else:
            write_sheet(wb, tab, STANDARD_COLS,
                        [standard_row(r, summaries[r["num"]], cites_of[r["num"]]) for r in trs])
    for tab in sorted({r["tab"] for r in rows} - set(TAB_ORDER)):  # new tabs added later
        trs = [r for r in rows if r["tab"] == tab]
        write_sheet(wb, tab, STANDARD_COLS,
                    [standard_row(r, summaries[r["num"]], cites_of[r["num"]]) for r in trs])
    g = wb.create_sheet("GUIDE")
    for line in GUIDE:
        g.append(line)
    g.column_dimensions["A"].width, g.column_dimensions["B"].width = 16, 110
    g["A1"].font = g["B1"].font = Font(bold=True)

    wb.save(a.out)
    n_missing = sum(1 for r in rows if summaries[r["num"]] is None)
    n_failed = sum(1 for r in rows if summaries[r["num"]] and summaries[r["num"]].get("failed"))
    n_badpath = sum(1 for r in rows if summaries[r["num"]] and summaries[r["num"]].get("missing"))
    n_nocite = sum(1 for r in rows if not cites_of[r["num"]] and not r["num"].startswith("X"))
    print(f"saved: {a.out}")
    print(f"rows: {len(rows)} | 요약 없음 {n_missing} | 생성 실패 {n_failed} | 경로 오류 {n_badpath} | 인용문장 못 찾음 {n_nocite}")
    for ws in wb.worksheets:
        print(f"  {ws.title}: {ws.max_row - 1}")


if __name__ == "__main__":
    main()
