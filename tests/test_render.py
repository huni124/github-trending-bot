from trendbot import render

PICK = {
    "name": "o/r",
    "url": "https://github.com/o/r",
    "language": "Python",
    "stars_today": 1234,
    "summary": "문서를 만든다. <script> & 링크도 그대로 글로 보인다.",
}
DIGEST = {
    "today": "2026-12-08",
    "picks": [PICK, {**PICK, "name": "a/b", "url": "https://github.com/a/b", "language": "", "stars_today": 9}],
}


def test_title_has_korean_date():
    assert render.title("2026-12-08") == "🔥 오늘 뜨는 GitHub 저장소 · 12월 8일(화)"
    assert render.title("2026-12-14") == "🔥 오늘 뜨는 GitHub 저장소 · 12월 14일(월)"


def test_item_text_escapes_summary_and_builds_link():
    text = render.item_text(1, PICK)
    assert text.splitlines()[0] == "1. *<https://github.com/o/r|o/r>* ⭐ 오늘 +1,234 · Python"
    assert "&lt;script&gt; &amp; 링크" in text and "<script>" not in text


def test_item_without_language():
    assert render.item_text(2, DIGEST["picks"][1]).splitlines()[0] == "2. *<https://github.com/a/b|a/b>* ⭐ 오늘 +9"


def test_new_tool_shows_total_stars_and_age():
    pick = {**PICK, "source": "new", "stars_today": None, "stars_total": 2732, "age_days": 6, "language": "Go"}
    assert render.item_text(3, pick).splitlines()[0] == "3. *<https://github.com/o/r|o/r>* ⭐ 2,732 · 생긴 지 6일 · Go"


def test_blocks_header_items_dividers_footer():
    blocks = render.to_blocks(DIGEST)
    assert [b["type"] for b in blocks] == ["section", "section", "divider", "section", "context"]
    assert blocks[0]["text"]["text"] == "*🔥 오늘 뜨는 GitHub 저장소 · 12월 8일(화)*"
    assert blocks[1]["text"]["text"].startswith("1. ") and blocks[3]["text"]["text"].startswith("2. ")
    assert blocks[-1] == {"type": "context", "elements": [{"type": "mrkdwn", "text": render.FOOTER}]}
    assert render.FOOTER == "설치하기 전에 코드와 스크립트를 꼭 확인하세요."


def test_ten_picks_fit_slack_limits():
    picks = [{**PICK, "summary": "가" * 400} for _ in range(10)]
    blocks = render.to_blocks({"today": "2026-12-08", "picks": picks})
    assert len(blocks) == 21 and sum(b["type"] == "divider" for b in blocks) == 9  # 항목 사이마다
    assert len(blocks) <= 50 and all(len(b["text"]["text"]) <= 3000 for b in blocks if b["type"] == "section")
    assert len(render.render({"today": "2026-12-08", "picks": picks})) < 40_000


def test_one_pick_has_no_divider():
    blocks = render.to_blocks({"today": "2026-12-08", "picks": [PICK]})
    assert [b["type"] for b in blocks] == ["section", "section", "context"]


def test_text_matches_blocks():
    text = render.render(DIGEST)
    assert text.startswith("*🔥 오늘 뜨는 GitHub 저장소") and text.endswith(f"_{render.FOOTER}_")
    assert render.item_text(1, PICK) in text
