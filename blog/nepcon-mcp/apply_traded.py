"""
차트 판독 결과(그날 실제 매매한 종목)를 아카이브에 반영한다.

- 샤드 결과(shard_*.result.json)를 병합·정규화 → traded_stocks.json
- 각 글 HTML: <meta name="traded"> 갱신 + 제목 아래 종목 배지 삽입
  (구버전 태깅 방식의 <meta name="stocks">/<div class="tags">는 제거)
- 마지막에 목록 페이지(index.html) 재생성

사용법:
    /usr/bin/python3 apply_traded.py --shards <작업폴더> --root docs/nepcon   # 병합 후 반영
    /usr/bin/python3 apply_traded.py --root docs/nepcon                      # 기존 JSON으로 반영만
"""

from __future__ import annotations
import argparse, html, json, re, sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive_channel import build_index  # noqa: E402

HERE = Path(__file__).resolve().parent
STORE = HERE / "traded_stocks.json"

FUT_SUFFIX = re.compile(r"\s*(F\s*\d{6}|선물\s*\d*|\(선물\))\s*$")


def norm_name(name: str) -> str:
    name = re.sub(r"\s+", " ", (name or "").strip())
    name = FUT_SUFFIX.sub("", name).strip()
    return name


def norm_code(code) -> str:
    code = str(code or "").strip().upper()
    m = re.search(r"\d{6}", code)
    return m.group(0) if m else ""


def merge_shards(work: Path) -> dict:
    """샤드 결과 병합 + 종목코드 기준 종목명 통일"""
    raw = []
    for f in sorted(work.glob("shard_*.result.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        raw.extend(data)
        print(f"  {f.name}: 글 {len(data)}개", file=sys.stderr)

    # 코드 → 가장 흔한 표기를 대표 종목명으로
    by_code = defaultdict(Counter)
    for post in raw:
        for t in post.get("traded", []):
            c, n = norm_code(t.get("code")), norm_name(t.get("name"))
            if c and n:
                by_code[c][n] += 1
    canon = {c: names.most_common(1)[0][0] for c, names in by_code.items()}

    posts = {}
    for post in raw:
        seen = {}
        for t in post.get("traded", []):
            code = norm_code(t.get("code"))
            name = canon.get(code) or norm_name(t.get("name"))
            if not name:
                continue
            cur = seen.setdefault(name, {"name": name, "code": code,
                                         "markers": "", "futures": bool(t.get("futures"))})
            marks = set(cur["markers"]) | set(str(t.get("markers") or ""))
            cur["markers"] = "".join(m for m in "BS" if m in marks)
            if not cur["code"] and code:
                cur["code"] = code
            cur["futures"] = cur["futures"] or bool(t.get("futures"))
        posts[post["post"]] = {"traded": list(seen.values()),
                               "unclear": post.get("unclear", [])}
    return posts


BADGE_CSS = ('  .stk { display: inline-block; background: #eef2f6; color: #334155;\n'
             '         border: 1px solid #dbe3ea; border-radius: 4px; padding: 1px 8px;\n'
             '         margin: 2px 4px 2px 0; font-size: .82rem; }\n')


def update_post(path: Path, names: list[str]) -> bool:
    doc = path.read_text(encoding="utf-8")
    orig = doc
    attr = html.escape(",".join(names))

    # 1) 메타: stocks(구버전) 제거 → traded
    doc = re.sub(r'<meta name="stocks" content="[^"]*">\n?', "", doc)
    if re.search(r'<meta name="traded"', doc):
        doc = re.sub(r'<meta name="traded" content="[^"]*">',
                     f'<meta name="traded" content="{attr}">', doc)
    else:
        doc = doc.replace(
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<meta name="traded" content="{attr}">', 1)

    # 2) CSS: 배지 스타일 보강
    if ".stk {" not in doc:
        doc = re.sub(r'(  \.date \{[^}]*\}\n)', r"\1" + BADGE_CSS, doc, count=1)

    # 3) 구버전 태그칩 제거 + 배지 삽입
    doc = re.sub(r'<div class="tags".*?</div>\n?', "", doc, flags=re.S)
    badges = "".join(f'<span class="stk">{html.escape(n)}</span>' for n in names)
    block = f'<div class="stks">{badges}</div>\n' if names else ""
    if re.search(r'<div class="stks">', doc):
        doc = re.sub(r'<div class="stks">.*?</div>\n?', block, doc, count=1, flags=re.S)
    elif block:
        doc = re.sub(r'(<p class="date">.*?</p>\n)', r"\1" + block, doc, count=1, flags=re.S)

    if doc != orig:
        path.write_text(doc, encoding="utf-8")
        return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="docs/nepcon")
    ap.add_argument("--shards", help="샤드 결과가 있는 작업 폴더(주면 병합부터 수행)")
    args = ap.parse_args()

    if args.shards:
        posts = merge_shards(Path(args.shards))
        STORE.write_text(json.dumps(posts, ensure_ascii=False, indent=1, sort_keys=True),
                         encoding="utf-8")
        print(f"판독 결과 저장: {STORE} (글 {len(posts)}개)", file=sys.stderr)
    else:
        posts = json.loads(STORE.read_text(encoding="utf-8"))

    root = Path(args.root)
    changed = missing = 0
    freq = Counter()
    for author_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        if not (author_dir / "html").is_dir():
            continue
        for f in sorted((author_dir / "html").glob("*.html")):
            key = f"{author_dir.name}/html/{f.name}"
            rec = posts.get(key)
            if rec is None:
                missing += 1
                print(f"  [판독 결과 없음] {key}", file=sys.stderr)
            names = [t["name"] for t in (rec or {}).get("traded", [])]
            freq.update(names)
            changed += update_post(f, names)

    print(f"글 HTML 갱신: {changed}개 / 판독 결과 없는 글 {missing}개", file=sys.stderr)
    print("종목 빈도 상위 15: " + ", ".join(f"{k}({v})" for k, v in freq.most_common(15)),
          file=sys.stderr)
    build_index(root)


if __name__ == "__main__":
    main()
