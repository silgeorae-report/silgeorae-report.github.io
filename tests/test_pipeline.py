import json
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from pipeline import analyze, collect, db, generate, qa, shorts, site
from pipeline.config import load_config
from pipeline.demo import make_trades
from pipeline.write import FakeWriter

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<response><header><resultCode>000</resultCode><resultMsg>OK</resultMsg></header>
<body><items>
<item><aptNm>테스트아파트</aptNm><dealAmount>  82,500</dealAmount><excluUseAr>84.97</excluUseAr>
<floor>12</floor><buildYear>2008</buildYear><dealYear>2026</dealYear><dealMonth>10</dealMonth>
<dealDay>3</dealDay><umdNm>역삼동</umdNm><jibun>123</jibun><aptSeq>11680-111</aptSeq>
<cdealType> </cdealType><dealingGbn>중개거래</dealingGbn></item>
<item><aptNm>취소아파트</aptNm><dealAmount>50,000</dealAmount><excluUseAr>59.9</excluUseAr>
<floor>3</floor><buildYear>1999</buildYear><dealYear>2026</dealYear><dealMonth>10</dealMonth>
<dealDay>5</dealDay><umdNm>역삼동</umdNm><jibun>9</jibun><cdealType>O</cdealType></item>
</items><numOfRows>10</numOfRows><pageNo>1</pageNo><totalCount>2</totalCount></body></response>"""


class CollectTest(unittest.TestCase):
    def test_parse(self):
        rows, total = collect.parse_items(SAMPLE_XML, "11680")
        self.assertEqual(total, 2)
        self.assertEqual(rows[0]["price"], 82500)
        self.assertEqual(rows[0]["deal_date"], "2026-10-03")
        self.assertEqual(rows[0]["canceled"], 0)
        self.assertEqual(rows[1]["canceled"], 1)

    def test_auth_error(self):
        xml = ("<OpenAPI_ServiceResponse><cmmMsgHeader><returnAuthMsg>SERVICE_KEY_IS_NOT_REGISTERED_ERROR"
               "</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>")
        with self.assertRaises(collect.CollectError):
            collect.parse_items(xml, "11680")

    def test_portal_down_stops_early(self):
        from unittest import mock
        from pipeline import run
        conn, cfg = db.connect(":memory:"), load_config()
        err = collect.CollectError("네트워크 오류: ConnectTimeout")
        s = {"errors": []}
        with mock.patch.object(collect, "fetch_month", side_effect=err) as get, self.assertRaises(RuntimeError):
            run.do_collect(conn, cfg, s)
        self.assertEqual(get.call_count, run.MAX_NET_FAILS)
        # 가끔 한 건씩 실패하는 날은 끝까지 모은다
        s = {"errors": []}
        with mock.patch.object(collect, "fetch_month", side_effect=lambda e, g, ym: (_ for _ in ()).throw(err)
                               if ym.endswith("1") else []) as get:
            run.do_collect(conn, cfg, s)
        self.assertGreater(get.call_count, 25)

    def test_recent_months(self):
        self.assertEqual(collect.recent_months(3, date(2026, 2, 10)), ["202602", "202601", "202512"])


from pipeline import curiosity


class SourceLineTest(unittest.TestCase):
    """설명란 자료 이름이 주제(매매/전월세)와 맞는지 (01-01)."""

    def test_source_kind(self):
        base = {"title": "t", "desc": "d", "outro": "o", "tags": ["a"]}
        for topic, want in (("map3d_jeonse", "아파트 전월세 실거래가"), ("map3d_wolse", "아파트 전월세 실거래가"),
                            ("map3d_jeonse_ratio", "아파트 매매·전월세 실거래가"), ("budget_5", "아파트 매매 실거래가")):
            self.assertIn(want, curiosity.script({**base, "topic": topic}, "https://x/")["description"])


class StagePhotoTest(unittest.TestCase):
    """장면마다 그 구의 실제 사진 (12-25)."""

    def test_stage_region(self):
        f = {"topic": "map3d_jeonse", "items": [
            {"label": "아래쪽 12개 구", "say": "가장 좁은 곳은 강남구", "new": ["서초구", "강남구"]},
            {"label": "구로구", "say": "3위 구로구"},
            {"label": "갤러리아포레", "say": "5위, 성동구 갤러리아포레"},
            {"label": "1층", "say": "먼저 1층"}]}
        self.assertEqual([curiosity._stage_region(f, i) for i in range(-1, 5)],
                         [None, "강남구", "구로구", "성동구", None, None])
        self.assertIsNone(curiosity._stage_region({**f, "topic": "gu_11680"}, 1))

    def test_place_outside_seoul(self):
        for label, want in (("서울 보통", curiosity.PHOTO_REGIONS[0]), ("성남시 분당구", "성남시"), ("경기 과천시 원문동", "과천시"),
                            ("인천 서구", "인천"), ("부산 중구 남포동", "부산"), ("광주 남구 봉선동", "광주"), ("광주시", "광주시")):
            self.assertEqual(curiosity._place(label), want)
        f = {"topic": "capital_84", "items": [{"label": "인천 중구", "say": "인천 중구"}]}
        self.assertEqual(curiosity._stage_region(f, 0), "인천")       # 서울 중구 사진이 나오면 안 된다

    def test_curated_photos(self):
        from pipeline import assets
        import json
        data = json.loads(assets.CURATED.read_text(encoding="utf-8"))
        for g in curiosity.PHOTO_REGIONS + curiosity.CAPITAL_PHOTOS + curiosity.METRO_PHOTOS:
            self.assertTrue(g in data or g in assets.ROMAN, g)
        for g, c in data.items():
            self.assertTrue(assets.license_ok(c["license"]), g)
            self.assertTrue(c["page_url"].startswith("https://commons.wikimedia.org/"), g)

    def test_backdrops_change(self):
        from PIL import Image
        from pipeline import fx
        a, b = Image.new("RGB", (1600, 1000), "red"), Image.new("RGB", (1600, 1000), "blue")
        m = fx.Montage([a, b], (0, 0, 0))
        self.assertEqual(m.at(0.5).size, (fx.W, fx.H))
        self.assertNotEqual(m.at(0.5).getpixel((500, 900)), m.at(fx.Montage.EVERY + 0.5).getpixel((500, 900)))
        st = fx.StagePhoto(a, (0, 0, 0), 5.0, cut=1.5, start=1.0)
        px = [st.at(t).getpixel((500, 1000))[0] for t in (0.5, 2.0, 4.5)]
        self.assertTrue(px[1] > px[2] > px[0] - 1, px)      # 공개 때 선명하게, 지도가 나오면 물러난다


class QATest(unittest.TestCase):
    cfg = load_config()
    facts = {"region": "강남구", "trade_count": "120건", "median_price": "25억 3,000만원", "as_of": "2026-11-14"}

    def draft(self, body, title="강남구 아파트 거래 {{trade_count}} 정리 리포트"):
        filler = "\n\n## 소제목 하나\n\n## 소제목 둘\n\n## 소제목 셋\n\n" + "충분한 분량의 해설 문장입니다. " * 80
        return {"title": title, "description": "강남구 아파트 실거래 데이터를 정리했습니다. 거래 건수와 중위 가격을 확인하세요.",
                "tags": ["강남구"], "body_md": body + filler + "\n\n[[CHART]]\n\n[[TABLE:top10]]\n",
                "faq": [{"question": "출처?", "answer": "국토교통부 {{as_of}}"}] * 3}

    def test_clean_passes(self):
        self.assertEqual(qa.check("gu_monthly", self.draft("거래는 {{trade_count}}입니다."), self.facts, self.cfg), [])

    def test_area_mislabel_and_korean_number_rejected(self):
        p = qa.check("gu_monthly", self.draft("소형 비중이 낮아 중대형 거래가 더 많았다는 뜻입니다."), self.facts, self.cfg)
        self.assertTrue(any("면적 해석" in x for x in p))
        p = qa.check("gu_monthly", self.draft("전용 육십 제곱미터 이하 거래입니다."), self.facts, self.cfg)
        self.assertTrue(any("숫자 표기" in x for x in p))
        ok = qa.check("gu_monthly", self.draft("전용 60㎡를 넘는 거래가 더 많았습니다. 중대형 거래가 많은 달에는 중위가가 오릅니다."),
                      self.facts, self.cfg)
        self.assertEqual(ok, [])

    def test_price_shrink_and_all_time_rejected(self):
        p = qa.check("gu_monthly", self.draft("거래량과 중위가가 모두 줄었습니다."), self.facts, self.cfg)
        self.assertTrue(any("표현 오류" in x for x in p))
        p = qa.check("gu_monthly", self.draft("역대 최고가 거래가 나왔습니다."), self.facts, self.cfg)
        self.assertTrue(any("근거 없는 표현" in x for x in p))
        ok = qa.check("gu_monthly", self.draft("거래량은 줄고 중위가는 내렸습니다."), self.facts, self.cfg)
        self.assertEqual(ok, [])

    def test_median_as_mode_rejected(self):
        p = qa.check("gu_monthly", self.draft("중간값은 이 범위의 가운데쯤에 있어 실제로 많이 거래된 가격대를 보여줍니다."), self.facts, self.cfg)
        self.assertTrue(any("해석 오류" in x for x in p))
        ok = qa.check("gu_monthly", self.draft("중간값은 가격을 순서대로 늘어놓았을 때 가운데 값입니다."), self.facts, self.cfg)
        self.assertEqual(ok, [])

    def test_report_lag_sentence_rejected(self):
        for s in ["실거래 신고는 계약 후 일정 기간 안에 하면 되므로 최근 계약분이 늘 수 있습니다.",
                  "실거래가는 계약 후 신고까지 시차가 있습니다.",
                  "최근 거래는 아직 다 반영되지 않았을 수 있습니다.",
                  "최근 몇 주의 거래는 이후 추가 신고로 늘어날 수 있습니다."]:
            p = qa.check("gu_monthly", self.draft(s), self.facts, self.cfg)
            self.assertTrue(any("중복 안내" in x for x in p), s)
        ok = qa.check("gu_monthly", self.draft("신고가 거래는 기존 최고 거래가를 넘어선 거래입니다. 기간 중 거래를 정리했습니다."),
                      self.facts, self.cfg)
        self.assertEqual(ok, [])

    def test_raw_number_rejected(self):
        p = qa.check("gu_monthly", self.draft("거래는 135건으로 늘었습니다."), self.facts, self.cfg)
        self.assertTrue(any("135" in x for x in p))

    def test_number_from_facts_allowed(self):
        self.assertEqual(qa.check("gu_monthly", self.draft("거래 120건."), self.facts, self.cfg), [])

    def test_list_numbers_and_rank_allowed(self):
        self.assertEqual(qa.check("gu_monthly", self.draft("1. 거래 {{trade_count}}\n2. 표의 1위 단지"), self.facts,
                                  self.cfg), [])
        p = qa.check("gu_monthly", self.draft("단지 2곳에서 거래"), self.facts, self.cfg)
        self.assertTrue(any("'2'" in x for x in p))

    def test_unknown_placeholder(self):
        p = qa.check("gu_monthly", self.draft("{{made_up}}"), self.facts, self.cfg)
        self.assertTrue(any("made_up" in x for x in p))

    def test_banned_phrase(self):
        p = qa.check("gu_monthly", self.draft("지금 사야 합니다."), self.facts, self.cfg)
        self.assertTrue(any("금지" in x for x in p))

    def test_josa(self):
        f = {"a": "404건", "b": "6억 7,000만원", "c": "상계동", "d": "6층", "e": "15건", "f": "노원구", "g": "3.2%",
             "h": "서울"}
        self.assertEqual(qa.fill("{{a}}였습니다 {{a}}와 {{b}}로 {{c}}와 {{d}}로 {{e}}가", f),
                         "404건이었습니다 404건과 6억 7,000만원으로 상계동과 6층으로 15건이")
        self.assertEqual(qa.fill("{{f}}이 {{f}}은 {{g}}로 {{h}}으로 {{f}}이번", f),
                         "노원구가 노원구는 3.2%로 서울로 노원구이번")
        self.assertEqual(qa.fill("{{c}}와는 {{f}}과도", f), "상계동과는 노원구와도")
        # 끝의 괄호 설명은 건너뛰고 그 앞 글자의 받침으로 고른다
        self.assertEqual(qa.fill("{{x}}가 {{y}}이", {"x": "극동(105)", "y": "현대(관악)"}),
                         "극동(105)이 현대(관악)가")
        # 같은 값을 두 번 나열하지 않는다
        self.assertEqual(qa.fill("각각 {{p}}, {{q}}으로 {{p}}, 7건", {"p": "6건", "q": "6건"}),
                         "각각 6건으로 6건, 7건")
        # 직접 쓴 '단지(N건)' 뒤 조사, 계약된 거래를 '매물'이라 부른 것 (12-01 반려 사유)
        self.assertEqual(qa.fill("둔촌푸르지오(4건), 고덕그라시움(3건)가 뒤를, 한신(5건)는", {}),
                         "둔촌푸르지오(4건), 고덕그라시움(3건)이 뒤를, 한신(5건)은")
        self.assertEqual(qa.fill("7층 매물이 18억, 128.81㎡ 7층 매물로, 2층 매물은", {}),
                         "7층 거래가 18억, 128.81㎡ 7층 거래로, 2층 거래는")
        self.assertEqual(qa.fill("매물 정보는 알 수 없습니다", {}), "매물 정보는 알 수 없습니다")

    def test_render_fills(self):
        out = qa.render(self.draft("거래 {{trade_count}}"), self.facts, {"top10": "|a|"}, "/c.png", "alt")
        self.assertIn("거래 120건", out["body_md"])
        self.assertNotIn("{{", out["body_md"])
        self.assertIn("![alt](/c.png)", out["body_md"])


class EndToEndTest(unittest.TestCase):
    def test_prev_month_waits_until_mid_month(self):
        # 월초에는 지난달 신고가 덜 들어와 거래 급감처럼 보이므로 지지난달만 쓴다 (12-01 노원 -55%)
        cfg = load_config()
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(["11680"], today=date(2026, 12, 20)))
            early = {j["ym"] for j in generate.plan(conn, cfg, date(2026, 12, 1)) if j["kind"] == "gu_monthly"}
            late = {j["ym"] for j in generate.plan(conn, cfg, date(2026, 12, 25)) if j["kind"] == "gu_monthly"}
            conn.close()
            self.assertNotIn("202611", early)
            self.assertIn("202610", early)
            self.assertIn("202611", late)

    def test_bulk_direct_sales_excluded_from_gu_report(self):
        # 12-15 강동 11월: 한 단지 하루 직거래 53건이 거래량·중위가를 흔들었다
        from pipeline import analyze
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            base = make_trades(["11740"], today=date(2026, 12, 20))
            db.upsert_trades(conn, base)
            before = analyze.gu_monthly(conn, "11740", "강동구", "202611", "2026-12-25")
            bulk = [{**base[0], "id": f"bulk{i}", "apt_name": "통매각", "apt_seq": "x-1", "deal_date": "2026-11-27",
                     "deal_ym": "202611", "price": 30000 + i, "canceled": 0, "dealing_type": "직거래"} for i in range(8)]
            db.upsert_trades(conn, bulk)
            after = analyze.gu_monthly(conn, "11740", "강동구", "202611", "2026-12-25")
            conn.close()
        self.assertEqual(after["trade_count"], before["trade_count"])
        self.assertEqual(after["facts"]["median_price"], before["facts"]["median_price"])
        self.assertEqual(after["trend"], before["trend"])
        self.assertEqual(after["facts"]["bulk_excluded"], "8건")
        self.assertNotIn("bulk_excluded", before["facts"])

    def test_early_report_rewritten_after_min_day(self):
        cfg = load_config()
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(["11680"], today=date(2026, 12, 20)))
            job = next(j for j in generate.plan(conn, cfg, date(2026, 12, 25)) if j.get("ym") == "202611")

            def save(as_of):
                db.save_post(conn, {"slug": job["slug"], "kind": "gu_monthly", "region_code": "11680", "title": "t",
                                    "description": "d", "body_md": "b", "facts": {"as_of": as_of},
                                    "trade_count": job["count"], "charts": [{"type": "gu_trend", "ym": "202611"}]})
            save("2026-12-15")
            self.assertEqual(shorts.plan(conn, cfg), [])
            self.assertIn(job["slug"], [j["slug"] for j in generate.plan(conn, cfg, date(2026, 12, 25))])
            self.assertNotIn(job["slug"], [j["slug"] for j in generate.plan(conn, cfg, date(2026, 12, 16))])
            save("2026-12-25")
            self.assertEqual([p["slug"] for p in shorts.plan(conn, cfg)], [job["slug"]])
            self.assertNotIn(job["slug"], [j["slug"] for j in generate.plan(conn, cfg, date(2026, 12, 26))])
            conn.close()

    def test_old_report_rewritten_when_numbers_drift(self):
        """옛 달 구 리포트도 숫자가 지금 자료와 벌어지면 다시 쓴다 (12-25: 9·10월분 28편)."""
        self.assertEqual(generate.drift({"trade_count": "100건", "median_price": "10억원", "median_change": "+1.0%"},
                                        {"trade_count": "104건", "median_price": "10억 1,000만원", "median_change": "+0.5%"}), [])
        self.assertEqual(generate.drift({"trade_count": "185건", "median_price": "6억 9,500만원", "median_change": "-18.7%"},
                                        {"trade_count": "139건", "median_price": "8억 7,500만원", "median_change": "+2.3%"}),
                         ["거래 건수", "중위가", "중위가 방향"])
        cfg = load_config()
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(["11680"], today=date(2026, 12, 20)))
            m = analyze.gu_monthly(conn, "11680", "강남구", "202608", "2026-09-26")
            slug = generate.gu_slug("seoul", "gangnam", "202608")

            def save(facts):
                db.save_post(conn, {"slug": slug, "kind": "gu_monthly", "region_code": "11680", "title": "t",
                                    "description": "d", "body_md": "b", "facts": facts,
                                    "trade_count": m["trade_count"], "charts": [{"type": "gu_trend", "ym": "202608"}]})
            save(m["facts"])
            self.assertNotIn(slug, [j["slug"] for j in generate.plan(conn, cfg, date(2026, 12, 26))])
            save(dict(m["facts"], trade_count="1건"))
            jobs = generate.plan(conn, cfg, date(2026, 12, 26))
            self.assertIn(slug, [j["slug"] for j in jobs])
            self.assertLessEqual(len(jobs), cfg["generate"]["max_new_posts_per_run"])
            conn.close()

    def test_demo_pipeline(self):
        cfg = load_config()
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            today = date(2026, 11, 14)
            db.upsert_trades(conn, make_trades(["11680", "11650"], today=today))
            jobs = generate.plan(conn, cfg, today)
            self.assertTrue(jobs)
            for job in jobs:
                ok, problems = generate.produce(conn, cfg, FakeWriter(), job, "2026-11-14")
                self.assertTrue(ok, problems)
            # 같은 데이터로 다시 계획하면 할 일이 줄어야 함 (중복 생성 방지)
            again = {j["slug"] for j in generate.plan(conn, cfg, today)}
            self.assertFalse(again & {j["slug"] for j in jobs})
            out = Path(tmp) / "public"
            n = site.build(conn, cfg, out)
            self.assertEqual(n, len(jobs))
            self.assertTrue((out / "sitemap.xml").exists())
            # 서치 콘솔 소유권 확인 파일이 매 빌드마다 배포돼야 함
            vf = out / "google0ca3dda0f1e228c8.html"
            self.assertEqual(vf.read_text(encoding="utf-8").strip(),
                             "google-site-verification: google0ca3dda0f1e228c8.html")
            self.assertEqual((out / "naverbfd29d919134007c40e4b91c4b161d16.html").read_text(encoding="utf-8").strip(),
                             "naver-site-verification: naverbfd29d919134007c40e4b91c4b161d16.html")
            html = (out / "posts" / jobs[0]["slug"] / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("{{", html)
            conn.close()


class PeersTest(unittest.TestCase):
    """단지 글의 '같은 구 안에서 비교' — 같은 면적대·같은 기간끼리만, 일괄 매각 제외."""

    def setUp(self):
        self.conn = db.connect(":memory:")
        self.n = 0

    def add(self, name, price, n, day="2026-12-10", area=84.9, umd="역삼동", dealing="중개거래"):
        rows = []
        for _ in range(n):
            self.n += 1
            rows.append({"id": f"p{self.n}", "sgg_cd": "11680", "umd": umd, "apt_seq": f"k-{name}", "apt_name": name,
                         "jibun": "1", "area": area, "floor": 5, "build_year": 2000, "deal_date": day,
                         "deal_ym": day[:7].replace("-", ""), "price": price, "canceled": 0, "dealing_type": dealing})
        db.upsert_trades(self.conn, rows)

    def test_compare(self):
        from pipeline import analyze, peers
        for i, name in enumerate("ABCDEF"):
            self.add(name, 100000 + i * 10000, 5)
        self.add("A", 80000, 3, day="2026-03-10")           # 앞선 6개월
        self.add("F", 10000, 2, day="2025-10-10")           # 1년 넘은 거래 (비교에 안 들어감, 자료 시작일)
        self.add("G", 500000, 9, area=120.0)                # 다른 면적대
        self.add("H", 1000, 9, dealing="직거래")             # 일괄 매각
        slug = analyze.complex_slug("11680", "k-B")
        c = peers.GuPeers(self.conn, "11680").compare("k-A", {slug: "/posts/b/"})
        self.assertEqual((c["rank"]["no"], c["rank"]["of"]), (6, 6))
        self.assertEqual(c["gu_count"], "30")
        self.assertEqual(c["gu_gap"], "20.0% 낮음")          # 10만 vs 중간값 12만 5천
        self.assertEqual((c["trend"]["old"], c["trend"]["new"], c["trend"]["change"]), ("8억원", "10억원", "+25.0%"))
        self.assertEqual([s["name"] for s in c["similar"]], ["F", "E", "D", "C", "B"])
        self.assertEqual(c["similar"][-1]["url"], "/posts/b/")
        self.assertIsNone(c["similar"][0]["url"])

    def test_skips_when_thin(self):
        from pipeline import peers
        self.add("A", 100000, 2)
        g = peers.GuPeers(self.conn, "11680")
        self.assertIsNone(g.compare("k-A"))
        self.assertIsNone(g.compare("없는 단지"))
        self.assertIsNone(peers.GuPeers(self.conn, "11650").compare("k-A"))
        self.add("A", 100000, 1)
        c = peers.GuPeers(self.conn, "11680").compare("k-A")
        self.assertEqual((c["dong"], c["rank"], c["trend"], c["similar"]), (None, None, None, []))

    def test_months_before(self):
        from pipeline import peers
        self.assertEqual(peers.months_before("2026-08-31", 6), "2026-02-28")
        self.assertEqual(peers.months_before("2026-03-15", 6), "2025-09-15")


class RedactTest(unittest.TestCase):
    def test_secrets_removed(self):
        import os
        from unittest import mock
        from pipeline.run import redact
        s = {"errors": ["403 for url: https://x/?serviceKey=abc123SECRETxyz&LAWD_CD=1", "tok sk-ant-oat01-ZZZZZZZZ"]}
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_OAUTH_TOKEN": "sk-ant-oat01-ZZZZZZZZ"}):
            out = json.dumps(redact(s))
        self.assertNotIn("abc123SECRETxyz", out)
        self.assertNotIn("ZZZZZZZZ", out)
        self.assertIn("LAWD_CD=1", out)

    def test_403_message_has_no_url(self):
        from unittest import mock
        resp = mock.Mock(status_code=403, text="Forbidden")
        sess = mock.Mock(get=mock.Mock(return_value=resp))
        with self.assertRaises(collect.CollectError) as cm:
            collect.fetch_month("https://x", "11110", "202610", api_key="SECRETKEY123", session=sess)
        self.assertNotIn("SECRETKEY123", str(cm.exception))
        self.assertIn("인증", str(cm.exception))


class InstagramTest(unittest.TestCase):
    def test_token_state_and_publish(self):
        import os
        from unittest import mock
        from cryptography.fernet import Fernet
        from pipeline import instagram

        def resp(code, data):
            return mock.Mock(status_code=code, json=mock.Mock(return_value=data))

        gets = {"refresh_access_token": resp(200, {"access_token": "NEWTOKEN"}),
                "me": resp(200, {"user_id": "123", "username": "x"}),
                "C1": resp(200, {"status_code": "FINISHED"})}
        posts = {"media": resp(200, {"id": "C1"}), "media_publish": resp(200, {"id": "M9"})}
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(instagram, "STATE", Path(tmp) / "s.enc"), \
                mock.patch.dict(os.environ, {"IG_STATE_KEY": Fernet.generate_key().decode(), "IG_ACCESS_TOKEN": "OLD"}), \
                mock.patch.object(instagram.requests, "get", lambda url, **k: gets[url.rsplit("/", 1)[1]]), \
                mock.patch.object(instagram.requests, "post", lambda url, **k: posts[url.rsplit("/", 1)[1]]):
            self.assertTrue(instagram.configured())
            self.assertEqual(instagram.publish_reel("https://x/v.mp4", "cap"), "M9")
            raw = instagram.STATE.read_bytes()
            self.assertNotIn(b"NEWTOKEN", raw)  # 암호화 저장
            self.assertEqual(instagram._load()["token"], "NEWTOKEN")


class InstagramBusinessTest(unittest.TestCase):
    def test_system_user_token_uses_facebook_graph(self):
        import os
        from unittest import mock
        from pipeline import instagram
        calls = []

        def resp(data):
            return mock.Mock(status_code=200, json=mock.Mock(return_value=data))

        bodies = []

        def post(url, **k):
            calls.append(url)
            bodies.append(k["data"])
            return resp({"id": "C1"} if url.endswith("/media") else {"id": "M9"})

        def get(url, **k):
            calls.append(url)
            return resp({"status_code": "FINISHED"})

        with mock.patch.dict(os.environ, {"IG_ACCESS_TOKEN": "EAAxxxx", "IG_USER_ID": "1784"}, clear=False), \
                mock.patch.dict(os.environ, {"IG_STATE_KEY": ""}), \
                mock.patch.object(instagram.requests, "get", get), \
                mock.patch.object(instagram.requests, "post", post):
            self.assertTrue(instagram.configured())
            self.assertEqual(instagram.publish_reel("https://x/v.mp4", "cap"), "M9")
        self.assertTrue(all(u.startswith("https://graph.facebook.com/") for u in calls))
        self.assertIn("https://graph.facebook.com/1784/media", calls)
        self.assertEqual(bodies[0]["is_ai_generated"], "true")      # 합성 음성 표시 (Meta 2026-12-02 규정)

    def test_token_bom_and_newline_are_removed(self):
        from pipeline import instagram
        self.assertEqual(instagram._clean("﻿EAAxx\r\n"), "EAAxx")
        self.assertEqual(instagram._clean(' "EAAxx" '), "EAAxx")
        self.assertNotIn("EAAxx", instagram._shape("EAAxx"))


class WriterTest(unittest.TestCase):
    def test_parse_json_fallback(self):
        from pipeline.write import _parse_json
        self.assertEqual(_parse_json('```json\n{"approved": true, "issues": []}\n```')["approved"], True)
        self.assertEqual(_parse_json('검수 결과: {"approved": false, "issues": ["x"]}')["issues"], ["x"])

    def test_api_key_not_passed(self):
        import os
        from unittest import mock
        from pipeline.write import ClaudeWriter
        with mock.patch.dict(os.environ, {"ANTHROPIC_API_KEY": "x", "CLAUDE_BIN": "claude"}):
            self.assertNotIn("ANTHROPIC_API_KEY", ClaudeWriter("m").env)


class ShortsTest(unittest.TestCase):
    def test_script_check_and_render(self):
        from pipeline import shorts
        cfg = load_config()
        cfg["shorts"]["tts_provider"] = "silent"
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            today = date(2026, 11, 14)
            db.upsert_trades(conn, make_trades(["11680"], today=today))
            for job in generate.plan(conn, cfg, today):
                if job["kind"] == "gu_monthly":
                    generate.produce(conn, cfg, FakeWriter(), job, "2026-11-14")
            posts = shorts.plan(conn, cfg)
            self.assertTrue(posts)
            facts = __import__("json").loads(posts[0]["facts_json"])

            bad = FakeWriter().write_shorts(facts)
            bad["scenes"]["volume"]["narration"] = "거래가 777건 늘었습니다."
            self.assertTrue(any("777" in p for p in shorts.check_script(bad, facts, cfg)))
            self.assertEqual(shorts.check_script(FakeWriter().write_shorts(facts), facts, cfg), [])

            ok, problems = shorts.produce(conn, cfg, FakeWriter(), posts[0], Path(tmp) / "v")
            self.assertTrue(ok, problems)
            self.assertTrue((Path(tmp) / "v" / f"{posts[0]['slug']}.mp4").stat().st_size > 10000)
            v = conn.execute("SELECT * FROM videos").fetchone()
            self.assertTrue(v["title"].endswith("#Shorts"))
            self.assertIn("/posts/", v["description"])
            self.assertLessEqual(v["seconds"], cfg["shorts"]["max_seconds"])
            # 이미 영상이 있는 글은 다시 계획되지 않음
            self.assertNotIn(posts[0]["slug"], [p["slug"] for p in shorts.plan(conn, cfg)])
            conn.close()

    def test_too_long_audio_retries_shorter_script(self):
        from unittest import mock
        from pipeline import shorts
        cfg = load_config()
        cfg["shorts"]["tts_provider"] = "silent"
        seen = []

        class Recorder(FakeWriter):
            def write_shorts(self, facts, feedback=None, guidance=""):
                seen.append(feedback)
                return super().write_shorts(facts, feedback, guidance)

        real_speak = shorts.tts.speak
        calls = {"n": 0}

        def speak(text, out, provider, voice, tail=0.0):
            real_speak(text, out, provider, voice)
            calls["n"] += 1
            return 20.0 if calls["n"] <= len(shorts.SHORTS_SCENES) else 3.0   # 첫 대본만 한도 초과

        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(["11680"], today=date(2026, 11, 14)))
            for job in generate.plan(conn, cfg, date(2026, 11, 14)):
                if job["kind"] == "gu_monthly":
                    generate.produce(conn, cfg, FakeWriter(), job, "2026-11-14")
            post = shorts.plan(conn, cfg)[0]
            with mock.patch.object(shorts.tts, "speak", speak):
                ok, problems = shorts.produce(conn, cfg, Recorder(), post, Path(tmp) / "v")
            self.assertTrue(ok, problems)
            self.assertEqual(len(seen), 2)
            self.assertTrue(any("짧게" in f for f in seen[1]))
            conn.close()




class Timelapse3DTest(unittest.TestCase):
    def test_facts_and_frame(self):
        import statistics
        from pipeline import timelapse3d as tl
        from pipeline.analyze import PYEONG, won
        from pipeline.regions import SEOUL
        shapes = tl.shapes()
        self.assertEqual(set(shapes), {gu for gu, _ in SEOUL.values()})            # 25개 구 실제 경계 모두 있음
        for gu, ring in shapes.items():
            self.assertGreater(len(ring), 10, gu)
            self.assertGreater(tl._area(ring), 0, gu)                               # 꼭짓점 순서 통일
            parts = tl.tiles(ring)                                                  # 격자 조각 넓이 합 = 구 넓이
            self.assertAlmostEqual(sum(abs(tl._area(q)) for _, _, q, _ in parts if q), tl._area(ring), places=6)
        east = tl._centroid(shapes["강동구"])[0]
        west = tl._centroid(shapes["강서구"])[0]
        north = tl._centroid(shapes["도봉구"])[1]
        south = tl._centroid(shapes["서초구"])[1]
        self.assertGreater(east, west)                                              # 동쪽이 x 큼
        self.assertLess(north, south)                                               # 북쪽이 y 작음
        self.assertEqual(tl.default_end(date(2026, 11, 15)), "202609")              # 신고 기한 안 끝난 달 제외
        today = date(2026, 11, 14)
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(["11680", "11650"], today=today))
            data = tl.seoul_facts(conn, "202610", 6)
            self.assertEqual(len(data["months"]), 6)
            rows = conn.execute("SELECT price, area FROM trades WHERE canceled = 0 AND sgg_cd = '11680' "
                                "AND deal_ym = '202610'").fetchall()
            expect = statistics.median(r["price"] / (r["area"] / PYEONG) for r in rows)
            self.assertAlmostEqual(data["values"]["202610"]["강남구"], expect)
            self.assertIn(data["facts"]["top1_ppp"], {won(v) for v in data["values"]["202610"].values()})
            frame = tl.Timelapse(data).frame(3.0)
            self.assertEqual(frame.size, (1080, 1920))
            conn.close()

    def test_geometry(self):
        from pipeline import timelapse3d as tl
        hull = tl._hull([(0, 0), (2, 0), (2, 2), (0, 2), (1, 1)])
        self.assertEqual(len(hull), 4)
        self.assertTrue(tl._inside((1, 1), hull))
        self.assertFalse(tl._inside((3, 1), hull))
        near = tl.project(0, 1, 0, 0.0, 1, 0, 0)[2]
        far = tl.project(0, -1, 0, 0.0, 1, 0, 0)[2]
        self.assertGreater(near, far)                                               # 남쪽(아래)이 앞

    def test_monthly_script_and_skip(self):
        from pipeline import timelapse3d as tl
        from pipeline.config import load_config
        facts = {"start_month": "2025년 10월", "end_month": "2026년 9월", "top1_gu": "강남구",
                 "top1_ppp": "1억 1,730만원", "low1_gu": "도봉구", "low1_ppp": "2,528만원", "trade_total": "66,603건"}
        sc = tl.script(facts, "https://example.com/")
        self.assertEqual(tl.check(sc, facts, ["투자 추천"]), [])
        self.assertIn("1억 1,730만원", sc["narration"])
        bad = dict(sc, narration=sc["narration"] + " 내년엔 15% 오릅니다")
        self.assertTrue(any("15" in p for p in tl.check(bad, facts)))              # 근거 없는 숫자 차단
        self.assertNotIn("오른", sc["title"])                                      # 오른 구가 없으면 옛 제목
        up = dict(facts, rise_gu="성동구", rise_pct="+23.4%")                       # 01-02: 표지 질문과 답
        sc2 = tl.script(up, "https://example.com/")
        self.assertEqual(tl.check(sc2, up, ["투자 추천"]), [])
        self.assertIn("가장 많이 오른 구는?", sc2["title"])
        self.assertIn("성동구, +23.4%", sc2["narration"])
        self.assertEqual(tl.slug_for("202609"), "seoul-3d-202609")
        with tempfile.TemporaryDirectory() as tmp:                                  # 이미 만든 달은 다시 만들지 않음
            conn = db.connect(Path(tmp) / "t.db")
            conn.execute("INSERT INTO videos (slug, title, description, tags, seconds, status, created_at, updated_at)"
                         " VALUES ('seoul-3d-202609', 't', 'd', '[]', 1, 'uploaded', 'x', 'x')")
            self.assertIsNone(tl.produce_monthly(conn, load_config(), Path(tmp), date(2026, 11, 16)))
            conn.close()


class InstagramErrorTest(unittest.TestCase):
    def test_error_hides_ids(self):
        from pipeline import instagram

        class R:
            status_code = 400
            def json(self):
                return {"error": {"type": "GraphMethodException", "code": 100,
                                  "message": "Object with ID '17841400000000000' does not exist"}}
        msg = instagram._err(R())
        self.assertNotIn("17841400000000000", msg)
        self.assertIn("<ID>", msg)


class DoubleNegativeTest(unittest.TestCase):
    def test_minus_with_decrease_word(self):
        out = qa.fill("전월보다 {{chg}}% 낮아졌고 거래는 {{t}}% 늘었습니다", {"chg": -13.2, "t": 5.0})
        self.assertIn("13.2% 낮아졌고", out)
        self.assertNotIn("-13.2", out)

    def test_minus_changed_and_drop_size(self):
        # 12-25 송파·구로 11월분: '-18.4% 변하며 줄었습니다', '감소 폭은 -29.9%로'
        out = qa.fill("245건보다 -18.4% 변하며 줄었습니다. 감소 폭은 -29.9%로 큽니다", {})
        self.assertIn("18.4% 줄었습니다", out)
        self.assertIn("감소 폭은 29.9%로", out)
        self.assertNotIn("-", out)
        # 12-27 금천·동작: '-25.2% 변해 거래가 줄었습니다'
        out = qa.fill("115건보다 -25.2% 변해 거래가 줄었습니다. 117건보다 -39.3% 변해 거래량이 눈에 띄게 줄었습니다", {})
        self.assertIn("거래가 25.2% 줄었습니다", out)
        self.assertIn("거래량이 눈에 띄게 39.3% 줄었습니다", out)
        self.assertNotIn("-", out)


class AlignTrendTest(unittest.TestCase):
    def test_last_bar_matches_post_count(self):
        from pipeline import shorts
        trend = [("202609", 84, 6.0), ("202610", 101, 6.05)]
        self.assertEqual(shorts.align_trend(trend, {"trade_count": "98건"})[-1], ("202610", 98, 6.05))
        self.assertEqual(shorts.align_trend(trend, {})[-1], ("202610", 101, 6.05))
        self.assertEqual(shorts.align_trend([], {"trade_count": "98건"}), [])

    def test_last_point_matches_post_median(self):
        from pipeline import shorts
        trend = [("202608", 203, 71000), ("202609", 205, 73700)]
        out = shorts.align_trend(trend, {"trade_count": "202건", "median_price": "7억 3,900만원"})
        self.assertEqual(out[-1], ("202609", 202, 73900))
        self.assertEqual(shorts.align_trend(trend, {"median_price": "9,800만원"})[-1][2], 9800)
        self.assertEqual(shorts.align_trend(trend, {"median_price": "12억원"})[-1][2], 120000)
        self.assertEqual(shorts.align_trend(trend, {"median_price": "자료 없음"})[-1][2], 73700)


class ClipThemeTest(unittest.TestCase):
    def test_light_theme_on_dark_clip_uses_light_text(self):
        from pipeline import motion
        clip = motion.ClipBackground(Path("none.mp4"))     # 열지 않음: 종류만 판별
        paper = motion.THEMES["paper"]
        self.assertEqual(motion.readable_theme(paper, clip)["text"], "#ffffff")
        self.assertEqual(motion.readable_theme(paper, None)["text"], paper["text"])   # 그라데이션
        self.assertIs(motion.readable_theme(motion.THEMES["midnight"], clip), motion.THEMES["midnight"])
        for name, th in motion.THEMES.items():
            self.assertEqual(motion.is_light(th), name == "paper")


class MediaFallbackTest(unittest.TestCase):
    def test_no_off_variant(self):
        from pipeline import learn
        pb = learn.load()
        for i in range(50):
            self.assertIn(learn.choose(pb, f"seoul-x-{i}")["photo"], ("on", "clip"))

    def test_people_tags_filtered(self):
        from pipeline import assets
        self.assertTrue(assets.PEOPLE_TAGS.search("seoul, woman, street"))
        self.assertFalse(assets.PEOPLE_TAGS.search("seoul, skyline, apartment, manhattan"))

    def test_rank_scores_robust_to_zero_median(self):
        from pipeline import learn
        r = learn._rank_scores({"a": 0, "b": 0, "c": 0, "d": 139})
        self.assertEqual(r["d"], 1.5)
        self.assertLess(r["a"], 1.0)
        self.assertEqual(r["a"], r["b"])
        self.assertEqual(learn._rank_scores({"a": 0, "b": 0}), {})

    def test_instagram_insights_views(self):
        from unittest import mock
        from pipeline import metrics
        ok = mock.Mock(status_code=200)
        ok.json.return_value = {"data": [{"name": "views", "total_value": {"value": 120}},
                                         {"name": "shares", "values": [{"value": 3}]}]}
        with mock.patch.object(metrics.requests, "get", return_value=ok):
            self.assertEqual(metrics._ig_insights("1", "t"), (120, 3))
        with mock.patch.object(metrics.requests, "get", return_value=mock.Mock(status_code=400)):
            self.assertEqual(metrics._ig_insights("1", "t"), (None, None))

    def test_youtube_metrics_fill_videos_missing_from_analytics(self):
        import sqlite3
        from unittest import mock
        from pipeline import metrics, youtube
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE videos (slug TEXT, youtube_id TEXT)")
        conn.executemany("INSERT INTO videos VALUES (?, ?)", [("old", "A"), ("new", "B")])
        stats = mock.Mock(status_code=200)
        stats.json.return_value = {"items": [{"id": "B", "statistics": {"viewCount": "7"}}]}
        with mock.patch.object(youtube, "configured", return_value=True), \
             mock.patch.object(youtube, "analytics", return_value={"A": {"views": 100, "likes": 1, "avg_view_pct": 50.0, "shares": 0}}), \
             mock.patch.object(youtube, "engaged_views", return_value={"A": 40}), \
             mock.patch.object(youtube, "access_token", return_value="t"), \
             mock.patch.object(metrics.requests, "get", return_value=stats) as get:
            self.assertEqual(metrics.collect_youtube(conn), 2)
        self.assertEqual(get.call_args.kwargs["params"]["id"], "B")
        got = {r["slug"]: (r["views"], r["retention"]) for r in conn.execute("SELECT * FROM metrics")}
        self.assertEqual(got, {"old": (100, 50.0), "new": (7, None)})
        self.assertEqual(conn.execute("SELECT engaged FROM metrics WHERE slug = 'old'").fetchone()[0], 40)

    def test_complex_high_ties_listed(self):
        from unittest import mock
        from pipeline import analyze
        def row(day, area, price):
            return {"deal_date": day, "area": area, "price": price, "apt_name": "벽산", "umd": "금호동1가",
                    "floor": 3, "build_year": 2001, "apt_seq": "x", "sgg_cd": "11200", "dealing_type": "중개거래"}
        rows = [row("2026-02-26", 114.57, 200000), row("2026-06-13", 84.82, 200000), row("2026-07-01", 84.82, 180000)]
        with mock.patch.object(analyze, "_valid", return_value=rows):
            f = analyze.complex_page(None, "11200", "성동구", "x", "2026-12-13")["facts"]
        self.assertEqual(f["high_ties"], "114.57㎡(2026-02-26), 84.82㎡(2026-06-13)")
        with mock.patch.object(analyze, "_valid", return_value=rows[1:]):
            self.assertNotIn("high_ties", analyze.complex_page(None, "11200", "성동구", "x", "2026-12-13")["facts"])

    def test_complex_drops_bulk_sale(self):
        from unittest import mock
        from pipeline import analyze
        def row(day, price, kind):
            return {"deal_date": day, "deal_ym": day[:7].replace("-", ""), "area": 48.8, "price": price,
                    "apt_name": "새단지", "umd": "용두동", "floor": 5, "build_year": 2025, "apt_seq": "y",
                    "sgg_cd": "11230", "dealing_type": kind}
        bulk = [row("2026-12-18", 70000 + i, "직거래") for i in range(6)]
        with mock.patch.object(analyze, "_valid", return_value=bulk):
            self.assertIsNone(analyze.complex_page(None, "11230", "동대문구", "y", "2026-12-24"))
            self.assertEqual(analyze.list_complexes(None, "11230", 5, "202609"), [])
        mixed = bulk + [row("2026-11-02", 68000, "중개거래")]
        with mock.patch.object(analyze, "_valid", return_value=mixed):
            self.assertEqual(analyze.complex_page(None, "11230", "동대문구", "y", "2026-12-24")["facts"]["trade_count"], "1건")

    def test_youtube_metrics_survive_engaged_views_failure(self):
        import sqlite3
        from unittest import mock
        from pipeline import metrics, youtube
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE videos (slug TEXT, youtube_id TEXT)")
        conn.execute("INSERT INTO videos VALUES ('old', 'A')")
        with mock.patch.object(youtube, "configured", return_value=True), \
             mock.patch.object(youtube, "analytics", return_value={"A": {"views": 100, "likes": 1, "avg_view_pct": 50.0, "shares": 0}}), \
             mock.patch.object(youtube, "engaged_views", side_effect=youtube.YouTubeError("x")), \
             mock.patch.object(youtube, "access_token", return_value="t"):
            self.assertEqual(metrics.collect_youtube(conn), 1)
        r = conn.execute("SELECT views, retention, engaged FROM metrics").fetchone()
        self.assertEqual(tuple(r), (100, 50.0, None))

    def test_pixabay_clip_requires_korea_tags(self):
        import os
        from unittest import mock
        from pipeline import assets
        hits = {"hits": [
            {"id": 1, "duration": 20, "tags": "temple, palm trees, india", "videos": {"medium": {"url": "u1"}}},
            {"id": 2, "duration": 20, "tags": "seoul, skyline, night", "videos": {"medium": {"url": "u2"}}},
            {"id": 3, "duration": 20, "tags": "korea, people, street", "videos": {"medium": {"url": "u3"}}},
            {"id": 4, "duration": 20, "tags": "korea, city, tower", "videos": {"medium": {"url": "u4"}}},
            {"id": 5, "duration": 20, "tags": "seoul, daegu, korea", "videos": {"medium": {"url": "u5"}}},
        ]}
        resp = mock.Mock(status_code=200)
        resp.json.return_value = hits
        with mock.patch.dict(os.environ, {"PIXABAY_API_KEY": "x"}),                 mock.patch.object(assets.requests, "get", return_value=resp):
            out = assets._pixabay("seoul skyline")
        self.assertEqual([c["id"] for c in out], ["2"])

    def test_stock_clip_never_reuses_rejected_clip(self):
        import os, sqlite3, tempfile
        from pathlib import Path
        from unittest import mock
        from pipeline import assets
        conn = sqlite3.connect(":memory:")
        conn.executescript(assets.SCHEMA)
        conn.execute("INSERT INTO assets VALUES ('clip:a','f','P1','l','a','t','none','2026-12-03')")
        cands = [{"source": "pixabay", "id": "1", "file_url": "u1", "page_url": "P1", "artist": "x",
                  "license": "L", "title": "q"}]
        with mock.patch.dict(os.environ, {"PIXABAY_API_KEY": "x"}), \
                mock.patch.object(assets, "_pexels", return_value=[]), \
                mock.patch.object(assets, "_pixabay", return_value=cands), \
                mock.patch.object(assets.requests, "get") as get:
            out = assets.stock_clip(conn, "seoul-x", Path(tempfile.gettempdir()))
        self.assertEqual(out, (None, None, None))
        get.assert_not_called()

    def test_seoul_photo_needs_writer(self):
        import sqlite3, tempfile
        from pathlib import Path
        from pipeline import assets
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        self.assertEqual(assets.seoul_photo(conn, object(), "s", Path(tempfile.gettempdir())), (None, None, None))


class KtoPhotoTest(unittest.TestCase):
    def test_only_type1_and_district_code(self):
        import os
        from unittest import mock
        from pipeline import assets
        body = {"response": {"body": {"items": {"item": [
            {"title": "A공원", "firstimage": "http://tong.visitkorea.or.kr/a.jpg", "cpyrhtDivCd": "Type1",
             "contentid": "1", "addr1": "서울"},
            {"title": "B궁", "firstimage": "http://tong.visitkorea.or.kr/b.jpg", "cpyrhtDivCd": "Type3",
             "contentid": "2"},
            {"title": "C", "firstimage": "", "cpyrhtDivCd": "Type1", "contentid": "3"}]}}}}
        resp = mock.Mock(status_code=200)
        resp.json.return_value = body
        with mock.patch.dict(os.environ, {"DATA_GO_KR_KEY": "k"}), \
                mock.patch.object(assets.requests, "get", return_value=resp) as g:
            out = assets.kto_search("강남구")
        self.assertEqual([c["title"] for c in out], ["A공원"])
        self.assertTrue(out[0]["file_url"].startswith("https://"))
        self.assertTrue(assets.license_ok(out[0]["license"]))
        p = g.call_args.kwargs["params"]
        self.assertEqual((p["lDongRegnCd"], p["lDongSignguCd"]), ("11", "680"))

    def test_no_key_no_call(self):
        import os
        from unittest import mock
        from pipeline import assets
        with mock.patch.dict(os.environ, {"DATA_GO_KR_KEY": ""}):
            self.assertEqual(assets.kto_search("강남구"), [])


class DeadlineNoteTest(unittest.TestCase):
    def test_closed_month_drops_deadline_wording(self):
        from pipeline import qa
        self.assertNotIn("신고 기한", qa._deadline_note({"month": "2026년 9월", "as_of": "2026-11-19"}))
        self.assertIn("신고 기한", qa._deadline_note({"month": "2026년 10월", "as_of": "2026-11-19"}))
        self.assertIn("신고 기한", qa._deadline_note({"as_of": "2026-11-19"}))

    def test_pyeong_note_is_not_data_number(self):
        from pipeline import qa
        self.assertNotIn("1", qa.NON_DATA.sub("", "전용면적 3.3㎡(1평)당"))
        self.assertNotIn("1", qa.NON_DATA.sub("", "1년 전과 비교, 1년 단위, 1평(3.3㎡)당, 1평당"))
        self.assertIn("11", qa.NON_DATA.sub("", "11년 전"))
        self.assertIn("1", qa.NON_DATA.sub("", "거래 1건"))


class FxTest(unittest.TestCase):
    """관점 특집 연출: 숫자 상승 중 모양 유지, 화면이 멈추지 않음, 답을 미리 보여 주지 않음, 효과음 크기."""

    F = {"question": "몇 평?", "short": "몇 평?", "period": "2026년 8~10월", "topic": "money_area",
         "items": [dict(rank="", label=x, value=f"전용 {v}평", sub="", say=f"{x} {v}평.", bar=b)
                   for x, v, b in (("강남구", 8.1, .2), ("도봉구", 39.4, 1.0))]}

    def test_count_value(self):
        from pipeline import fx
        self.assertEqual(fx.count_value("전용 8.1평", 1), "전용 8.1평")
        self.assertEqual(fx.count_value("전용 8.0평", .5), "전용 4.0평")
        self.assertEqual(fx.count_value("33억~39억", .5), "33억~39억")
        self.assertEqual(fx.spring(1), 1.0)

    def test_moves_and_hides_answer(self):
        from PIL import ImageChops
        from pipeline import curiosity as q
        sc = q.scene_for(self.F, 1, "도봉구 39.4평.", 4.0, "midnight", "리포트")
        self.assertIsNotNone(ImageChops.difference(sc.frame(2.6, .5), sc.frame(2.9, .5)).getbbox())
        cap = (0, 1600, 1080, 1720)      # 1위 공개 전에는 자막 자리가 배경뿐
        self.assertIsNone(ImageChops.difference(sc.frame(.3, .5).crop(cap), sc._base(.3).crop(cap)).getbbox())

    def test_plan_same_scale(self):
        """평면 그림의 픽셀 면적 비율 = 실제 평수 비율, 1위 공개 전에는 이번 구의 평면이 나오지 않음."""
        from PIL import ImageChops
        from pipeline import curiosity as q, plan
        k = plan.scale_for(39.4, 900, 700)
        (w0, h0), (w1, h1) = plan.size_px(8.1, k), plan.size_px(39.4, k)
        self.assertAlmostEqual(w1 * h1 / (w0 * h0), 39.4 / 8.1, delta=0.05)
        self.assertTrue(w1 <= 901 and h1 <= 701)
        for p in (5, 8.1, 15, 25, 39.4, 60):
            self.assertEqual(plan.draw_plan(p, 60).size, plan.size_px(p, 60))
        f = dict(self.F, items=[dict(it, plan={"pyeong": v, "ref": r, "ref_name": "강남구", "max": 39.4, "prev": r})
                                for it, v, r in zip(self.F["items"], (8.1, 39.4), (None, 8.1))])
        kinds = [type(q.scene_for(f, s, "자막", 4.0, "midnight", "리포트")).__name__ for s in (-1, 0, 1, 2)]
        self.assertEqual(kinds, ["PlanScene"] * 3 + ["CardScene"])
        sc = q.scene_for(f, 1, "도봉구 39.4평.", 4.0, "midnight", "리포트")
        far = (sc.ox + sc.plan.width - 200, sc.oy - 200, sc.ox + sc.plan.width, sc.oy)
        a, b = sc.frame(.2, .5).crop(far), sc.frame(3.0, .5).crop(far)
        self.assertIsNone(ImageChops.difference(a, sc.frame(.4, .5).crop(far)).getbbox())
        self.assertIsNotNone(ImageChops.difference(a, b).getbbox())

    def test_sfx_quieter_than_voice(self):
        import wave
        import numpy as np
        from pipeline import fx
        with tempfile.TemporaryDirectory() as td:
            p = fx.sfx_track([(0, k) for k in fx.SFX], 2.0, Path(td) / "s.wav")
            with wave.open(str(p)) as w:
                a = np.frombuffer(w.readframes(w.getnframes()), "<i2")
            self.assertTrue(0 < abs(a).max() <= 0.31 * 32767)
            self.assertIsNone(fx.sfx_track([], 2.0, Path(td) / "n.wav"))


if __name__ == "__main__":
    unittest.main()


class Map3DTopicTest(unittest.TestCase):
    """3D 지도 특집과 수도권 비교 (12-25)."""

    def _conn(self, tmp):
        conn = db.connect(Path(tmp) / "t.db")
        from pipeline.regions import SEOUL
        db.upsert_trades(conn, make_trades(list(SEOUL), today=date(2026, 12, 20)))
        return conn

    def test_map3d_topics(self):
        from pipeline import curiosity
        cfg = load_config()
        with tempfile.TemporaryDirectory() as tmp:
            conn = self._conn(tmp)
            for topic in ("map3d_space", "map3d_volume"):
                f = curiosity.facts_for(conn, topic, "202610")
                self.assertIsNotNone(f, topic)
                f["topic"] = topic
                self.assertEqual(curiosity.check(f, curiosity.script(f, "https://x/"), cfg["quality"]["banned_phrases"]), [])
                h = f["map3d"]["h"]
                self.assertEqual(max(h, key=h.get), f["items"][-1]["label"])      # 가장 높은 기둥 = 1위
                self.assertEqual(set(f["items"][-1]["gus"]), set(h))               # 마지막 단계엔 모든 구가 서 있다
                self.assertEqual(sum(len(it["new"]) for it in f["items"]), len(h))
            scene = curiosity.scene_for(f, 4, f["items"][4]["say"], 3.0, "midnight", "t")
            self.assertIsInstance(scene, curiosity.Map3DScene)
            self.assertEqual(scene.frame(2.5, 0.5).size, (1080, 1920))
            # 1년 전 석 달 자료가 없으면 만들지 않는다
            conn.execute("DELETE FROM trades WHERE deal_ym < '202601'")
            self.assertIsNone(curiosity.facts_for(conn, "map3d_rise", "202610"))
            conn.close()

    def test_floor_tower(self):
        from pipeline import curiosity, tower
        from unittest import mock
        cfg = load_config()
        # 같은 단지·같은 면적 12묶음: 1층은 10% 싸고 20층 이상은 2% 비싸다
        rows = [("11680", "역삼동", f"단지{k}", 84.0, int(100000 * (0.9 if fl == 1 else 1.02 if fl >= 20 else 1.0)), fl,
                 2010, f"2026-09-{1 + i % 28:02d}", "중개거래")
                for k in range(12) for i, fl in enumerate([1] * 8 + [3] * 8 + [7] * 10 + [12] * 8 + [25] * 8)]
        with mock.patch.object(curiosity, "_rows", return_value=rows):
            f = curiosity.facts_for(None, "floor_tower", "202610")
        self.assertEqual(f["tower"]["pct"], [-10.0, 0.0, 0.0, 0.0, 2.0])
        self.assertEqual([it["value"] for it in f["items"]], ["-10.0%", "0.0%", "0.0%", "0.0%", "+2.0%"])
        self.assertIn("1억원 낮음", f["items"][0]["sub"])
        f["topic"] = "floor_tower"
        self.assertEqual(curiosity.check(f, curiosity.script(f, "https://x/"), cfg["quality"]["banned_phrases"]), [])
        img, anchors = tower.draw(f["tower"]["floors"], [(10, 20, 200), None, None, None, None], -0.5, 0, 0.5)
        self.assertEqual(len(anchors), 5)
        self.assertTrue(all(a[1] > b[1] for a, b in zip(anchors, anchors[1:])))      # 아래층 이름표가 아래에
        for stage in (-1, 2, 5):
            scene = curiosity.scene_for(f, stage, "가", 3.0, "midnight", "t")
            self.assertIsInstance(scene, curiosity.TowerScene)
            self.assertEqual(scene.frame(2.5, 0.5).size, (1080, 1920))
        with mock.patch.object(curiosity, "_rows", return_value=[r for r in rows if r[5] < 20]):
            self.assertIsNone(curiosity.facts_for(None, "floor_tower", "202610"))      # 층 구간 하나라도 거래가 모자라면 만들지 않는다

    def test_rent_collect_and_topics(self):
        import os
        import json as _json
        from unittest import mock
        from pipeline import collect, curiosity, rent
        from pipeline.regions import SEOUL
        cfg = load_config()

        def item(name, area, deposit, monthly, kind, ym=("2026", "9")):
            return (f"<item><aptNm>{name}</aptNm><umdNm>가동</umdNm><excluUseAr>{area}</excluUseAr><dealYear>{ym[0]}</dealYear>"
                    f"<dealMonth>{ym[1]}</dealMonth><deposit>{deposit}</deposit><monthlyRent>{monthly}</monthlyRent>"
                    f"<contractType>{kind}</contractType></item>")
        xml = ("<response><header><resultCode>000</resultCode></header><body><items>"
               + item("A", "84.95", "50,000", "0", "신규") + item("A", "84.95", "30,000", "0", "갱신")
               + item("A", "84.95", "10,000", "150", " ") + "</items><totalCount>3</totalCount></body></response>")
        rows, total = rent.parse_items(xml, "11680")
        self.assertEqual((total, [(r["deposit"], r["monthly"], r["renewal"]) for r in rows]),
                         (3, [(50000, 0, False), (30000, 0, True), (10000, 150, False)]))
        with self.assertRaises(collect.CollectError):
            rent.parse_items("<r><returnAuthMsg>서비스 접근거부</returnAuthMsg></r>", "11680")
        sales = [("11680", "가동", "A", 84.95, 100000, 5, 2010, "2026-09-01", "중개거래")]
        g = rent.aggregate(rows, sales, ["202609"])
        self.assertEqual(g["gus"]["강남구"]["ratio"], 50.0)          # 갱신 3억은 빼고 5억 ÷ 10억
        self.assertEqual((g["gus"]["강남구"]["jeonse_n"], g["gus"]["강남구"]["wolse_n"], g["renewals"]), (1, 1, 1))

        # 한 단지에 몰린 계약(50건 이상·그 구의 20% 초과)은 뺀다
        def deal(apt, monthly):
            return {"sgg_cd": "11260", "umd": "나동", "apt_name": apt, "area": 59.0, "deal_ym": "202609", "deposit": 20000, "monthly": monthly, "renewal": False}
        g = rent.aggregate([deal("임대단지", 50)] * 60 + [deal(f"B{i}", 50 * (i % 2)) for i in range(40)], [], ["202609"])
        self.assertEqual((g["gus"]["중랑구"]["jeonse_n"], g["gus"]["중랑구"]["wolse_n"]), (20, 20))
        self.assertEqual(g["excluded"], ["중랑구 나동 임대단지 60건"])
        # 계약이 거의 모두 월세인 임대 전용 건물은 비중이 작아도 뺀다
        g = rent.aggregate([deal("임대건물", 50)] * 30 + [deal(f"B{i}", 50 * (i % 2)) for i in range(200)], [], ["202609"])
        self.assertEqual(g["excluded"], ["중랑구 나동 임대건물 30건"])

        with tempfile.TemporaryDirectory() as tmp:
            conn = self._conn(tmp)
            f_json = Path(tmp) / "rent_gu.json"
            with mock.patch.object(rent, "FILE", f_json):
                self.assertIsNone(curiosity.facts_for(conn, "map3d_jeonse", "202610"))       # 자료가 없으면 만들지 않는다
                gus = {name: {"jeonse_n": 100 + i, "wolse_n": 80 + 3 * i, "jeonse_ppp": 1500 + 60 * i, "ratio": 40.0 + i * 1.3,
                              "ratio_homes": 30} for i, (name, _) in enumerate(SEOUL.values())}
                f_json.write_text(_json.dumps({"end_ym": "202610", "rule": rent.RULE, "gus": gus}, ensure_ascii=False), encoding="utf-8")
                for topic in sorted(curiosity.RENT_TOPICS):
                    f = curiosity.facts_for(conn, topic, "202610")
                    self.assertIsNotNone(f, topic)
                    f["topic"] = topic
                    self.assertEqual(curiosity.check(f, curiosity.script(f, "https://x/"), cfg["quality"]["banned_phrases"]), [])
                    self.assertIn("갱신으로 신고된 계약", f["desc"])
                # 1위와 2위가 화면에서 같은 값이면 근소한 차이라고 밝힌다
                names = list(gus)
                gus[names[-2]]["ratio"] = gus[names[-1]]["ratio"] - 0.01
                f_json.write_text(_json.dumps({"end_ym": "202610", "rule": rent.RULE, "gus": gus}, ensure_ascii=False), encoding="utf-8")
                last = curiosity.facts_for(conn, "map3d_jeonse_ratio", "202610")["items"][-1]
                self.assertTrue(last["say"].startswith("근소한 차이로 1위는"), last["say"])
                self.assertIsNone(curiosity.facts_for(conn, "map3d_jeonse", "202611"))       # 다른 기간 자료는 쓰지 않는다
                # 구 하나라도 수집에 실패하면 저장하지 않는다
                f_json.unlink()
                with mock.patch.dict(os.environ, {"DATA_GO_KR_KEY": "test"}), \
                        mock.patch.object(collect, "fetch_month", side_effect=collect.CollectError("HTTP 500")):
                    self.assertIsNone(rent.ensure(conn, cfg, "202610", ["202608", "202609", "202610"], log=lambda *_: None))
                self.assertFalse(f_json.exists())
            conn.close()

    def test_capital_topics(self):
        from pipeline import curiosity, nation
        cfg = load_config()
        rows = {}
        for k in range(20):
            code = f"41{k:03d}"
            rows[code] = [{"apt_name": f"a{k}", "deal_date": f"2026-10-{1 + i % 28:02d}", "dealing_type": "중개거래",
                           "canceled": 0, "deal_ym": "202610", "umd": "동", "area": 84.0 if i % 2 else 59.0,
                           "floor": i, "price": (30000 + k * 4000) * (1.0 if i % 2 else 0.7)} for i in range(70)]
        names = [(c, "경기", f"시{c[-2:]}") for c in rows]
        old = nation.NATION
        nation.NATION = names
        try:
            data = nation.aggregate(rows, ["202610"])
        finally:
            nation.NATION = old
        self.assertEqual(len(data["areas"]), 20)
        self.assertEqual(data["areas"][0]["n84"], 35)
        with tempfile.TemporaryDirectory() as tmp:
            conn = self._conn(tmp)
            load = nation.load
            nation.load = lambda end: data
            try:
                for topic in ("capital_space", "capital_84"):
                    f = curiosity.facts_for(conn, topic, "202610")
                    self.assertIsNotNone(f, topic)
                    f["topic"] = topic
                    self.assertEqual(curiosity.check(f, curiosity.script(f, "https://x/"), cfg["quality"]["banned_phrases"]), [])
                    self.assertEqual(f["items"][0]["label"], "서울 보통")
                nation.load = lambda end: None
                self.assertIsNone(curiosity.facts_for(conn, "capital_space", "202610"))
            finally:
                nation.load = load
            conn.close()

    def test_hidden_top_label_gets_leader(self):
        """강조한 구가 앞 기둥에 가려도 이름이 빠지지 않는다 (지시선으로 옮김)."""
        from pipeline import timelapse3d as T
        r = T.Relief()
        seen = []
        orig = r._label
        r._label = lambda d, gu, *a: (seen.append(gu), orig(d, gu, *a))
        h = {g: 0.2 for g in r.shapes}
        h.update({"강남구": 1.0, "성동구": 0.6, "서초구": 0.7})
        r.draw(h, -0.6, {"강남구", "성동구", "서초구"})
        self.assertTrue({"강남구", "성동구", "서초구"} <= set(seen))


class CarryMediaTest(unittest.TestCase):
    def test_recent_video_kept_on_rebuild(self):
        from datetime import datetime, timezone
        conn = db.connect(":memory:")
        now = datetime.now(timezone.utc).isoformat()
        for slug, created in (("seoul-a-2026-09", now), ("seoul-old-2026-01", "2026-01-01T00:00:00+00:00"),
                              ("seoul-here-2026-09", now)):
            conn.execute("INSERT INTO videos (slug,title,description,tags,seconds,status,created_at,updated_at)"
                         " VALUES (?,?,?,?,?,?,?,?)", (slug, "t", "d", "[]", 30, "uploaded", created, created))
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "media").mkdir()
            (out / "media" / "seoul-here-2026-09.mp4").write_bytes(b"x")
            asked = []
            carried = site._carry_media(conn, {"base_url": "https://ex.github.io"}, out,
                                        fetch=lambda u: asked.append(u) or b"mp4")
            self.assertEqual(carried, ["seoul-a-2026-09"])
            self.assertEqual(asked, ["https://ex.github.io/media/seoul-a-2026-09.mp4"])
            self.assertTrue((out / "media" / "seoul-a-2026-09.mp4").exists())


class DataAsOfTest(unittest.TestCase):
    def test_collect_failure_uses_last_collected_date(self):
        from datetime import datetime, timezone
        from pipeline import run
        conn = db.connect(":memory:")
        conn.execute("INSERT INTO trades (id, sgg_cd, apt_name, area, deal_date, deal_ym, price, collected_at) "
                     "VALUES ('t1', '11350', 'a', 59.9, '2026-10-01', '202610', 1, '2026-11-26T16:10:00+00:00')")
        now = datetime(2026, 11, 28, 1, 30, tzinfo=run.KST)
        self.assertEqual(run.data_as_of(conn, {"errors": []}, now), "2026-11-28")
        failed = {"errors": ["collect: CollectError: API 인증 오류: HTTP 에러"]}
        self.assertEqual(run.data_as_of(conn, failed, now), "2026-11-27")  # UTC 16:10 = KST 다음 날 01:10


class CuriosityTest(unittest.TestCase):
    def test_topics_facts_check_and_frames(self):
        from pipeline import curiosity as q
        from pipeline.regions import SEOUL
        cfg = load_config()
        today = date(2026, 11, 30)
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(list(SEOUL), today=today))
            end = q.default_end(today)
            self.assertEqual(end, "202609")
            self.assertEqual(q._period(end)[1], "2026년 7~9월")
            made = 0
            for t in q.TOPICS + q.GU_TOPICS[:3]:
                f = q.facts_for(conn, t, end)
                if not f:
                    continue
                made += 1
                sc = q.script(f, "https://example.com/")
                self.assertEqual(q.check(f, sc, cfg["quality"]["banned_phrases"]), [], t)  # 숫자는 모두 화면 값에서
                self.assertTrue(sc["title"].endswith("#Shorts"))
                for st in (-1, 0, len(f["items"])):
                    self.assertEqual(q.scene_for(f, st, f["intro"], 3.0, "midnight", "리포트").frame(2.0, .5).size,
                                     (1080, 1920))
                if t == "budget_map":     # 구간마다 칠한 구가 늘고, 마지막 카드는 상한을 넘는 구
                    counts = [len(i["gus"]) for i in f["items"][:-1]]
                    self.assertEqual(counts, sorted(counts))
                    self.assertTrue(f["items"][-1]["over"])
                    self.assertFalse(set(f["items"][-1]["over"]) & set(f["items"][-2]["gus"]))
                if t.startswith(("priciest", "cheapest", "top_deals")):
                    self.assertEqual([i["rank"] for i in f["items"]], ["5위", "4위", "3위", "2위", "1위"])
            self.assertGreater(made, 0)
            # 근거 없는 숫자는 걸러낸다
            f = q.facts_for(conn, "top_deals", end)
            f["outro"] = "1위 가격이 999억이면 어떨까요?"
            self.assertTrue(q.check(f, q.script(f, "https://example.com/"))[0].startswith("outro"))
            # 간격: 최근 특집이 있으면 만들지 않는다
            conn.execute("INSERT INTO videos (slug, title, description, tags, seconds, status, created_at, updated_at)"
                         " VALUES ('seoul-q-budget-1-202609', '', '', '[]', 1, 'uploaded', ?, ?)",
                         (db.now_iso(), db.now_iso()))
            cfg2 = dict(cfg, shorts=dict(cfg["shorts"], curiosity_every_days=2))
            self.assertIsNone(q.produce_due(conn, cfg2, Path(tmp), today))
            # 구 리포트가 없는 날(fill_gap)도 하루 한 편까지만
            self.assertIsNone(q.produce_due(conn, cfg2, Path(tmp), today, fill_gap=True))
            # 하루가 지났으면 간격(2일) 전이어도 fill_gap 이면 만든다
            kst = timezone(timedelta(hours=9))
            yday = datetime.now(kst).date() - timedelta(days=1)
            conn.execute("UPDATE videos SET created_at=? WHERE slug='seoul-q-budget-1-202609'",
                         (datetime(yday.year, yday.month, yday.day, 12, tzinfo=kst).isoformat(),))
            orig, q.produce = q.produce, lambda *a, **k: "made"
            try:
                self.assertIsNone(q.produce_due(conn, cfg2, Path(tmp), today))
                self.assertEqual(q.produce_due(conn, cfg2, Path(tmp), today, fill_gap=True), "made")
                # 12-23: 전날 늦은 실행(23:59 KST)의 특집이 18시간 전이어도 날짜가 바뀌었으면 만든다
                conn.execute("UPDATE videos SET created_at=? WHERE slug='seoul-q-budget-1-202609'",
                             (datetime(yday.year, yday.month, yday.day, 23, 59, tzinfo=kst).isoformat(),))
                self.assertEqual(q.produce_due(conn, cfg2, Path(tmp), today, fill_gap=True), "made")
            finally:
                q.produce = orig
            # 주제 순서: 달이 바뀌어도 이미 만든 주제(budget_1)는 맨 뒤로
            order = q.topic_order(conn)
            self.assertEqual(order[len(q.TOPICS) - 1], "budget_1")
            self.assertEqual(order[:4], ["money_area", "same_home_gap", "first_floor", "price_quiz"])   # 12-13 관점 주제
            # 서울 전체 편(10억으로 몇 평)이 나간 뒤에는 구별 편과 번갈아
            add = ("INSERT INTO videos (slug, title, description, tags, seconds, status, created_at, updated_at)"
                   " VALUES (?, '', '', '[]', 1, 'uploaded', ?, ?)")
            conn.execute(add, ("seoul-q-money-area-202609", "2099-01-01", ""))
            self.assertEqual(q.topic_order(conn)[0], q.GU_TOPICS[0])
            conn.execute(add, (q.slug_for(q.GU_TOPICS[0], "202609"), "2099-01-02", ""))
            self.assertIn(q.topic_order(conn)[0], q.GU_TOPICS)   # 12-27: 구별 편 2편 연속까지
            conn.execute(add, (q.slug_for(q.GU_TOPICS[1], "202609"), "2099-01-03", ""))
            self.assertEqual(q.topic_order(conn)[0], "same_home_gap")
            conn.close()
        self.assertEqual(q.slug_for("budget_1", "202609"), "seoul-q-budget-1-202609")


class AnglesTest(unittest.TestCase):
    """12-13 관점 주제: 같은 집 가격 차이·10억 크기 계산."""
    def row(self, apt, price, floor=10, kind="중개거래", area=84.9):
        return ("11350", "상계동", apt, area, price, floor, 2000, "2026-10-01", kind)

    def test_gaps_exclude_direct_and_outliers(self):
        from pipeline import curiosity as q
        rows = [self.row("가", p) for p in (100000, 101000, 102000, 103000, 110000)]
        rows += [self.row("가", 60000), self.row("가", 200000), self.row("가", 99000, kind="직거래")]   # 특수 거래로 보고 뺌
        rows += [self.row("나", 90000), self.row("나", 120000)]                                          # 거래 수 부족
        gaps = q._gaps(rows)
        self.assertEqual([(g["apt"], g["lo"], g["hi"], g["n"]) for g in gaps], [("가", 100000, 110000, 5)])

    def test_pyeong_for_money(self):
        from pipeline import curiosity as q
        self.assertAlmostEqual(q._pyeong_for([self.row("가", 50000, area=q.PYEONG * 10)]), 20.0)   # 평당 5천만원 → 20평


class BudgetMapTest(unittest.TestCase):
    def test_budget_map_tiers_and_frames(self):
        from pipeline import curiosity as q
        from pipeline.regions import SEOUL
        today = date(2026, 11, 30)
        codes = list(SEOUL)
        rows = make_trades(codes, today=today)
        for r in rows:              # 구마다 가격 수준을 6억대~30억대로 벌려 여러 구간이 생기게 한다
            r["price"] = int(r["price"] / 127000 * (60000 + codes.index(r["sgg_cd"]) * 10000))
        conn = db.connect(":memory:")
        db.upsert_trades(conn, rows)
        f = q.facts_for(conn, "budget_map", "202609")
        self.assertIsNotNone(f)
        counts = [len(i["gus"]) for i in f["items"][:-1]]
        self.assertEqual(counts, sorted(counts))
        self.assertTrue(f["items"][-1]["over"])
        self.assertFalse(set(f["items"][-1]["over"]) & set(f["items"][-2]["gus"]))
        self.assertEqual(len(f["items"][-2]["gus"]) + len(f["items"][-1]["over"]) + len(f["missing"]), 25)
        cfg = load_config()
        self.assertEqual(q.check(f, q.script(f, "https://example.com/"), cfg["quality"]["banned_phrases"]), [])
        self.assertIn("OpenStreetMap", q.script(f, "https://example.com/")["description"])   # ODbL 출처 표기
        for st in (-1, 0, 2, len(f["items"])):
            sc = q.scene_for(f, st, f["intro"], 3.0, "ember", "리포트")
            self.assertIsInstance(sc, q.MapScene)
            self.assertEqual(sc.frame(0.5, .5).size, (1080, 1920))
        conn.close()


class PriceQuizTest(unittest.TestCase):
    def test_quiz_facts_check_and_countdown(self):
        from pipeline import curiosity as q
        from pipeline.regions import SEOUL
        codes = list(SEOUL)
        rows = make_trades(codes, today=date(2026, 11, 30))
        for r in rows:              # 구마다 가격 수준을 벌려 싼·중간·비싼 단지가 갈리게 한다
            r["price"] = int(r["price"] / 127000 * (60000 + codes.index(r["sgg_cd"]) * 10000))
        conn = db.connect(":memory:")
        db.upsert_trades(conn, rows)
        f = q.facts_for(conn, "price_quiz", "202609")
        self.assertIsNotNone(f)
        qs = [it for it in f["items"] if it.get("quiz")]
        ans = [it for it in f["items"] if it.get("answer")]
        self.assertEqual((len(qs), len(ans)), (3, 3))
        self.assertTrue(all(it["value"] == "?" and it["pause"] == q.QUIZ_PAUSE for it in qs))
        self.assertTrue(all(it["value"] not in qs[k]["say"] for k, it in enumerate(ans)))   # 문제에서 답을 말하지 않음
        self.assertEqual(len({it["place"].split()[0] for it in ans}), 3)                   # 서로 다른 구
        cfg = load_config()
        self.assertEqual(q.check(f, q.script(f, "https://example.com/"), cfg["quality"]["banned_phrases"]), [])
        sc = q.scene_for(f, 0, qs[0]["say"], 8.0, "midnight", "리포트")
        self.assertIsInstance(sc, q.QuizScene)
        self.assertNotEqual(sc.frame(4.0, .5).tobytes(), sc.frame(6.5, .5).tobytes())   # 카운트다운이 움직임
        for st in (-1, 1, len(f["items"])):
            self.assertEqual(q.scene_for(f, st, "자막", 3.0, "ember", "리포트").frame(2.0, .5).size, (1080, 1920))
        conn.close()


class NationTest(unittest.TestCase):
    def test_aggregate_dedupe_bulk_and_topics(self):
        import json as _json
        from unittest import mock
        from pipeline import curiosity as q, nation
        from pipeline.regions import NATION, SEOUL
        self.assertEqual(len({c for c, _, _ in NATION}), len(NATION))           # 코드 중복 없음
        self.assertTrue(all(c[:2] not in ("11",) for c, _, _ in NATION))        # 서울은 따로 수집

        def row(apt, price, date_="2026-08-03", area=84.0, floor=5, dong="백현동", kind="중개거래"):
            return {"umd": dong, "apt_name": apt, "area": area, "floor": floor, "deal_date": date_,
                    "deal_ym": date_[:7].replace("-", ""), "price": price, "canceled": 0, "dealing_type": kind}
        same = row("판교푸르지오", 200000)
        rows = {"41135": [same, row("판교푸르지오", 190000, floor=7)] + [row("A", 100000, floor=i) for i in range(5)],
                "41590": [], "41591": [dict(same, umd="백현동")],                # 후보 코드에 같은 거래 → 한 번만
                "41290": [row("신축", 50000, kind="직거래", floor=i, dong="중앙동") for i in range(6)]}  # 일괄 매각
        names = dict((c, (s, n)) for c, s, n in NATION)
        self.assertEqual(names["41135"], ("경기", "성남시 분당구"))
        with mock.patch.object(nation, "NATION", NATION + [("41591", "경기", "성남시 분당구")]):
            agg = nation.aggregate(rows, ["202608"])
        self.assertIn("41590", agg["codes_empty"])
        self.assertEqual(agg["trades"], 7)                                      # 2 + 5, 중복 1건·일괄 6건 제외
        self.assertFalse(any(d["umd"] == "중앙동" for d in agg["dongs"]))

        today = date(2026, 11, 30)
        with tempfile.TemporaryDirectory() as tmp:
            conn = db.connect(Path(tmp) / "t.db")
            db.upsert_trades(conn, make_trades(list(SEOUL), today=today))
            end = q.default_end(today)
            dongs = [{"sido": s, "name": n, "umd": f"{n}동{i}", "ppp": 9000 - i * 10 - k * 100, "n": 20}
                     for k, (c, s, n) in enumerate(NATION[:80]) for i in range(2)]
            data = {"end_ym": end, "areas": [], "dongs": sorted(dongs, key=lambda d: -d["ppp"]), "trades": 3200,
                    "codes_with_data": [c for c, _, _ in NATION[:80]], "codes_empty": [c for c, _, _ in NATION[80:]]}
            f = Path(tmp) / "nation_dong.json"
            f.write_text(_json.dumps(data, ensure_ascii=False), encoding="utf-8")
            cfg = load_config()
            with mock.patch.object(nation, "FILE", f):
                self.assertIsNotNone(nation.load(end))
                with mock.patch.object(nation, "NATION", NATION[1:]):          # 코드 목록이 바뀌면 다시 모은다
                    self.assertIsNone(nation.load(end))
                for t in ("outside_seoul_dong", "metro_dong"):
                    fx = q.facts_for(conn, t, end)
                    self.assertIsNotNone(fx, t)
                    self.assertEqual(q.check(fx, q.script(fx, "https://example.com/"), cfg["quality"]["banned_phrases"]), [])
                    self.assertEqual(fx["items"][-1]["rank"], "1위")
                metro = q.facts_for(conn, "metro_dong", end)
                self.assertTrue(all(it["label"].split()[0] in {"부산", "대구", "광주", "대전", "울산"} for it in metro["items"]))
                self.assertIsNone(q.facts_for(conn, "outside_seoul_dong", "202512"))   # 기간이 다르면 쓰지 않음
            conn.close()

    def test_bulk_filter(self):
        from pipeline import curiosity as q
        r = lambda apt, d, kind: ("11110", "동", apt, 20.0, 10000, 3, 2026, d, kind)  # noqa: E731
        rows = [r("신축", "2026-07-09", "직거래")] * 6 + [r("신축", "2026-07-10", "직거래"), r("구축", "2026-07-09", "중개거래")]
        self.assertEqual(len(q._drop_bulk(rows)), 2)


class TikTokPriorityTest(unittest.TestCase):
    def test_specials_first_and_no_repeat_kind(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("tiktok_prepare", Path(__file__).resolve().parents[1] / "scripts" / "tiktok_prepare.py")
        t = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(t)
        self.assertEqual(t._kind("seoul-q-budget-1-202610"), "seoul-q-budget-1")
        self.assertEqual(t._kind("seoul-3d-202610"), "seoul-3d")
        rows = [{"slug": "seoul-mapo-2026-09", "variant": "{}"},
                {"slug": "seoul-3d-202610", "variant": '{"format": "timelapse3d"}'},
                {"slug": "seoul-gangnam-2026-09", "variant": None}]
        self.assertEqual([r["slug"] for r in sorted(rows, key=t._priority)],
                         ["seoul-3d-202610", "seoul-mapo-2026-09", "seoul-gangnam-2026-09"])
        # 12-11부터 TikTok에는 특집만 (구 리포트는 TIKTOK_REGIONAL=True일 때만)
        self.assertEqual([r["slug"] for r in rows if t._eligible(r)], ["seoul-3d-202610"])


class CaptionCueTest(unittest.TestCase):
    def test_cue_times_follow_words(self):
        import json
        from pipeline import tts
        from pipeline.curiosity import _spoken
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "0.mp3"
            caps = ["강남구는 8.1평,", "전용 26.8㎡입니다.", "8~10월 기준."]
            self.assertIsNone(tts.cue_times(caps, audio))                       # 낱말 시각 없음 → 글자 수 비례 유지
            marks = [[0.1, 0.7, "강남구는"], [0.8, 1.0, "8.1평"], [2.0, 0.4, "전용"], [2.4, 1.9, "26.8제곱미터입니다"],
                     [5.0, 1.4, "8월부터 10월"], [6.5, 0.4, "기준"]]
            tts._marks_file(audio).write_text(json.dumps(marks, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(tts.cue_times(caps, audio, _spoken), [0.0, 2.0, 5.0])
            odd = [[0.1, 0.27, "문"], [0.37, 0.59, "제 1. 도"], [1.14, 0.47, "1. 도봉구"], [1.62, 0.34, "한양"],
                   [1.97, 0.23, "2"], [2.35, 0.97, "35제곱미터"], [3.34, 0.8, "13층"]]       # 실제 응답: 낱말이 겹쳐 옴
            caps2 = ["문제 1. 도봉구 한양2,", "35㎡ 13층"]
            tts._marks_file(audio).write_text(json.dumps(odd, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(tts.cue_times(caps2, audio, _spoken), [0.0, 2.35])
            self.assertIsNone(tts.cue_times(["다른 글"], audio))                # 글이 다르면 쓰지 않는다
            tts.speak("시험", audio, "silent", "")
            self.assertFalse(tts._marks_file(audio).exists())                   # 다른 음성에 옛 시각을 쓰지 않는다

    def test_short_tail_joins_previous_caption(self):
        from pipeline.motion import _chunks
        self.assertEqual(_chunks("문제 1. 도봉구 한양2, 35㎡ 13층, 1988년 준공.", 16), ["문제 1. 도봉구 한양2,", "35㎡ 13층, 1988년 준공."])

    def test_level_raises_quiet_audio(self):
        import subprocess
        from pipeline import render
        with tempfile.TemporaryDirectory() as tmp:
            for name, src in (("tone", "sine=f=440:d=4"), ("mute", "anullsrc=r=44100:cl=mono")):
                out = Path(tmp) / f"{name}.mp4"
                subprocess.run([render.FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=s=64x64:d=4",
                                "-f", "lavfi", "-i", src, "-t", "4", "-pix_fmt", "yuv420p", str(out)], check=True)
                render.level(out)
                got = render.loudness(out)
                if name == "mute":
                    self.assertIsNone(got)
                else:
                    self.assertAlmostEqual(got[0], render.LOUDNESS, delta=1.0)
                    self.assertLess(got[1], -0.9)


class BuildYearTest(unittest.TestCase):
    def test_mode_not_latest(self):
        from pipeline.analyze import _build_year
        rows = [{"build_year": 2023}] * 3 + [{"build_year": 2025}] * 2 + [{"build_year": None}]
        self.assertEqual(_build_year(rows), "2023년")
        self.assertEqual(_build_year([{"build_year": None}]), "정보 없음")


class TailSilenceTest(unittest.TestCase):
    """대기열 23: 장면 음성 끝 무음을 정해진 만큼만 남긴다 (앞부분·말소리는 그대로)."""

    def _tone(self, path, speech, silence):
        import subprocess
        from pipeline import tts
        subprocess.run([tts.FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"sine=frequency=440:duration={speech}", "-af", f"apad=pad_dur={silence}",
                        "-c:a", "libmp3lame", "-q:a", "2", str(path)], check=True)

    def test_trims_tail_only(self):
        from pipeline import tts
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.mp3"
            self._tone(p, 1.5, 0.9)
            self.assertGreater(tts.duration(p), 2.3)
            secs = tts.trim_tail(p, 0.25)
            self.assertAlmostEqual(secs, 1.75, delta=0.1)
            self.assertAlmostEqual(tts.trim_tail(p, 0.25), secs, delta=0.03)   # 이미 짧으면 그대로

    def test_keeps_short_tail_and_off(self):
        from pipeline import tts
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "b.mp3"
            self._tone(p, 1.5, 0.2)
            before = tts.duration(p)
            self.assertAlmostEqual(tts.trim_tail(p, 0.25), before, delta=0.01)
            self.assertAlmostEqual(tts.trim_tail(p, 0.0), before, delta=0.01)


class TopRatioTest(unittest.TestCase):
    def test_fills_ratio_for_old_facts(self):
        f = analyze.with_top_ratio({"top_price": "12억 4,000만원", "median_price": "5억 9,000만원"})
        self.assertEqual(f["top_vs_median"], "2.1배")
        self.assertEqual(analyze.with_top_ratio({"top_vs_median": "3.0배"})["top_vs_median"], "3.0배")
        self.assertNotIn("top_vs_median", analyze.with_top_ratio({"top_price": "?", "median_price": "1억원"}))
