"""Offline tests for the 1688 parsers and reference resolvers.

    python -m pytest one_six_eight_eight/test_parsers.py -q

Fixtures are real answers of www.1688.com captured 2026-12-10 through the
package's own fetch.py (one_six_eight_eight/fixtures/; parsers.py's
docstring lists them). No network.
"""
import gzip
import json
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from one_six_eight_eight import parsers as P, refs  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    path = os.path.join(FX, name)
    opener = gzip.open if name.endswith(".gz") else open
    with opener(path, "rt", encoding="utf-8") as f:
        text = f.read()
    return json.loads(text) if ".json" in name else text


def all_keys(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, inner in value.items():
            found.add(key)
            all_keys(inner, found)
    elif isinstance(value, list):
        for inner in value:
            all_keys(inner, found)
    return found


def all_texts(value, found=None):
    found = [] if found is None else found
    if isinstance(value, dict):
        for inner in value.values():
            all_texts(inner, found)
    elif isinstance(value, list):
        for inner in value:
            all_texts(inner, found)
    elif isinstance(value, str):
        found.append(value)
    return found


# ---- refs -------------------------------------------------------------------------------

@pytest.mark.parametrize("value", [
    "787646790056",
    " 787646790056 ",
    "https://detail.1688.com/offer/787646790056.html",
    "https://detail.1688.com/offer/787646790056.html?spm=a26352.13672862&skuId=1",
    "http://m.1688.com/offer/787646790056.html",
    "detail.1688.com/offer/787646790056.html",
    "//detail.1688.com/offer/787646790056.html",
    "https://detail.m.1688.com/page/index.html?offerId=787646790056",
    "https://s.1688.com/selloffer/similar_search.html?offerIds=787646790056&scene=similar_search",
])
def test_resolve_product(value):
    assert refs.resolve_product(value) == "787646790056"


@pytest.mark.parametrize("value", ["", "abc", "12345", "https://www.alibaba.com/offer/787646790056.html",
                                   "https://www.1688.com/", "https://detail.1688.com/offer/abc.html"])
def test_resolve_product_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_product(value)


@pytest.mark.parametrize("value,expected", [
    ("b2b-221777946497387d9e", "b2b-221777946497387d9e"),
    ("shengdecn", "shengdecn"),
    ("https://sale.1688.com/factory/card.html?__existtitle__=1&memberId=b2b-221777946497387d9e", "b2b-221777946497387d9e"),
    ("https://m.1688.com/winport/b2b-221777946497387d9e.html?__existtitle__=1", "b2b-221777946497387d9e"),
    ("https://www.1688.com/factory/b2b-221777946497387d9e.html", "b2b-221777946497387d9e"),
    ("https://winport.m.1688.com/page/index.html?memberId=shengdecn", "shengdecn"),
])
def test_resolve_supplier(value, expected):
    assert refs.resolve_supplier(value) == expected


@pytest.mark.parametrize("value", ["", "兴创五金塑胶", "https://example.com/?memberId=shengdecn", "https://www.1688.com/"])
def test_resolve_supplier_rejects(value):
    with pytest.raises(ValueError):
        refs.resolve_supplier(value)


def test_resolve_supplier_says_why_a_shop_address_is_refused():
    with pytest.raises(ValueError) as error:
        refs.resolve_supplier("https://shengdecn.1688.com/page/offerlist.htm")
    assert "member id" in str(error.value)


def test_resolve_category():
    assert refs.resolve_category("1044714") == "1044714"
    assert refs.resolve_category("https://s.1688.com/selloffer/offer_search.htm?postCategoryId=1044714") == "1044714"
    for bad in ("", "abc", "https://example.com/?postCategoryId=1", "https://s.1688.com/selloffer/offer_search.htm"):
        with pytest.raises(ValueError):
            refs.resolve_category(bad)


def test_resolve_attributes_joins_the_tokens_as_the_filter_bar_does():
    assert refs.resolve_attributes("10027621:109098") == "10027621:109098"
    assert refs.resolve_attributes(" 10027621:109098, 10027633:11175202 ,10027621:109098") == \
        "10027621:109098;10027633:11175202"
    for bad in ("", "abc", "10027621", "10027621:abc", ",".join(f"1:{n}" for n in range(11))):
        with pytest.raises(ValueError):
            refs.resolve_attributes(bad)


def test_resolve_provinces_and_city():
    assert refs.resolve_provinces("广东") == "广东"
    assert refs.resolve_provinces("Guangdong, zhejiang ,广东") == "广东,浙江"
    assert refs.resolve_provinces("inner-mongolia") == "内蒙古"
    assert refs.resolve_city("义乌市") == "义乌市"
    for bad in ("Atlantis", "", "广东,Atlantis"):
        with pytest.raises(ValueError):
            refs.resolve_provinces(bad)
    for bad in ("Shenzhen", ""):
        with pytest.raises(ValueError):
            refs.resolve_city(bad)


def test_links():
    assert refs.product_link("787646790056") == "https://detail.1688.com/offer/787646790056.html"
    assert refs.supplier_link("b2b-1") == "https://sale.1688.com/factory/card.html?memberId=b2b-1"
    assert refs.product_link(None) is None and refs.supplier_link(None) is None


# ---- small readers ----------------------------------------------------------------------

def test_small_readers():
    assert P._percent("58%") == 58 and P._percent("40.82%") == 40.82 and P._percent(None) is None
    assert P._link("//img.alicdn.com/a.jpg") == "https://img.alicdn.com/a.jpg"
    assert P._link("http://shop.1688.com") == "https://shop.1688.com"
    assert P._image("img/ibank/a.jpg") == "https://cbu01.alicdn.com/img/ibank/a.jpg"
    assert P._image("/img/ibank/a.jpg") == "https://cbu01.alicdn.com/img/ibank/a.jpg"
    assert P._bare_link("http://shop53220ign48313.1688.com?tracelog=p4p") == "https://shop53220ign48313.1688.com"
    assert P._site_time("2026-10-11 12:43:14") == "2026-10-11T04:43:14Z"       # China time is UTC+8
    assert P._site_time(1765964967000) == "2025-12-17T09:49:27Z"
    assert P._site_time(None) is None
    assert P._site_date("2025年12月18日") == "2025-12-18"
    assert P._site_date("2025.12") == "2025-12"
    assert P._site_date("长期") is None
    assert P._bool("Y") is True and P._bool("N") is False and P._bool("") is None and P._bool(True) is True
    assert P._variant_text("颜色#3B透明#3A适用型号#3Biphone12#7C颜色#3B黑色") == ["颜色: 透明, 适用型号: iphone12", "颜色: 黑色"]
    assert P._variant_text(None) == []


def test_row_price_tiers():
    tiers = P._row_price_tiers([{"quantity": "1~499个", "value": "1.98"}, {"quantity": "500~9998个", "value": "1.50"},
                                {"quantity": "≥9999个", "value": "1.30"}])
    assert tiers == [
        {"min_quantity": 1, "max_quantity": 499, "unit": "个", "price": 1.98},
        {"min_quantity": 500, "max_quantity": 9998, "unit": "个", "price": 1.5},
        {"min_quantity": 9999, "max_quantity": None, "unit": "个", "price": 1.3},
    ]
    assert P._row_price_tiers(None) == []


# ---- lists ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def search():
    return P.parse_list(fixture("search_page2.json.gz"), 2)


def test_search_page(search):
    rows = search["results"]
    assert len(rows) == 60
    assert search["pagination"] == {"page": 2, "items_per_page": 60, "total_pages": 34, "total_count": 2000}
    assert search["has_matches"] is True
    ads = [row for row in rows if row["is_ad"]]
    assert 0 < len(ads) < 60                      # sponsored rows are kept and flagged
    assert len({row["id"] for row in rows}) >= 55
    for row in rows:
        assert row["id"].isdigit() and row["link"] == f"https://detail.1688.com/offer/{row['id']}.html"
        assert row["title"] and "<" not in row["title"]          # the <font color=red> marks are gone
        assert isinstance(row["price"], (int, float)) and row["currency"] == "CNY"
        assert row["image"].startswith("https://")
        assert row["supplier"]["member_id"] and row["supplier"]["link"].endswith(row["supplier"]["member_id"])
        assert isinstance(row["is_ad"], bool)
        assert not any(tag.startswith("回头率") for tag in row["tags"])
    assert any(row["price_tiers"] for row in rows)
    assert sum(1 for row in rows if row["sold_text"]) >= 50 and any(row["min_order_quantity"] for row in rows)
    assert any(row["supplier"]["repeat_buyer_rate"] for row in rows)
    assert any(row["location"]["province"] and row["location"]["city"] for row in rows)
    assert any(row["promotions"] for row in rows)


def test_search_row_keys_are_stable(search):
    keys = [tuple(row) for row in search["results"]]
    assert len(set(keys)) == 1
    assert list(search["results"][0])[:4] == ["id", "title", "link", "image"]


def test_search_sorted_by_price():
    parsed = P.parse_list(fixture("search_price_asc.json.gz"), 1)
    prices = [row["price"] for row in parsed["results"] if not row["is_ad"]]
    assert len(prices) >= 30 and min(prices) >= 10          # min_price=10 was asked
    # the site sorts by its own price, which is not always the one it shows: most rows are in order
    in_order = sum(1 for a, b in zip(prices, prices[1:]) if a <= b)
    assert in_order >= 0.8 * (len(prices) - 1)


def test_search_without_a_match_returns_no_rows():
    parsed = P.parse_list(fixture("search_no_match.json.gz"), 1)
    assert parsed["results"] == []
    assert parsed["has_matches"] is False
    assert parsed["pagination"]["total_count"] == 0 and parsed["pagination"]["total_pages"] == 0


def test_search_past_the_end_is_an_empty_page():
    parsed = P.parse_list(fixture("search_past_end.json"), 35)
    assert parsed["results"] == []
    assert parsed["pagination"]["total_pages"] == 34


def test_refusal_answers_carry_their_code():
    assert P.answer_code(fixture("search_sign_in.json")) == 5503
    assert P.parse_list(fixture("search_sign_in.json"), 5) is None
    assert P.answer_code(fixture("search_bad_keyword.json")) == 5401
    assert P.answer_code(fixture("image_search_bad_id.json")) == 4
    assert P.answer_code(None) is None


def test_category_list_skips_the_no_match_cell():
    parsed = P.parse_list(fixture("category_products.json.gz"), 1, stop_at_no_match=False)
    assert len(parsed["results"]) >= 40
    assert all(row["id"] for row in parsed["results"])
    assert parsed["pagination"]["total_count"] == 2000


def test_unknown_category_has_no_list():
    assert P.parse_list(fixture("category_unknown.json"), 1, stop_at_no_match=False) is None


def test_image_list():
    parsed = P.parse_image_list(fixture("image_search_page1.json.gz"), 1)
    assert len(parsed["results"]) == 60
    assert parsed["pagination"]["items_per_page"] == 60 and parsed["pagination"]["total_pages"] == 12
    assert 600 <= parsed["pagination"]["total_count"] <= 800
    assert parsed["matched_image"].startswith("https://cbu01.alicdn.com/")
    assert isinstance(parsed["suggested_keywords"], list)
    assert any(row["sold_count"] for row in parsed["results"])
    assert all(row["min_order_quantity"] for row in parsed["results"])      # "1件起批"
    assert any(row["attributes"] for row in parsed["results"])
    assert any(row["supplier"]["repeat_buyer_rate"] for row in parsed["results"])      # written as a tag on these rows
    assert not any(tag.startswith("回头率") for row in parsed["results"] for tag in row["tags"])
    assert any(row["is_ad"] for row in parsed["results"])


def test_image_list_past_the_end_and_refused_id():
    parsed = P.parse_image_list(fixture("image_search_past_end.json"), 13)
    assert parsed["results"] == [] and parsed["pagination"]["total_count"] == 0
    assert P.parse_image_list(fixture("image_search_bad_id.json"), 1) is None


def test_similar_list():
    parsed = P.parse_image_list(fixture("similar_page1.json.gz"), 1)
    assert len(parsed["results"]) == 60
    assert parsed["matched_image"].endswith(".jpg")


# ---- filters, suggestions, categories ---------------------------------------------------

def test_filters():
    filters = P.parse_filters(fixture("filters.json"))
    assert [s["value"] for s in filters["sorts"]] == ["relevance", "sales", "price_asc", "price_desc"]
    switches = {(s["param"], s["value"]) for s in filters["switches"]}
    assert {("merchant_type", "super_factory"), ("merchant_type", "source_flagship"), ("merchant_type", "power_merchant"),
            ("business_type", "manufacturer"), ("business_type", "wholesaler"), ("free_shipping", "true"),
            ("dropshipping", "true"), ("ships_in_48h", "true"), ("new_arrivals", "true"),
            ("one_per_supplier", "true")} <= switches
    assert len(filters["attributes"]) >= 5
    for group in filters["attributes"]:
        assert group["name"] and group["values"]
        for value in group["values"]:
            assert value["name"] and refs.ATTRIBUTE_PAIR_RE.match(value["token"])
    provinces = {p["name"]: p["cities"] for p in filters["provinces"]}
    assert "广州" in provinces["广东"] and provinces["北京"] == []
    assert set(provinces) <= set(refs.PROVINCES.values())      # every province the site offers is one the schema takes
    assert {"name": "江浙沪", "provinces": ["江苏", "浙江", "上海"]} in filters["regions"]
    assert len(filters["price_bands"]) == 3 and filters["price_bands"][0]["buyers_share"] > 0
    assert filters["price_bands"][-1]["max_price"] is None
    assert len(filters["related_searches"]) == 10


def test_filters_of_an_empty_answer():
    filters = P.parse_filters({})
    assert filters == {"sorts": [], "attributes": [], "switches": [], "regions": [], "provinces": [], "price_bands": [],
                       "related_searches": []}


def test_suggestions():
    suggestions = P.parse_suggestions(fixture("suggestions.json"))
    assert len(suggestions) == 14 and all("瑜伽" in s for s in suggestions)
    assert P.parse_suggestions({}) == [] and P.parse_suggestions(None) == []


def test_categories():
    tree = P.parse_categories(fixture("categories.json.gz"))
    assert P.count_categories(tree) == (52, 1358, 10853)
    top = tree[0]
    assert list(top) == ["id", "name", "icon", "children"]
    assert top["id"].isdigit() and top["icon"].startswith("https://")
    assert list(top["children"][0]) == ["id", "name", "children"]
    assert list(top["children"][0]["children"][0]) == ["id", "name"]
    ids = P.category_ids(tree)
    assert ids["1044714"] == "瑜伽垫"
    assert P.parse_categories({}) == []


# ---- reviews ----------------------------------------------------------------------------

def test_rating_summary():
    summary = P.parse_rating_summary(fixture("rating_summary.json"))
    assert summary["rating"] == 4.9 and summary["positive_rate"] == 96.4
    assert summary["reviews_count"] == summary["positive_count"] + summary["neutral_count"] + summary["negative_count"]
    assert summary["with_photos_count"] > 0 and summary["on_time_shipping_rate"] == 98 and summary["refund_rate"] == 0
    assert summary["tags"] and all(tag["name"] and tag["count"] > 0 for tag in summary["tags"])
    assert P.parse_rating_summary(fixture("rating_summary_unknown.json")) is None
    assert P.parse_rating_summary(None) is None


def test_summary_tabs():
    tabs = P.summary_tabs(fixture("rating_summary.json"))
    assert tabs["全部"][0] == "common" and tabs["全部"][1] > 700
    assert tabs["最新"][0] == "common"                       # the site writes this tab as "最新#0"
    assert any(kind == "impr" for kind, _count in tabs.values())
    assert P.summary_tabs(fixture("rating_summary_unknown.json")) == {}


def test_reviews():
    reviews = P.parse_reviews(fixture("reviews_page1.json"))
    assert len(reviews) == 10
    for review in reviews:
        assert review["id"].isdigit() and 1 <= review["rating"] <= 5
        assert review["created_at"].endswith("Z")
        assert "#3B" not in " ".join(review["variants"])
        # the site masks a buyer's name, or writes "anonymous purchase"
        assert "*" in review["reviewer"]["name"] or review["reviewer"]["name"] == "匿名购买"
        assert set(review) == set(reviews[0]) and "products" not in review
    with_photos = P.parse_reviews(fixture("reviews_with_photos.json"))
    assert all(review["images"] and review["images"][0].startswith("https://") for review in with_photos)
    assert len(P.parse_reviews(fixture("reviews_last_page.json"))) == 8
    assert P.parse_reviews(fixture("reviews_system_error.json")["data"]) == []


# ---- the product page -------------------------------------------------------------------

@pytest.fixture(scope="module")
def mat():
    return P.parse_product(fixture("product_787646790056.html.gz"), "787646790056")


@pytest.fixture(scope="module")
def film():
    return P.parse_product(fixture("product_724823650158.html.gz"), "724823650158")


def test_quote_bare_keys():
    assert json.loads(P._quote_bare_keys('{"a":{6159638056578:1.05,12:"x,3:y"},"b":[{7:1}]}')) == \
        {"a": {"6159638056578": 1.05, "12": "x,3:y"}, "b": [{"7": 1}]}


def test_product_priced_per_variant(mat):
    assert mat["id"] == "787646790056" and mat["link"] == "https://detail.1688.com/offer/787646790056.html"
    assert mat["title"] and mat["currency"] == "CNY" and mat["unit"] == "块"
    assert mat["is_priced_per_variant"] is True and mat["price_tiers"] == []
    assert mat["price"] == 26 and mat["price_max"] == 57
    assert mat["category_id"] == "1044714" and mat["top_category_id"] == "18"
    assert isinstance(mat["sold_count"], int) and isinstance(mat["stock"], int)      # the exact numbers the data carries
    assert mat["sold_text"].startswith("已售") and mat["sold_everywhere_text"].startswith("全网销量")
    assert mat["shipping"]["fee_note"] == "低于均值" and mat["supplier"]["rating"]["recent_count"] > 0
    assert len(mat["images"]) >= 5 and mat["video"] is None
    assert [v["name"] for v in mat["variants"]] == ["颜色", "规格"]
    assert len(mat["skus"]) == 84
    for sku in mat["skus"]:
        assert sku["id"].isdigit() and len(sku["options"]) == 2 and "&gt;" not in "".join(sku["options"])
        assert 26 <= sku["price"] <= 57 and isinstance(sku["stock"], int)
        assert sku["weight_g"] > 0
    assert {"name": "材质", "value": "TPE"} in mat["attributes"]
    assert mat["shipping"]["ships_from"] == "福建省福州市" and mat["shipping"]["ships_within_days"] == 2
    assert mat["services"] and "<" not in mat["services"][0]["description"]
    # the page's review block is the shop's (43,257 reviews for a product sold 1,350 times): it sits under supplier
    assert "rating" not in mat
    assert mat["supplier"]["rating"]["rating"] == 5 and mat["supplier"]["rating"]["reviews_count"] > 1000
    assert mat["supplier"]["member_id"] == "shengdecn" and mat["supplier"]["login_id"] == "shengdecn"
    assert mat["supplier"]["name"] == "福清胜德智造科技有限公司" and mat["supplier"]["kind"] == "factory"
    assert mat["supplier"]["service_score"] == 4.5
    assert mat["description_link"].startswith("https://itemcdn.tmall.com/")
    assert P.seller_of(mat) == ("shengdecn", mat["images"][0])


def test_product_priced_by_quantity(film):
    assert film["is_priced_per_variant"] is False
    assert film["price_tiers"] == [{"min_quantity": 200, "price": 0.06}, {"min_quantity": 50000, "price": 0.05}]
    assert film["price"] == 0.05 and film["price_max"] == 0.06 and film["min_order_quantity"] == 200
    assert film["video"]["link"].endswith(".mp4") and film["video"]["cover"].startswith("https://")
    assert len(film["skus"]) == 1 and film["skus"][0]["price"] is None       # one price ladder for every variant
    assert film["package"]["weight_g"] == 10
    assert film["shipping"]["is_free"] is True and film["shipping"]["fee"] is None
    assert film["supplier"]["member_id"].startswith("b2b-")


def test_both_products_have_the_same_keys(mat, film):
    assert list(mat) == list(film)
    assert list(mat)[:3] == ["id", "title", "link"]


def test_pages_without_data():
    assert P.parse_product(fixture("product_not_found.html")) is None
    assert P.parse_product(fixture("product_old.html")) is None
    assert P.parse_product("") is None and P.parse_product(None) is None
    assert P.page_context("window.context=(function(){})(window.contextPath,{broken") is None


def test_description():
    description = P.parse_description(fixture("description_787646790056.js"))
    assert description["html"].startswith("<div") and len(description["images"]) >= 10
    assert all(link.startswith("https://") for link in description["images"])
    assert description["text"] is None                       # this description is pictures only
    text = P.parse_description('var offer_details={"content":"<p>Soft &amp; thick</p><div style=\\"display: none;\\">x</div>"};')
    assert text["text"] == "Soft & thick" and text["images"] == []
    for empty in ("", None, "var offer_details={};", "not a description"):
        assert P.parse_description(empty) == {"html": None, "text": None, "images": []}


# ---- suppliers --------------------------------------------------------------------------

@pytest.fixture(scope="module")
def factory():
    return P.parse_supplier_page(fixture("supplier_card.html.gz"), "b2b-221777946497387d9e")


def test_factory(factory):
    assert factory["member_id"] == "b2b-221777946497387d9e" and factory["is_factory"] is True
    assert factory["name"] == "惠州市兴创源科技有限公司" and factory["login_id"] == "兴创五金塑胶"
    assert factory["link"] == "https://sale.1688.com/factory/card.html?memberId=b2b-221777946497387d9e"
    assert factory["shop_link"].endswith(".1688.com")
    assert factory["founded"] == "2025-12-18" and factory["years_on_site"] == 3
    assert factory["location"]["latitude"] == 23.17286 and factory["location"]["longitude"] == 113.914464
    assert factory["location"]["address"].startswith("广东省惠州市")
    assert factory["main_products"] == ["iPhone保护套", "手机保护套"]
    assert factory["staff"]["employees_audited"] == 37 and factory["factory"]["area_m2"] == 3000
    machine = factory["factory"]["equipment"][0]
    assert {k: machine[k] for k in ("name", "model", "brand", "count")} == {"name": "注塑机", "model": "128-168", "brand": "佳明", "count": 20}
    assert machine["image"].startswith("https://")
    assert {"厂房内景", "生产线"} <= {picture["caption"] for picture in factory["images"]}
    assert all(picture["link"].startswith("https://") for picture in factory["images"])
    assert factory["company_records"] and factory["company_records"][0]["count"] >= 1
    assert factory["factory"]["has_vat_invoice"] is True
    assert 0 <= factory["performance"]["repeat_buyer_rate"] <= 100
    assert factory["badges"]["audited_by"] == "tuv" and factory["badges"]["is_source_flagship"] is True
    registration = factory["registration"]
    assert registration["credit_code"] == "91441322MAK2PE675L" and registration["registration_number"] == "441322000757982"
    assert registration["registered_capital"] == "10万元" and registration["founded"] == "2025-12-18"
    assert registration["licensed_until"] == "长期" and registration["verified_on"] == "2026-01-23"
    assert {"id": "1046693", "name": "苹果专用配件"} in factory["categories"]
    assert factory["products_count"] > 0 and factory["images"] and factory["video"]["link"].endswith(".mp4")
    assert factory["rating"]["rating"] > 4 and factory["latest_reviews"]
    assert factory["latest_reviews"][0]["products"][0]["link"].startswith("https://detail.1688.com/offer/")


def test_no_contact_or_person_name_is_returned(factory):
    keys = all_keys(factory)
    assert "legal_representative" not in keys
    assert not {key for key in keys if "phone" in key or "mobile" in key or "contact" in key or "wangwang" in key}
    raw = P.card_parts(P.supplier_page_data(fixture("supplier_card.html.gz")))[1]
    assert raw["companyPrincipal"] and raw["companyPrincipal"] not in all_texts(factory)


def test_legal_representative_only_when_switched_on():
    shown = P.parse_supplier_page(fixture("supplier_card.html.gz"), "b2b-221777946497387d9e", show_legal_representative=True)
    assert shown["registration"]["legal_representative"]


def test_supplier_that_is_not_a_factory():
    trader = P.parse_supplier_page(fixture("supplier_card_trader.html.gz"), "b2b-22140091638711474b")
    assert trader["is_factory"] is False and trader["member_id"] == "b2b-22140091638711474b"
    assert trader["name"] == "深圳市盛利发贸易有限公司" and trader["founded"] == "2022-04-26"
    assert trader["registration"]["credit_code"] == "91440300MA5HAE8N3C"
    assert trader["location"]["latitude"] is None and trader["products_count"] is None
    assert trader["staff"]["employees_text"] is None and trader["factory"]["equipment"] == []
    assert list(trader) == list(P.parse_supplier_page(fixture("supplier_card.html.gz"), "x"))


def test_unknown_supplier():
    assert P.parse_supplier_page(fixture("supplier_card_unknown.html.gz"), "b2b-0000000000000") is None
    assert P.parse_supplier_page("<html></html>", "x") is None
    assert P.parse_supplier({}, None, "x") is None


def test_supplier_through_the_card_services(factory):
    core, registration = fixture("supplier_core.json"), fixture("supplier_registration.json")
    record = P.parse_supplier(core["result"], registration["result"], "b2b-221777946497387d9e")
    assert list(record) == list(factory)
    for key in ("member_id", "login_id", "name", "founded", "location", "registration", "badges", "staff"):
        assert record[key] == factory[key]
    assert record["categories"] == [] and record["latest_reviews"] == []      # the services carry neither


# ---- the supplier search lists ------------------------------------------------------------

ROW_KEYS = ["member_id", "login_id", "name", "link", "shop_link", "image", "is_ad", "is_factory", "business_mode",
            "years_on_site", "main_products", "location", "badges", "tags", "highlights", "performance", "factory",
            "categories", "rankings", "brands", "virtual_tour_link", "audit_report_link", "certificates_link", "products"]
PRODUCT_KEYS = ["id", "title", "link", "image", "price", "custom_price", "currency", "unit", "min_order_quantity",
                "sold_count", "orders_count", "is_custom", "attributes"]


def test_company_list():
    parsed = P.parse_company_list(fixture("company_search_page1.json.gz"), 1)
    rows = parsed["results"]
    assert len(rows) == 20 and sum(row["is_ad"] for row in rows) == 3
    assert parsed["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 3, "total_count": 2000}
    for row in rows:
        assert list(row) == ROW_KEYS
        assert row["member_id"] and row["name"] and row["link"].endswith("memberId=" + row["member_id"])
        assert row["shop_link"].startswith("https://") and row["shop_link"].endswith(".1688.com")
        assert row["location"]["province"] and row["location"]["city"]
        assert all(list(product) == PRODUCT_KEYS and product["id"].isdigit() for product in row["products"])
        assert all(".220x220." not in product["image"] for product in row["products"])
        assert "sales_90d" not in row
    first = next(row for row in rows if row["member_id"] == "b2b-2211952371374f7f00")
    assert first["name"] == "广州市易偲美塑料制品有限公司" and first["login_id"] == "ysm167"
    assert first["is_factory"] is True and first["business_mode"] == "生产加工" and first["years_on_site"] == 15
    assert first["main_products"] == ["手机保护套", "iPhone保护套", "其他手机配件"]
    assert first["location"] == {"province": "广东", "city": "广州", "address": "市新路1100号益嘉工业园2楼",
                                 "latitude": 22.9993, "longitude": 113.397}
    assert first["badges"]["is_super_factory"] is True and first["badges"]["factory_level"] == "金牌制造"
    assert first["tags"] == ["品牌工厂", "超级工厂", "金牌制造"]
    assert first["performance"]["repeat_buyer_rate"] == 56 and first["performance"]["response_rate"] == 95
    assert first["performance"]["fulfilment_rate"] == 99.64 and first["performance"]["overall_score"] == 4
    assert first["performance"]["orders_90d_text"].endswith("+")
    assert first["factory"]["area_m2"] == 2000 and first["factory"]["employees_text"] == "101-500人"
    assert first["factory"]["oem_modes"] == ["OEM", "ODM"] and first["factory"]["has_samples"] is True
    assert first["factory"]["processing_modes"] == ["清加工", "包工包料", "来样加工", "来图加工"]
    assert first["brands"] == ["易偲美"]
    assert {"name": "手机保护套", "kind": "power", "rank": 11, "category_id": "1042207", "link": None} in first["rankings"]
    assert first["certificates_link"].endswith("/page/creditdetail_certificate.htm")
    product = first["products"][0]
    assert product["price"] and product["currency"] == "CNY" and product["unit"] == "个"
    assert {"name": "手机配件", "value": "手机壳"} in product["attributes"]
    assert P._brief_attributes("品牌:null 材质:TPU null:x 颜色:- 型号:iPhone,17") == [
        {"name": "材质", "value": "TPU"}, {"name": "型号", "value": "iPhone,17"}]
    assert P._brief_attributes(None) == [] and P._brief_attributes("no pairs here") == []


def test_company_list_holds_traders_too():
    rows = P.parse_company_list(fixture("company_search_page2.json.gz"), 2)["results"]
    assert len(rows) == 20 and not any(row["is_ad"] for row in rows)
    assert sum(row["is_factory"] is False for row in rows) >= 10
    assert {row["business_mode"] for row in rows} <= {"生产加工", "经销批发", "招商代理", "商业服务", None}
    assert any(row["factory"]["area_m2"] is None for row in rows) and any(row["factory"]["employees_text"] for row in rows)


def test_company_list_sales_numbers_follow_the_switch():
    row = P.parse_company_list(fixture("company_search_page1.json.gz"), 1, show_sales_numbers=True)["results"][0]
    assert set(row["sales_90d"]) == {"orders", "units", "amount", "amount_text", "custom_orders_amount", "currency"}
    assert row["sales_90d"]["amount_text"].endswith("+")
    assert isinstance(row["sales_90d"]["orders"], int) and row["sales_90d"]["amount"] > 0
    assert row["performance"]["orders_90d_text"] == P.orders_band(row["sales_90d"]["orders"])


def test_company_list_without_a_match_and_refused():
    empty = P.parse_company_list(fixture("company_search_no_match.json"), 1)
    assert empty == {"results": [], "pagination": {"page": 1, "items_per_page": 20, "total_pages": 0, "total_count": 0}}
    assert P.parse_company_list(fixture("company_search_refused.json"), 1) is None
    assert P.parse_company_list({}, 1) is None and P.parse_company_list(None, 1) is None
    # sponsored rows that match nothing are not results
    ads_only = {"data": {"data": {"totalCount": 0, "companyWithOfferLists": [{"companyModel": {"userId": "b2b-1"}}]}}}
    assert P.parse_company_list(ads_only, 1)["results"] == []


@pytest.mark.parametrize("count, band", [(7, "7"), (12, "10+"), (684, "600+"), (2083, "2000+"), (170652, "17万+"),
                                         (99999999, "9999万+"), (250000000, "2.5亿+"), (300000000, "3亿+"), (0, "0"),
                                         (None, None), ("", None)])
def test_orders_band_is_the_pages_own(count, band):
    assert P.orders_band(count) == band


def test_factory_list():
    answer = fixture("factory_search_page1.json.gz")
    parsed = P.parse_factory_list(answer, 1)
    rows = parsed["results"]
    assert len(rows) == 22 and sum(row["is_ad"] for row in rows) == 4
    assert sum(not row["is_ad"] for row in rows) <= 20
    assert parsed["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 54, "total_count": 1067}
    session_id, pages, total = P.factory_session(answer)
    assert len(session_id) == 32 and (pages, total) == (54, 1067)
    for row in rows:
        assert list(row) == ROW_KEYS
        assert row["member_id"] and row["name"] and row["is_factory"] is True
        assert row["shop_link"] == refs.shop_link(row["member_id"])
        assert row["location"]["city"] and row["location"]["province"] is None
        assert row["products"] and all(list(product) == PRODUCT_KEYS for product in row["products"])
        assert len({product["id"] for product in row["products"]}) == len(row["products"])
        assert row["performance"]["repeat_buyer_rate"] is None or 0 <= row["performance"]["repeat_buyer_rate"] <= 100
    row = next(row for row in rows if row["member_id"] == "b2b-22169686936148a65a")
    assert row["name"] == "广州市嘉信美塑料制品有限公司" and row["years_on_site"] == 3
    assert row["badges"]["factory_level"] == "金牌制造" and row["badges"]["has_invoice_service"] is True
    assert "一钻工厂" in row["tags"] and "深度验厂" in row["tags"]
    assert row["highlights"] and row["factory"] ["area_m2"] == 2726 and row["factory"]["employees_text"] == "11-50人"
    assert {"id": "1044131", "name": "手机挂绳"} in row["categories"]
    assert row["rankings"][0]["rank"] == 3 and row["rankings"][0]["link"].startswith("https://sale.1688.com/factory/bd_power.html")
    assert any(product["is_custom"] and product["min_order_quantity"] for r in rows for product in r["products"])
    assert any(product["custom_price"] for r in rows for product in r["products"])


def test_factory_list_takes_the_first_pages_totals():
    parsed = P.parse_factory_list(fixture("factory_search_page1.json.gz"), 7, total=1160, total_pages=58)
    assert parsed["pagination"] == {"page": 7, "items_per_page": 20, "total_pages": 58, "total_count": 1160}
    shown = P.parse_factory_list(fixture("factory_search_page1.json.gz"), 1, show_sales_numbers=True)["results"][0]
    assert shown["sales_90d"]["amount"] > 0 and shown["sales_90d"]["orders"] is None


def test_factory_list_without_a_match():
    empty = P.parse_factory_list(fixture("factory_search_no_match.json"), 1)
    assert empty == {"results": [], "pagination": {"page": 1, "items_per_page": 20, "total_pages": 0, "total_count": 0}}
    assert P.parse_factory_list({"code": "500", "data": {}}, 1) is None and P.parse_factory_list(None, 1) is None
    assert P.factory_session({}) == (None, 0, 0)


# ---- a supplier's shop ----------------------------------------------------------------------

SHOP_PRODUCT_KEYS = ["id", "title", "link", "image", "price", "currency", "orders_count", "is_shop_pick"]


def test_shop_products():
    parsed = P.parse_shop_products(fixture("shop_products_page1.html.gz"), 1)
    rows = parsed["results"]
    assert len(rows) == 100 and len({row["id"] for row in rows}) == 100
    assert parsed["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": None, "total_count": None, "has_next": True}
    for row in rows:
        assert list(row) == SHOP_PRODUCT_KEYS
        assert row["id"].isdigit() and row["link"] == f"https://detail.1688.com/offer/{row['id']}.html"
        assert row["title"] and "<" not in row["title"]
        assert row["image"].startswith("https://cbu01.alicdn.com/")
        assert row["price"] > 0 and row["currency"] == "CNY"
        assert isinstance(row["orders_count"], int)
    assert rows[0]["id"] == "692066330030" and rows[0]["price"] == 14.4
    assert any(row["is_shop_pick"] for row in rows) and not all(row["is_shop_pick"] for row in rows)


def test_shop_products_last_page_and_past_the_end():
    last = P.parse_shop_products(fixture("shop_products_last_page.html.gz"), 17)
    assert len(last["results"]) == 42 and last["pagination"]["has_next"] is False and last["pagination"]["page"] == 17
    for text in (fixture("shop_products_past_end.html"), "", None):
        empty = P.parse_shop_products(text, 18)
        assert empty["results"] == [] and empty["pagination"]["has_next"] is False


@pytest.mark.parametrize("text, count", [("成交441笔", 441), ("成交1.2万笔", 12000), ("成交0笔", 0), ("成交2亿笔", 200000000),
                                         ("", None), (None, None), ("成交笔", None)])
def test_deal_counts(text, count):
    assert P._cn_count(text) == count


def test_shop_header():
    header = P.parse_shop_header(fixture("shop_header.json"))
    assert header["company_name"] == "福清胜德智造科技有限公司" and header["company_id"] == "23524696"
    assert header["main_category"] == "运动户外" and header["founded"] == "2023-05" and header["years_on_site"] == 17
    assert header["followers_count"] == 36000 and header["rating"] == 4.5
    assert header["repeat_buyer_rate"] == 40.8 and header["pickup_rate"] == 99.3
    assert header["scores"] == {"after_sales": 4, "goods": 4.3, "logistics": 3.4, "consultation": 3.5}
    assert "ISO 9001认证" in header["tags"] and header["guarantees"] == ["质量保障", "发货保障", "换货保障"]
    assert header["ranking"]["name"] == "2026上榜三钻工厂" and header["ranking"]["link"].startswith("https://sale.1688.com/")
    assert header["audit"]["by"] == "sgs" and header["audit"]["report_number"] == "QZHWT000228447"
    assert header["facts"] == {"factory_area_m2": 15000, "employees": 99, "equipment_count": 39, "patents_count": 52,
                               "certificates_count": 4, "certificate_name": "出口产品质量监督检查证书"}
    assert header["location"] == {"province": "福建", "address": "福建省福州市福清市高山镇后安村",
                                  "latitude": 25.484497, "longitude": 119.548983}
    assert header["chat_link"].startswith("https://air.1688.com/")


def test_shop_header_of_a_trader_and_of_an_unknown_member():
    trader = P.parse_shop_header(fixture("shop_header_trader.json"))
    assert list(trader) == list(P.parse_shop_header(fixture("shop_header.json")))
    assert trader["company_name"] == "广州圆圆手机配件商行" and trader["followers_count"] == 65
    assert trader["audit"] is None and trader["ranking"] is None and trader["tags"] == []
    assert set(trader["facts"].values()) == {None}
    assert P.parse_shop_header(fixture("shop_header_unknown.json")) is None
    assert P.parse_shop_header({}) is None and P.parse_shop_header(None) is None


@pytest.mark.parametrize("text, count", [("3.6w", 36000), ("4.2k", 4200), ("65", 65), ("1.1万", 11000), ("", None), (None, None)])
def test_follower_counts(text, count):
    assert P._fans(text) == count


def test_shop_categories():
    categories = P.parse_shop_categories(fixture("shop_categories.json"))
    assert len(categories) == 34
    for category in categories:
        assert list(category) == ["id", "name", "products_count", "children"]
        assert category["id"].lstrip("-").isdigit() and category["name"] and isinstance(category["products_count"], int)
        assert all(list(child) == ["id", "name", "products_count"] for child in category["children"])
    flip = next(category for category in categories if category["name"] == "翻盖皮套")
    assert flip["products_count"] == 184 and len(flip["children"]) == 16
    assert {"id": "219378580", "name": "真牛仔布", "products_count": 6} in flip["children"]
    assert categories[-1] == {"id": "-2", "name": "未分类", "products_count": 13, "children": []}      # the shop's "uncategorised"
    assert P.parse_shop_categories(fixture("shop_categories_unknown.json")) == []
    assert P.parse_shop_categories(None) == []


def test_shop_contact():
    contact = P.parse_shop_contact(fixture("shop_contact.json"))
    assert contact == {
        "company_name": "广东热点电子科技有限公司", "contact_name": "刘辉雄", "job_title": "经理",
        "phone": "+86 0757 85669969", "mobile": "13632357755",
        "address": "广东省佛山市南海区里水镇赤山大道40号B栋二层，三层热点科技公司", "postal_code": None,
        "latitude": 23.213457, "longitude": 113.141687,
        "map_link": contact["map_link"]}
    assert contact["map_link"].startswith("https://uri.amap.com/marker?position=113.141687,23.213457")
    plain = P.parse_shop_contact(fixture("shop_contact_no_person.json"))
    assert list(plain) == list(contact)
    assert plain["contact_name"] is None and plain["job_title"] is None and "gender" not in plain
    assert plain["phone"] == "+86 0591 87456158" and plain["mobile"] == "13975178993" and plain["postal_code"] == "350319"
    assert P.parse_shop_contact(fixture("shop_contact_unknown.json")) is None
    assert P.parse_shop_contact(None) is None


def test_supplier_with_its_shop(factory):
    header, contact = P.parse_shop_header(fixture("shop_header.json")), P.parse_shop_contact(fixture("shop_contact.json"))
    categories = P.parse_shop_categories(fixture("shop_categories.json"))
    record = P.with_shop(factory, header, categories, contact)
    keys = list(record)
    assert keys.index("contact") == keys.index("location") + 1 and keys[-2:] == ["shop", "shop_categories"]
    assert [key for key in keys if key not in ("contact", "shop", "shop_categories")] == list(factory)
    assert record["contact"] == contact and record["shop_categories"] == categories
    assert "company_name" not in record["shop"] and "location" not in record["shop"]
    assert record["shop"]["followers_count"] == 36000
    assert record["name"] == factory["name"] and record["location"]["address"] == factory["location"]["address"]
    assert "contact" not in factory          # the card's record is left as it was
    # a part the site did not answer
    bare = P.with_shop(factory, None, [], None)
    assert bare["contact"] is None and bare["shop"] is None and bare["shop_categories"] == []
    assert list(bare) == keys


def test_a_supplier_known_to_its_shop_alone():
    header, contact = P.parse_shop_header(fixture("shop_header_trader.json")), P.parse_shop_contact(fixture("shop_contact_no_person.json"))
    record = P.supplier_from_shop("b2b-2220394530795887cb", header, None)
    assert record["member_id"] == "b2b-2220394530795887cb" and record["name"] == "广州圆圆手机配件商行"
    assert record["is_factory"] is None and record["registration"] is None
    whole = P.with_shop(record, header, [], contact)
    assert whole["location"]["address"] == "广东南村镇市新公路" and whole["location"]["province"] == "广东"
    assert whole["location"]["latitude"] == 23.01413 and whole["founded"] == "2025-07" and whole["years_on_site"] == 2
    assert whole["shop_link"] == "https://winport.m.1688.com/page/index.html?memberId=b2b-2220394530795887cb"
    assert P.supplier_from_shop("x", None, None) is None
    assert P.supplier_from_shop("x", None, contact)["name"] == "福清胜德智造科技有限公司"


def test_supplier_query_and_the_option_tables():
    assert refs.resolve_supplier_query("  手机壳  ") == "手机壳" and refs.resolve_supplier_query("yoga   mat") == "yoga mat"
    assert refs.gbk_quoted("手机壳") == "%CA%D6%BB%FA%BF%C7" and refs.gbk_quoted("yoga mat") == "yoga%20mat"
    for bad in ("", "   ", "휴대폰 케이스", "x" * 101):
        with pytest.raises(ValueError):
            refs.resolve_supplier_query(bad)
    assert refs.SUPPLIER_TYPES == ("all", "factories") and set(refs.SUPPLIER_SORTS) == {"relevance", "repeat_rate", "response_rate", "orders"}
    assert set(refs.SHOP_PRODUCT_SORTS) == {"default", "newest", "sales", "price_asc", "price_desc"}
    assert all(token == f"GE:{area}" for area, token in refs.FACTORY_AREAS.items())
    assert all(re.fullmatch(r"\d+:\d+", token) for token in refs.CERTIFICATES.values())
    assert refs.shop_link("b2b-1") == "https://winport.m.1688.com/page/index.html?memberId=b2b-1" and refs.shop_link(None) is None


# ---- translation ------------------------------------------------------------------------

def test_translatable():
    assert P.translatable("瑜伽垫") and P.translatable("TPE抗菌")
    assert not P.translatable("TPE") and not P.translatable("") and not P.translatable(None) and not P.translatable(12)
    table = fixture("translations_en.json")
    assert table["材质"].lower() == "material"


def test_phone_reads_a_bare_country_code_as_no_number():
    assert P._phone("86 0591 87456158") == "+86 0591 87456158"
    assert P._phone("0591-87456158") == "0591-87456158"
    for empty in ("86", "+86", " 86 ", "", None):
        assert P._phone(empty) is None
