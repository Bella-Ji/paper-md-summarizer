"""Collect core gaps from *_갭분석.md files into one review file.

Gap files are found the same way build_matrix.py finds them: the summary path
in the classification md with "_요약.md" replaced by "_갭분석.md".

Usage:
  python aggregate_gaps.py                      # A-type rows of the default classification md
  python aggregate_gaps.py --types A B          # include other citation types
"""
import argparse
import re
from collections import Counter, defaultdict
from pathlib import Path

from build_matrix import DEFAULT_CLS, MATRIX_DIR, REF_ROOT, parse_classification

GAP_HEAD = re.compile(r"^### 핵심 갭 (\d+)\s*[—-]\s*(.+?)\s*\[(.+?)\]\s*$", re.M)


def parse_gap_file(path):
    text = path.read_text(encoding="utf-8", errors="ignore").replace("\r", "")
    section = re.search(r"## 🔓 열린 갭.*?\n(.*?)(?=\n## )", text, re.S)
    if not section:
        return []
    body = section.group(1)
    heads = list(GAP_HEAD.finditer(body))
    gaps = []
    for i, m in enumerate(heads):
        block = body[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(body)]
        ko = re.search(r"\*\*KO\*\*:\s*(.+)", block)
        quote = re.search(r"\*\*원문\*\*:\s*>?\s*(.+)", block)
        gaps.append(dict(no=int(m.group(1)), gtype=m.group(2).strip(), model=m.group(3).strip(),
                         ko=ko.group(1).strip() if ko else "",
                         quote=quote.group(1).strip().strip('"') if quote else ""))
    return gaps


def short_name(ref, num=None):
    m = re.match(r"(.+?)\((\d{4}[a-z]?|in press)\)", ref)
    if not m:
        return ref[:40]
    names = re.findall(r"([A-Z][\w'\-éüöä]+(?: [A-Z][\w'\-éüöä]+)*), (?:[A-Z]\.[ -]?)+", m.group(1))
    if not names:
        names = [m.group(1).split(",")[0].strip()]
    if len(names) == 1:
        s = names[0]
    elif len(names) == 2:
        s = f"{names[0]} & {names[1]}"
    else:
        s = f"{names[0]} et al."
    s = f"{s} ({m.group(2)})"
    return f"{s} [#{num}]" if num else s


def cell(s, n=None):
    s = (s or "").replace("|", "/").replace("\n", " ")
    return s if n is None or len(s) <= n else s[:n] + "…"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cls", default=str(DEFAULT_CLS))
    ap.add_argument("--types", nargs="+", default=["A"])
    ap.add_argument("--out", default=str(MATRIX_DIR / "WM_갭모음.md"))
    a = ap.parse_args()

    rows = [r for r in parse_classification(a.cls) if r["type"] in a.types]
    seen, papers, missing = set(), [], []
    for r in rows:
        if r["summary"].startswith("요약 없음"):
            continue
        rel = re.sub(r"\s*\(요약 생성 실패\)\s*$", "", r["summary"])
        gap = REF_ROOT / rel.replace("_요약.md", "_갭분석.md")
        if gap in seen:
            continue
        seen.add(gap)
        if not gap.exists():
            missing.append(short_name(r["ref"]))
            continue
        papers.append((r, gap, parse_gap_file(gap)))

    all_gaps = [(r, g) for r, _, gs in papers for g in gs]
    by_type = defaultdict(list)
    for r, g in all_gaps:
        by_type[g["gtype"]].append((r, g))
    tcount = Counter(g["gtype"] for _, g in all_gaps)
    mcount = Counter(g["model"] for _, g in all_gaps)

    L = ["# WM 투고본 문헌 핵심 갭 모음", "",
         f"- 생성: `research-agents/scripts/aggregate_gaps.py` (유형 {', '.join(a.types)}). 원천은 각 문헌 폴더의 `*_갭분석.md`이며, 이 파일은 다시 생성할 수 있는 모음본이다. 고칠 내용은 각 갭분석 파일에서 고친다.",
         "- 갭 유형·모형 분류는 gap-explorer가 붙인 것이다. 7종에 깔끔히 맞지 않아 가장 가까운 유형으로 분류한 항목이 많으므로 \"재분류\" 열에 검토 결과를 적는다.",
         "- \"본 연구 관련\" 열: 박사논문(일 단위 부당대우 → 정서적 소진 → 다음 날 일의 의미감, 직무 소진 조절)이 메우는 갭이면 ✓, 한계·향후 연구로 넘길 갭이면 △.",
         "",
         f"문헌 {len(papers)}편, 핵심 갭 {len(all_gaps)}개" + (f" / 갭분석 파일 없음: {', '.join(missing)}" if missing else ""),
         "",
         "| 갭 유형 | 개수 |", "|---|---|"] + [f"| {t} | {c} |" for t, c in tcount.most_common()] + [
         "", "| 필요 모형 | 개수 |", "|---|---|"] + [f"| {m} | {c} |" for m, c in mcount.most_common()] + [""]

    L += ["## 1. 갭 유형별", ""]
    for t, _ in tcount.most_common():
        L += [f"### {t} ({len(by_type[t])})", "",
              "| 문헌 | 갭 | 모형 | 내용 (KO) | 원문 (앞부분) | 본 연구 관련 | 재분류 |",
              "|---|---|---|---|---|---|---|"]
        for r, g in sorted(by_type[t], key=lambda x: (short_name(x[0]["ref"]), x[1]["no"])):
            L.append(f"| {cell(short_name(r['ref'], r['num']))} | {g['no']} | {cell(g['model'])} | {cell(g['ko'])} | {cell(g['quote'], 160)} |  |  |")
        L.append("")

    L += ["## 2. 문헌별 개수", "", "| 탭 | # | 문헌 | 핵심 갭 수 | 갭분석 파일 |", "|---|---|---|---|---|"]
    for r, gap, gs in sorted(papers, key=lambda x: (x[0]["tab"], short_name(x[0]["ref"]))):
        L.append(f"| {r['tab']} | {r['num']} | {cell(short_name(r['ref']))} | {len(gs)} | {cell(str(gap.relative_to(REF_ROOT)))} |")
    L.append("")

    Path(a.out).write_text("\n".join(L), encoding="utf-8")
    print(f"saved: {a.out}")
    print(f"papers {len(papers)}, gaps {len(all_gaps)}, zero-gap papers {[short_name(r['ref']) for r,_,gs in papers if not gs]}, missing {missing}")


if __name__ == "__main__":
    main()
