# /summarize-pdf

PDF 논문을 요약하여 `{stem}_요약.md`를 PDF와 같은 폴더에 생성한다.
요약 엔진은 Python 요약기(`agents/pdf_summarizer/`) 하나뿐이다. 이 커맨드는 그것을 호출만 한다.
(2026-10-12 통일: 같은 기능이 Claude Code 에이전트와 Python 두 곳에 있어 한쪽만 고쳐지는 문제를 막기 위함.
`.claude/agents/pdf-summarizer.md`는 사용 중지.)

## 사용법

```
/summarize-pdf [경로]     # 단일 PDF 처리
/summarize-pdf --batch    # 대상 폴더 전체 미처리 PDF 순회
```

## 동작

research-agents 폴더에서 Bash로 실행한다. 요약은 Python 쪽에서 Claude API로 만든다(.env의 API 키 사용).

- 단일: `python3 run.py pdf --single "[경로]"`
- 배치: `python3 run.py pdf --batch`
- 폴더 감시(새 PDF 자동 요약)는 사용자가 터미널에서 직접 `python3 run.py pdf --watch`로 띄운다.

같은 폴더에 `{stem}_요약.md`가 이미 있으면 Python 쪽에서 건너뛴다. 다시 만들려면 기존 파일을 먼저 옮기거나 지운다(사용자 확인 후).

## 실행 후 보고

1. 생성된 `_요약.md` 경로
2. 콘솔의 "🔎 인용 대조: N건 중 M건 일치" 줄
3. 요약 파일의 📎 인용 중 ⚠️ 표시가 붙은 항목 목록(원문 대조 필요)

요약 내용은 해석 보조이며, 인용·설계·결과를 논문에 쓸 때는 원문 PDF로 확인한다.

## 요약기 동작 (2026-10-12 기준)

- 입력: PDF 50쪽까지 추출, 참고문헌 목록을 잘라낸 본문 전체(상한 20만 자). 70쪽 이상은 학위논문·단행본으로 보고 서지만 채움.
- 인용문은 저장 전 `quote_check.py`가 원문과 자동 대조하고 PDF 쪽 번호를 붙인다.
