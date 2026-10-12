"""
quote_check.py — 요약의 인용문(excerpts)을 PDF 원문과 자동 대조

모델이 뽑은 인용문을 그대로 믿지 않고, 정규화(합자·소프트 하이픈·줄바꿈 하이픈·
곡선 따옴표·대시·공백) 후 원문 부분문자열인지 검사한다. 일치하면 PDF 쪽 번호를,
불일치하면 경고 표시를 붙인다. 모델 호출이 없으므로 비용이 들지 않는다.

쪽 번호는 PDF 쪽(1부터)이며 학술지 인쇄 쪽수와 다를 수 있다.
"""

import re

_LIG = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "­": ""}
_PREFIX_LEN = 60  # 전체 불일치 시 앞부분 일치 여부를 볼 길이


def _norm(s: str) -> str:
    for a, b in _LIG.items():
        s = s.replace(a, b)
    s = (s.replace("’", "'").replace("‘", "'")
           .replace("“", '"').replace("”", '"')
           .replace("–", "-").replace("—", "-"))
    return re.sub(r"\s+", " ", s).strip().lower()  # 문장 중간에서 시작한 인용의 첫 글자 대문자화 허용


def _page_variants(raw: str) -> tuple:
    """줄바꿈 하이픈 처리 방식이 다른 세 가지 정규화본."""
    raw = raw.replace("­\n", "").replace("­", "")
    return (_norm(raw),
            _norm(re.sub(r"-\n\s*", "", raw)),
            _norm(re.sub(r"-\n\s*", "-", raw)))


def _find_page(q: str, pages: list) -> int | None:
    for i, variants in enumerate(pages, 1):
        if any(q in v for v in variants):
            return i
    # 쪽 넘김에 걸친 인용: 이웃한 두 쪽을 이어서 검사
    for i in range(len(pages) - 1):
        for a, b in zip(pages[i], pages[i + 1]):
            if q in f"{a} {b}":
                return i + 1
    return None


def check_excerpts(excerpts: list, page_texts: list) -> list:
    """각 인용문을 {text, page, status} 딕셔너리로 반환.

    status: "ok"(전체 일치) / "prefix"(앞부분만 일치) / "miss"(불일치)
    """
    pages = [_page_variants(t) for t in page_texts]
    results = []
    for item in excerpts or []:
        text = str(item).strip().strip('"').strip()
        if not text:
            continue
        q = _norm(text)
        page = _find_page(q, pages)
        if page:
            results.append({"text": text, "page": page, "status": "ok"})
            continue
        page = _find_page(q[:_PREFIX_LEN], pages) if len(q) > _PREFIX_LEN else None
        results.append({"text": text, "page": page, "status": "prefix" if page else "miss"})
    return results


def format_note(r: dict) -> str:
    if r["status"] == "ok":
        return f"(PDF p. {r['page']}, 자동 대조 일치)"
    if r["status"] == "prefix":
        return f"⚠️ 앞부분만 원문과 일치(PDF p. {r['page']}). 뒷부분이 바뀌었거나 이어 붙였을 수 있음(쪽 넘김 머리글 때문일 수도 있음). 원문 확인 후 사용"
    return "⚠️ 원문에서 찾지 못함(자동 대조). 의역·합성 가능성. 원문 확인 전 인용 금지"
