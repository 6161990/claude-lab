"""
아카이브된 매매일지 HTML에서 차트 스크린샷을 추출한다.

- 각 글 HTML의 인라인 base64 이미지를 파일로 풀어 작업 폴더에 저장
- 차트급(가로>=650, 세로>=200) + 실현손익 스트립(가로>=600, 세로>=15)만 남김
- manifest.json(전체) / shard_N.json(분할) 생성 → 차트 판독 단계 입력으로 사용

사용법:
    /usr/bin/python3 extract_charts.py --root docs/nepcon --work <작업폴더> --shards 6
"""

from __future__ import annotations
import argparse, base64, io, json, re, shutil
from pathlib import Path

from PIL import Image

IMG_RE = re.compile(r'src="data:image/([a-z]+);base64,([^"]+)"')

# 차트창(종목명 + B/S 마커) / 실현손익창(종목명 확인 보조)
def is_chart(w: int, h: int) -> bool:
    return w >= 650 and h >= 200


def is_strip(w: int, h: int) -> bool:
    return w >= 600 and 15 <= h < 200


def slug(name: str) -> str:
    """파일명을 작업 폴더용으로 단순화 (충돌 방지를 위해 인덱스는 호출부에서 부여)"""
    s = re.sub(r'[^0-9A-Za-z가-힣]+', '_', name).strip('_')
    return s[:60] or 'post'


def meta(doc: str, pattern: str) -> str:
    m = re.search(pattern, doc, re.S)
    return m.group(1).strip() if m else ""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="docs/nepcon")
    ap.add_argument("--work", required=True, help="이미지/매니페스트를 쓸 작업 폴더")
    ap.add_argument("--shards", type=int, default=6)
    ap.add_argument("--clean", action="store_true", help="작업 폴더를 지우고 새로 추출")
    args = ap.parse_args()

    root = Path(args.root)
    work = Path(args.work)
    if args.clean and work.exists():
        shutil.rmtree(work)
    (work / "images").mkdir(parents=True, exist_ok=True)

    posts = []
    n_img = n_kept = 0
    for author_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        html_dir = author_dir / "html"
        if not html_dir.is_dir():
            continue
        for idx, f in enumerate(sorted(html_dir.glob("*.html"))):
            doc = f.read_text(encoding="utf-8", errors="ignore")
            title = meta(doc, r"<h1>(.*?)</h1>")
            date = meta(doc, r'<p class="date">(.*?)</p>')
            out_dir = work / "images" / author_dir.name / f"{idx:03d}_{slug(f.stem)}"
            images = []
            for i, m in enumerate(IMG_RE.finditer(doc)):
                n_img += 1
                try:
                    raw = base64.b64decode(m.group(2))
                    im = Image.open(io.BytesIO(raw))
                    w, h = im.size
                except Exception:
                    continue
                chart, strip = is_chart(w, h), is_strip(w, h)
                if not (chart or strip):
                    continue
                out_dir.mkdir(parents=True, exist_ok=True)
                p = out_dir / f"{i:02d}.{m.group(1)}"
                p.write_bytes(raw)
                images.append({"file": str(p), "size": [w, h],
                               "kind": "chart" if chart else "strip"})
                n_kept += 1
            posts.append({
                "post": f"{author_dir.name}/html/{f.name}",
                "author": author_dir.name,
                "title": title,
                "date": date,
                "images": images,
            })

    (work / "manifest.json").write_text(
        json.dumps(posts, ensure_ascii=False, indent=1), encoding="utf-8")

    # 샤드: 작성자가 섞이도록 라운드로빈 (이미지 수 균형)
    for s in range(args.shards):
        shard = [p for i, p in enumerate(posts) if i % args.shards == s]
        (work / f"shard_{s}.json").write_text(
            json.dumps(shard, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"shard_{s}.json: 글 {len(shard)}개 / 이미지 {sum(len(p['images']) for p in shard)}장")

    print(f"글 {len(posts)}개, 이미지 {n_img}장 중 {n_kept}장 추출 → {work}")


if __name__ == "__main__":
    main()
