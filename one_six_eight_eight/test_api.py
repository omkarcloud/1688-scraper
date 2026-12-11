"""Offline tests for one_six_eight_eight/api.py: which upstream an endpoint
reads, what is fetched once and shared, the pagination blocks, how
`exclude_ads` and `language` are applied, and how an unknown record becomes
a 404.

    python -m pytest one_six_eight_eight/test_api.py -q

No network: every fetch function is scripted, and the cache is a dict that
hands back the very object it was given (so a test fails when an endpoint
changes what is cached).
"""
import copy
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from cache import DontCache  # noqa: E402
from one_six_eight_eight import api, fetch, refs, schemas  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
PRODUCT = "787646790056"
SUPPLIER = "b2b-221777946497387d9e"
SEARCH = dict(query="手机壳", page=2, sort="relevance", min_price=None, max_price=None, min_order=None, province=None,
              city=None, merchant_type=None, business_type=None, free_shipping=None, dropshipping=None,
              ships_in_48h=None, new_arrivals=None, one_per_supplier=None, attributes=None, exclude_ads=None,
              language="zh")


def raw(name):
    opener = gzip.open if name.endswith(".gz") else open
    with opener(os.path.join(FIXTURES, name), "rt", encoding="utf-8") as f:
        text = f.read()
    return json.loads(text) if ".json" in name else text


@pytest.fixture
def site(monkeypatch):
    """A dict cache, and every fetch function scripted: one a test did not script fails the test."""
    made, store = [], {}

    def cached_call(namespace, data, fn, ttl, cache=True, refresh=False):
        key = (namespace, json.dumps(data, sort_keys=True, ensure_ascii=False))
        if refresh or key not in store:
            result = fn(**data)
            if isinstance(result, DontCache):          # returned, not kept (cache.cached_call)
                return result.data
            store[key] = result
        return store[key]

    def script(name, answer):
        def fake(*args, **kwargs):
            made.append((name, args))
            return answer(*args, **kwargs) if callable(answer) else answer
        monkeypatch.setattr(fetch, name, fake)

    monkeypatch.setattr(api, "cached_call", cached_call)
    for name in ("fetch_search", "fetch_filters", "fetch_category_products", "fetch_suggestions", "fetch_categories",
                 "fetch_product_page", "fetch_description", "fetch_rating_summary", "fetch_reviews", "picture_base64",
                 "upload_picture", "fetch_image_search", "fetch_similar", "fetch_supplier_page", "fetch_supplier_core",
                 "fetch_supplier_registration", "fetch_shop_products", "fetch_shop_module", "fetch_factory_search",
                 "fetch_company_search", "fetch_translations"):
        script(name, lambda *a, _n=name, **k: pytest.fail(f"{_n} was not expected"))
    return type("Site", (), {"made": made, "store": store, "script": staticmethod(script),
                             "names": staticmethod(lambda: [name for name, _ in made])})


def english(texts, language):
    return {text: f"[{language}] {text}" for text in texts}


# ---- products/search ---------------------------------------------------------------------

def test_search_page(site):
    site.script("fetch_search", raw("search_page2.json.gz"))
    answer = api.products_search(**SEARCH)
    assert list(answer) == ["query", "results", "pagination", "language"]
    assert answer["query"] == "手机壳" and answer["language"] == "zh" and len(answer["results"]) == 60
    assert answer["pagination"] == {"page": 2, "items_per_page": 60, "total_pages": 34, "total_count": 2000}
    assert site.made == [("fetch_search", ("手机壳", 2, fetch.list_filters(sort=(None, None))))]


def test_search_filters_reach_the_site_as_its_own_tokens(site):
    site.script("fetch_search", raw("search_page2.json.gz"))
    api.products_search(**dict(SEARCH, sort="price_desc", min_price=5, max_price=8, min_order=2, province="广东",
                               city="深圳", merchant_type="power_merchant", business_type="wholesaler",
                               free_shipping=True, dropshipping=True, ships_in_48h=True, new_arrivals=True,
                               one_per_supplier=True, attributes="1:2;3:4"))
    filters = site.made[0][1][2]
    assert filters == {"sortType": "price", "descendOrder": True, "priceStart": 5, "priceEnd": 8, "quantityBegin": 2,
                       "province": "广东", "city": "深圳", "filtMemberTags": "5179713,5125953", "bizType": "2",
                       "freeShipping": 1, "filtOfferTags": "1988226,98306,235906;21186", "tags": "289794",
                       "uniqfield": "userid", "featurePair": "1:2;3:4"}


def test_exclude_ads_and_language_cost_no_second_list_call(site):
    site.script("fetch_search", raw("search_page2.json.gz"))
    site.script("fetch_translations", english)
    everything = api.products_search(**SEARCH)
    kept = copy.deepcopy(everything)
    organic = api.products_search(**dict(SEARCH, exclude_ads=True))
    translated = api.products_search(**dict(SEARCH, language="en"))
    assert site.names() == ["fetch_search", "fetch_translations"]
    assert 0 < len(organic["results"]) < 60 and not any(row["is_ad"] for row in organic["results"])
    assert organic["pagination"] == everything["pagination"]
    assert translated["language"] == "en" and all(row["title"].startswith("[en] ") for row in translated["results"])
    assert len(site.made[1][1][0]) <= config.ONE_SIX_EIGHT_EIGHT_TRANSLATE_BATCH
    assert api.products_search(**SEARCH) == kept            # what is cached was not changed


def test_an_empty_language_is_the_sites_own_text(site):
    # `language=` (empty) loads as None: no translation call, and the answer says zh
    site.script("fetch_search", raw("search_page2.json.gz"))
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))
    site.script("fetch_description", raw("description_787646790056.js"))
    assert api.products_search(**dict(SEARCH, language=None))["language"] == "zh"
    assert api.product_details(product=PRODUCT, language=None)["language"] == "zh"
    assert "fetch_translations" not in site.names()


def test_a_text_the_site_sends_back_untranslated_stays(site):
    site.script("fetch_search", raw("search_page2.json.gz"))
    site.script("fetch_translations", lambda texts, language: {})
    answer = api.products_search(**dict(SEARCH, language="es"))
    assert answer["language"] == "es" and all(row["title"] for row in answer["results"])


def test_translations_are_sent_in_batches(site, monkeypatch):
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_TRANSLATE_BATCH", 25)
    site.script("fetch_search", raw("search_page2.json.gz"))
    site.script("fetch_translations", english)
    api.products_search(**dict(SEARCH, language="en"))
    sizes = [len(args[0]) for name, args in site.made if name == "fetch_translations"]
    assert len(sizes) >= 2 and max(sizes) == 25


def test_search_without_a_match_and_past_the_end(site):
    site.script("fetch_search", raw("search_no_match.json.gz"))
    answer = api.products_search(**dict(SEARCH, query="qzxvjwkqpl", page=1))
    assert answer["results"] == [] and answer["pagination"]["total_count"] == 0
    site.script("fetch_search", raw("search_past_end.json"))
    assert api.products_search(**dict(SEARCH, page=34))["results"] == []


def test_a_search_answer_without_a_list_is_an_upstream_error(site):
    site.script("fetch_search", raw("search_sign_in.json"))
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        api.products_search(**SEARCH)


# ---- categories --------------------------------------------------------------------------

def category(**changes):
    data = {k: v for k, v in SEARCH.items() if k != "query"}
    return {**data, "category": "1044714", "page": 1, **changes}


def test_category_products(site):
    site.script("fetch_category_products", raw("category_products.json.gz"))
    answer = api.category_products(**category())
    assert list(answer) == ["category_id", "results", "pagination", "language"]
    assert answer["category_id"] == "1044714" and len(answer["results"]) >= 40
    assert site.made[0][1][:2] == ("1044714", 1)


def test_unknown_category_is_not_found_and_a_later_page_is_empty(site):
    site.script("fetch_category_products", raw("category_unknown.json"))
    with pytest.raises(fetch.OneSixEightEightNotFound):
        api.category_products(**category(category="999999999"))
    answer = api.category_products(**category(page=30))
    assert answer["results"] == [] and answer["pagination"]["has_next"] is False
    assert answer["pagination"]["total_count"] is None


def test_categories_list(site):
    site.script("fetch_categories", raw("categories.json.gz"))
    answer = api.categories_list()
    assert answer["categories_count"] == 52 + 1358 + 10853 and answer["top_level_count"] == 52
    assert len(answer["categories"]) == 52
    api.categories_list()
    assert site.names() == ["fetch_categories"]


def test_filters_and_suggestions(site):
    site.script("fetch_filters", raw("filters.json"))
    site.script("fetch_suggestions", raw("suggestions.json"))
    filters = api.products_filters(query="手机壳")
    assert list(filters) == ["query", "sorts", "attributes", "switches", "regions", "provinces", "price_bands",
                             "related_searches"]
    suggestions = api.products_suggestions(query="瑜伽")
    assert suggestions["query"] == "瑜伽" and suggestions["count"] == 14 and len(suggestions["suggestions"]) == 14


# ---- products/details --------------------------------------------------------------------

def test_details_reads_the_page_and_its_description(site):
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))
    site.script("fetch_description", raw("description_787646790056.js"))
    answer = api.product_details(product=PRODUCT, language="zh")
    assert site.names() == ["fetch_product_page", "fetch_description"]
    assert site.made[1][1][0].startswith("https://itemcdn.tmall.com/")
    assert answer["id"] == PRODUCT and answer["language"] == "zh"
    assert "description_link" not in answer
    assert answer["description_html"].startswith("<div") and answer["description_images"]
    assert list(answer)[-4:] == ["description_html", "description_text", "description_images", "language"]


def test_a_description_that_cannot_be_read_does_not_cost_the_product(site):
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))

    def refuse(link):
        raise fetch.OneSixEightEightBlocked("HTTP 403 for the product description")
    site.script("fetch_description", refuse)
    answer = api.product_details(product=PRODUCT, language="zh")
    assert answer["id"] == PRODUCT and answer["description_html"] is None and answer["description_images"] == []
    # that answer is not kept: the next call asks for the description again, the product page is not loaded twice
    site.script("fetch_description", raw("description_787646790056.js"))
    assert api.product_details(product=PRODUCT, language="zh")["description_html"].startswith("<div")
    assert site.names().count("fetch_product_page") == 1


def test_details_in_another_language(site):
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))
    site.script("fetch_description", raw("description_787646790056.js"))
    site.script("fetch_translations", english)
    chinese = copy.deepcopy(api.product_details(product=PRODUCT, language="zh"))
    answer = api.product_details(product=PRODUCT, language="en")
    assert site.names().count("fetch_product_page") == 1           # the second language cost the translation only
    assert answer["language"] == "en" and answer["title"].startswith("[en] ")
    assert answer["attributes"][0] == {"name": "[en] 材质", "value": "TPE"}
    assert answer["variants"][0]["name"] == "[en] 颜色" and answer["variants"][0]["values"][0]["name"].startswith("[en] ")
    assert all(option.startswith("[en] ") or not any("一" <= c <= "鿿" for c in option)
               for sku in answer["skus"] for option in sku["options"])
    assert answer["sold_text"].startswith("[en] ") and answer["shipping"]["fee_note"].startswith("[en] ")
    assert answer["supplier"]["name"] == chinese["supplier"]["name"]         # a company's name stays as registered
    assert api.product_details(product=PRODUCT, language="zh") == chinese


def test_unknown_product_is_not_found(site):
    def missing(product):
        raise fetch.OneSixEightEightNotFound(f"product {product} not found")
    site.script("fetch_product_page", missing)
    for call in (lambda: api.product_details(product="123456789012", language="zh"),
                 lambda: api.product_reviews(product="123456789012", page=1, sort="recommended", filter="all"),
                 lambda: api.products_similar(product="123456789012", page=1, exclude_ads=None, language="zh")):
        with pytest.raises(fetch.OneSixEightEightNotFound):
            call()


def test_a_page_whose_data_cannot_be_read_is_an_upstream_error(site):
    site.script("fetch_product_page", "<html>window.context=(function(){})(window.contextPath,{broken</html>")
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        api.product_details(product=PRODUCT, language="zh")


# ---- products/reviews --------------------------------------------------------------------

@pytest.fixture
def reviewed(site):
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))
    site.script("fetch_rating_summary", raw("rating_summary.json"))
    site.script("fetch_reviews", raw("reviews_page1.json"))
    return site


def test_reviews_take_the_sellers_login_id_from_the_product_page(reviewed):
    answer = api.product_reviews(product=PRODUCT, page=1, sort="recommended", filter="all")
    assert reviewed.made == [("fetch_product_page", (PRODUCT,)), ("fetch_rating_summary", (PRODUCT, "shengdecn")),
                             ("fetch_reviews", (PRODUCT, "shengdecn", 1, 2, "全部", "common"))]
    assert list(answer) == ["product_id", "summary", "results", "pagination"]
    assert len(answer["results"]) == 10 and answer["summary"]["rating"] == 4.9
    assert answer["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 80, "total_count": 798}


@pytest.mark.parametrize("sort,filter,expected,total", [
    ("newest", "all", (1, "全部", "common"), 798),
    ("recommended", "with_photos", (2, "有图", "common"), 119),
    ("recommended", "Positive", (2, "好评", "common"), 769),
    ("recommended", "neutral", (2, "中评", "common"), 8),
    ("recommended", "negative", (2, "差评", "common"), 21),
    ("newest", "质量不错", (1, "质量不错", "impr"), 36),
])
def test_review_sorts_and_filters(reviewed, sort, filter, expected, total):
    answer = api.product_reviews(product=PRODUCT, page=1, sort=sort, filter=filter)
    assert reviewed.made[-1][1][3:] == expected
    assert answer["pagination"]["total_count"] == total


def test_a_review_page_past_the_end_is_empty_and_never_asked_for(reviewed):
    answer = api.product_reviews(product=PRODUCT, page=81, sort="recommended", filter="all")
    assert answer["results"] == [] and answer["pagination"]["total_pages"] == 80
    assert "fetch_reviews" not in reviewed.names()
    assert api.product_reviews(product=PRODUCT, page=2, sort="recommended", filter="neutral")["results"] == []


def test_review_pages_stop_at_the_last_page_the_endpoint_takes(reviewed):
    # 43,257 reviews are 4,326 pages; the schema takes `page` up to MAX_REVIEW_PAGE, so no page links past it
    reviewed.script("fetch_rating_summary", {"model": {"commonTagNodeList": [{"count": 43257, "name": "全部", "type": "common"}]}})
    last = schemas.MAX_REVIEW_PAGE
    answer = api.product_reviews(product=PRODUCT, page=last, sort="recommended", filter="all")
    assert answer["pagination"] == {"page": last, "items_per_page": 10, "total_pages": last, "total_count": 43257}
    assert len(answer["results"]) == 10


def test_an_empty_review_sort_is_the_default(reviewed):
    api.product_reviews(product=PRODUCT, page=1, sort=None, filter=None)          # `sort=` and `filter=` load as None
    assert reviewed.made[-1] == ("fetch_reviews", (PRODUCT, "shengdecn", 1, 2, "全部", "common"))


def test_an_unknown_review_tag_is_a_400_that_names_the_tags(reviewed):
    with pytest.raises(fetch.OneSixEightEightBadRequest) as error:
        api.product_reviews(product=PRODUCT, page=1, sort="recommended", filter="no-such-tag")
    message = str(error.value)
    assert message.startswith("filter must be one of all, with_photos, positive, neutral, negative")
    assert "质量不错" in message and "fetch_reviews" not in reviewed.names()


def test_a_product_without_reviews(site):
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))
    site.script("fetch_rating_summary", raw("rating_summary_unknown.json"))
    answer = api.product_reviews(product=PRODUCT, page=1, sort="recommended", filter="with_photos")
    assert answer["summary"] is None and answer["results"] == []
    assert answer["pagination"] == {"page": 1, "items_per_page": 10, "total_pages": 0, "total_count": 0}


# ---- products/search-by-image, products/similar --------------------------------------------

IMAGE = dict(image="https://example.com/cup.jpg", page=1, sort="relevance", exclude_ads=None, language="zh")


def test_search_by_image_uploads_once_for_every_page(site):
    site.script("picture_base64", "QUJD")
    site.script("upload_picture", "1045608908036263227")
    site.script("fetch_image_search", raw("image_search_page1.json.gz"))
    first = api.products_search_by_image(**IMAGE)
    api.products_search_by_image(**dict(IMAGE, page=2, sort="sales"))
    assert site.names() == ["picture_base64", "upload_picture", "fetch_image_search", "fetch_image_search"]
    assert site.made[2][1] == ("1045608908036263227", 1, None)
    assert site.made[3][1] == ("1045608908036263227", 2, "va_sales360")
    assert list(first) == ["image", "matched_image", "suggested_keywords", "results", "pagination", "language"]
    assert len(first["results"]) == 60 and first["pagination"]["total_pages"] == 12


def test_an_image_id_the_site_no_longer_keeps_is_uploaded_again(site):
    ids, answers = iter(["old-id", "new-id"]), iter([raw("image_search_bad_id.json"), raw("image_search_page1.json.gz")])
    site.script("picture_base64", "QUJD")
    site.script("upload_picture", lambda picture: next(ids))
    site.script("fetch_image_search", lambda image_id, page, sort: next(answers))
    answer = api.products_search_by_image(**IMAGE)
    assert [args[0] for name, args in site.made if name == "fetch_image_search"] == ["old-id", "new-id"]
    assert len(answer["results"]) == 60


def test_an_image_list_the_site_refuses_is_an_upstream_error(site):
    site.script("picture_base64", "QUJD")
    site.script("upload_picture", "an-id")
    site.script("fetch_image_search", raw("image_search_bad_id.json"))
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        api.products_search_by_image(**IMAGE)


def test_similar_compares_by_the_products_main_picture(site):
    site.script("fetch_product_page", raw("product_787646790056.html.gz"))
    site.script("fetch_similar", raw("similar_page1.json.gz"))
    answer = api.products_similar(product=PRODUCT, page=1, exclude_ads=True, language="zh")
    assert site.made[1] == ("fetch_similar", ("https://cbu01.alicdn.com/img/ibank/O1CN01aFqi4A1LCVMseFDZZ_!!1012701263-0-cib.jpg", 1))
    assert list(answer) == ["product_id", "matched_image", "results", "pagination", "language"]
    assert answer["results"] and not any(row["is_ad"] or row["id"] == PRODUCT for row in answer["results"])


# ---- suppliers ---------------------------------------------------------------------------

MODULES = {fetch.SHOP_HEADER: "shop_header.json", fetch.SHOP_CATEGORIES: "shop_categories.json",
           fetch.SHOP_CONTACT: "shop_contact.json"}
UNKNOWN_MODULES = {fetch.SHOP_HEADER: "shop_header_unknown.json", fetch.SHOP_CATEGORIES: "shop_categories_unknown.json",
                   fetch.SHOP_CONTACT: "shop_contact_unknown.json"}


def shop_modules(table=MODULES, failing=()):
    def answer(member_id, key, referer=None):
        if key in failing:
            raise fetch.OneSixEightEightBlocked(f"the check notice for {key}")
        return raw(table[key])
    return answer


def test_supplier_from_its_card_page_and_its_shop(site, monkeypatch):
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_LEGAL_REPRESENTATIVE", False)
    site.script("fetch_supplier_page", raw("supplier_card.html.gz"))
    site.script("fetch_shop_module", shop_modules())
    answer = api.supplier_details(supplier=SUPPLIER)
    assert sorted(site.names()) == ["fetch_shop_module"] * 3 + ["fetch_supplier_page"]
    assert sorted(args[1] for name, args in site.made if name == "fetch_shop_module") == sorted(MODULES)
    assert answer["member_id"] == SUPPLIER and answer["is_factory"] is True
    assert "legal_representative" not in answer["registration"]
    keys = list(answer)
    assert keys.index("contact") == keys.index("location") + 1 and keys[-2:] == ["shop", "shop_categories"]
    assert answer["contact"]["contact_name"] == "刘辉雄" and answer["contact"]["mobile"] == "13632357755"
    assert answer["shop"]["followers_count"] == 36000 and len(answer["shop_categories"]) == 34
    stored = site.store[("1688.supplier", json.dumps({"supplier": SUPPLIER}))]
    assert stored["complete"] is True and stored["record"] is answer
    assert api._supplier_ttl({}, stored) == api.ttl.SUPPLIER_CACHE


def test_legal_representative_follows_the_config_switch(site, monkeypatch):
    assert config.ONE_SIX_EIGHT_EIGHT_LEGAL_REPRESENTATIVE is True          # on by the owner's answer of 2026-12-10
    site.script("fetch_supplier_page", raw("supplier_card.html.gz"))
    site.script("fetch_shop_module", shop_modules())
    registration = api.supplier_details(supplier=SUPPLIER)["registration"]
    assert registration["legal_representative"]
    keys = list(registration)
    assert keys.index("legal_representative") == keys.index("company_type") + 1


def test_supplier_falls_back_to_the_cards_services_when_the_page_is_refused(site):
    def refused(member_id):
        raise fetch.OneSixEightEightBlocked("the check page for supplier")
    site.script("fetch_supplier_page", refused)
    site.script("fetch_supplier_core", raw("supplier_core.json"))
    site.script("fetch_supplier_registration", raw("supplier_registration.json"))
    site.script("fetch_shop_module", shop_modules())
    answer = api.supplier_details(supplier=SUPPLIER)
    card_calls = [name for name in site.names() if name != "fetch_shop_module"]
    assert card_calls == ["fetch_supplier_page", "fetch_supplier_core", "fetch_supplier_registration"]
    assert answer["name"] == "惠州市兴创源科技有限公司" and answer["registration"]["credit_code"] == "91441322MAK2PE675L"
    assert answer["contact"] and answer["shop"]


def test_a_shop_module_that_fails_costs_its_own_part_and_the_record_is_kept_for_minutes(site):
    site.script("fetch_supplier_page", raw("supplier_card.html.gz"))
    site.script("fetch_shop_module", shop_modules(failing=(fetch.SHOP_CONTACT, fetch.SHOP_CATEGORIES)))
    answer = api.supplier_details(supplier=SUPPLIER)
    assert answer["member_id"] == SUPPLIER and answer["contact"] is None and answer["shop_categories"] == []
    assert answer["shop"]["followers_count"] == 36000
    stored = site.store[("1688.supplier", json.dumps({"supplier": SUPPLIER}))]
    assert stored["complete"] is False and api._supplier_ttl({}, stored) == api.ttl.SUPPLIER_PARTIAL_CACHE


def test_a_supplier_whose_card_fails_is_answered_from_its_shop(site):
    def refused(member_id):
        raise fetch.OneSixEightEightBlocked("the check page for supplier")
    site.script("fetch_supplier_page", refused)
    site.script("fetch_supplier_core", refused)
    site.script("fetch_shop_module", shop_modules())
    answer = api.supplier_details(supplier="shengdecn")
    assert answer["name"] == "福清胜德智造科技有限公司" and answer["is_factory"] is None and answer["registration"] is None
    assert answer["location"]["address"] == "福建省福州市福清市高山镇后安村" and answer["contact"]["phone"]
    assert site.store[("1688.supplier", json.dumps({"supplier": "shengdecn"}))]["complete"] is False


def test_a_supplier_the_card_does_not_know_is_answered_from_its_shop(site):
    site.script("fetch_supplier_page", raw("supplier_card_unknown.html.gz"))
    site.script("fetch_shop_module", shop_modules())
    answer = api.supplier_details(supplier="b2b-2502233636")
    assert answer["member_id"] == "b2b-2502233636" and answer["name"] == "福清胜德智造科技有限公司"
    assert answer["shop_link"] == "https://winport.m.1688.com/page/index.html?memberId=b2b-2502233636"
    assert site.store[("1688.supplier", json.dumps({"supplier": "b2b-2502233636"}))]["complete"] is True


def test_unknown_supplier_is_not_found(site):
    site.script("fetch_supplier_page", raw("supplier_card_unknown.html.gz"))
    site.script("fetch_shop_module", shop_modules(UNKNOWN_MODULES))
    with pytest.raises(fetch.OneSixEightEightNotFound):
        api.supplier_details(supplier="b2b-0000000000000")


def test_a_supplier_no_part_answered_for_is_an_upstream_error(site):
    def refused(member_id):
        raise fetch.OneSixEightEightBlocked("the check page for supplier")
    site.script("fetch_supplier_page", refused)
    site.script("fetch_supplier_core", refused)
    site.script("fetch_shop_module", shop_modules(failing=tuple(MODULES)))
    with pytest.raises(fetch.OneSixEightEightUpstreamError) as failure:
        api.supplier_details(supplier=SUPPLIER)
    assert not isinstance(failure.value, fetch.OneSixEightEightNotFound) and not site.store
    # the card knows no such supplier, and the shop did not answer: not a 404 either
    site.script("fetch_supplier_page", raw("supplier_card_unknown.html.gz"))
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        api.supplier_details(supplier=SUPPLIER)


def test_supplier_products(site):
    site.script("fetch_shop_products", raw("shop_products_page1.html.gz"))
    answer = api.supplier_products(supplier="b2b-22140091638711474b", page=1, sort="default", language="zh")
    assert list(answer) == ["supplier_id", "results", "pagination", "language"]
    assert len(answer["results"]) == 100
    assert answer["pagination"] == {"page": 1, "items_per_page": 100, "total_pages": None, "total_count": None,
                                    "has_next": True}
    assert site.made == [("fetch_shop_products", ("b2b-22140091638711474b", 1, "wangpu_score"))]


@pytest.mark.parametrize("sort, token", [("default", "wangpu_score"), ("newest", "timedown"), ("sales", "tradenumdown"),
                                         ("price_asc", "priceup"), ("price_desc", "pricedown")])
def test_supplier_products_sorts(site, sort, token):
    site.script("fetch_shop_products", raw("shop_products_last_page.html.gz"))
    answer = api.supplier_products(supplier="shengdecn", page=17, sort=sort, language="zh")
    assert site.made == [("fetch_shop_products", ("shengdecn", 17, token))]
    assert len(answer["results"]) == 42 and answer["pagination"]["has_next"] is False


def test_supplier_products_in_another_language(site):
    site.script("fetch_shop_products", raw("shop_products_page1.html.gz"))
    site.script("fetch_translations", english)
    answer = api.supplier_products(supplier="shengdecn", page=1, sort="default", language="en")
    assert all(row["title"].startswith("[en] ") for row in answer["results"]) and answer["language"] == "en"
    again = api.supplier_products(supplier="shengdecn", page=1, sort="default", language="zh")
    assert site.names().count("fetch_shop_products") == 1 and not again["results"][0]["title"].startswith("[en]")


def test_a_page_past_the_end_of_a_shop_is_empty_and_an_unknown_shop_is_not_found(site):
    site.script("fetch_shop_products", raw("shop_products_past_end.html"))
    answer = api.supplier_products(supplier="shengdecn", page=40, sort="default", language="zh")
    assert answer["results"] == [] and answer["pagination"]["has_next"] is False

    def unknown(member_id, page, sort_type):
        raise fetch.OneSixEightEightNotFound(f"supplier {member_id} not found")
    site.script("fetch_shop_products", unknown)
    with pytest.raises(fetch.OneSixEightEightNotFound):
        api.supplier_products(supplier="zzzznotaseller", page=1, sort="default", language="zh")


# ---- suppliers/search --------------------------------------------------------------------

SUPPLIERS = dict(query="手机壳", type="all", page=1, sort="relevance", province=None, city=None, super_factory=None,
                 min_factory_area=None, certificate=None, exclude_ads=None)


def test_supplier_search_reads_the_general_list(site):
    site.script("fetch_company_search", raw("company_search_page1.json.gz"))
    answer = api.suppliers_search(**SUPPLIERS)
    assert list(answer) == ["query", "type", "results", "pagination"]
    assert answer["type"] == "all" and len(answer["results"]) == 20
    assert answer["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 3, "total_count": 2000}
    assert site.made == [("fetch_company_search", ("手机壳", 1, fetch.supplier_filters()))]
    without = api.suppliers_search(**dict(SUPPLIERS, exclude_ads=True))
    assert len(without["results"]) == 17 and not any(row["is_ad"] for row in without["results"])
    assert site.names() == ["fetch_company_search"]          # the same page, kept once


def test_supplier_search_filters_reach_the_list(site):
    site.script("fetch_company_search", raw("company_search_page2.json.gz"))
    api.suppliers_search(**dict(SUPPLIERS, page=2, sort="repeat_rate", province="广东,浙江", city="深圳"))
    assert site.made[0][1] == ("手机壳", 2, {"sortType": "lookback", "province": "广东,浙江", "city": "深圳", "factoryTag": None,
                                           "factorySize": None, "featurePair": None})


@pytest.mark.parametrize("sort, token", [("relevance", None), ("repeat_rate", "lookback"), ("response_rate", "wwResponseRate"),
                                         ("orders", "bookedCount")])
def test_supplier_search_sorts(site, sort, token):
    site.script("fetch_company_search", raw("company_search_page1.json.gz"))
    api.suppliers_search(**dict(SUPPLIERS, sort=sort))
    assert site.made[0][1][2]["sortType"] == token


def test_supplier_search_without_a_match_and_without_a_list(site):
    site.script("fetch_company_search", raw("company_search_no_match.json"))
    answer = api.suppliers_search(**dict(SUPPLIERS, query="qzxvjwkqpl"))
    assert answer["results"] == [] and answer["pagination"]["total_count"] == 0
    site.script("fetch_company_search", {"data": {"msg": "odd"}})
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        api.suppliers_search(**dict(SUPPLIERS, query="x"))


def test_supplier_sales_numbers_follow_the_config_switch(site, monkeypatch):
    assert config.ONE_SIX_EIGHT_EIGHT_SUPPLIER_SALES_NUMBERS is True        # on by the owner's answer of 2026-12-10
    site.script("fetch_company_search", raw("company_search_page1.json.gz"))
    row = api.suppliers_search(**SUPPLIERS)["results"][0]
    assert row["sales_90d"]["amount"] > 0 and isinstance(row["sales_90d"]["orders"], int)
    keys = list(row)
    assert keys.index("sales_90d") == keys.index("performance") + 1
    site.store.clear()
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_SUPPLIER_SALES_NUMBERS", False)
    assert "sales_90d" not in api.suppliers_search(**SUPPLIERS)["results"][0]
    site.store.clear()
    site.script("fetch_factory_search", raw("factory_search_page1.json.gz"))
    assert "sales_90d" not in api.suppliers_search(**FACTORIES)["results"][0]
    site.store.clear()
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_SUPPLIER_SALES_NUMBERS", True)
    factory = api.suppliers_search(**FACTORIES)["results"][0]
    assert factory["sales_90d"]["amount"] > 0 and factory["sales_90d"]["orders"] is None


FACTORIES = dict(SUPPLIERS, type="factories")


def factory_answer(ids, total=1067, pages=54, session="s" * 32):
    rows = [{"factoryInfo": {"userId": member, "company": "x", "type": "normal", "isFactory": "Y"}} for member in ids]
    return {"code": "200", "data": {"OFFER": {"companyWithOfferLists": rows, "totalCount": str(total), "pageCount": str(pages),
                                              "sessionId": session}}}


def test_factory_search_page_one(site):
    site.script("fetch_factory_search", raw("factory_search_page1.json.gz"))
    answer = api.suppliers_search(**dict(FACTORIES, super_factory=True, min_factory_area="10000",
                                         certificate="iso9001", city="深圳"))
    assert list(answer) == ["query", "type", "results", "pagination"] and answer["type"] == "factories"
    assert len(answer["results"]) == 22
    assert answer["pagination"] == {"page": 1, "items_per_page": 20, "total_pages": 54, "total_count": 1067}
    assert site.made == [("fetch_factory_search", ("手机壳", 1, {
        "sortType": None, "province": None, "city": "深圳", "factoryTag": "超级工厂", "factorySize": "GE:10000",
        "featurePair": "118762:1189728"}, ""))]
    assert len(api.suppliers_search(**dict(FACTORIES, super_factory=True, min_factory_area="10000",
                                           certificate="iso9001", city="深圳", exclude_ads=True))["results"]) == 18


def test_a_later_factory_page_takes_the_first_pages_session_and_totals(site):
    pages = {1: factory_answer(["a", "b", "c"]), 3: factory_answer(["g", "h", "i"], total=1099, pages=55, session="other")}
    site.script("fetch_factory_search", lambda query, page, filters, session_id: pages[page])
    answer = api.suppliers_search(**dict(FACTORIES, page=3))
    assert [(args[1], args[3]) for _, args in site.made] == [(1, ""), (3, "s" * 32)]
    assert [row["member_id"] for row in answer["results"]] == ["g", "h", "i"]
    assert answer["pagination"] == {"page": 3, "items_per_page": 20, "total_pages": 54, "total_count": 1067}
    assert "session_id" not in answer
    api.suppliers_search(**dict(FACTORIES, page=1))
    assert len(site.made) == 2          # page 1 was kept


def test_a_factory_page_past_the_count_is_empty_without_a_call(site):
    site.script("fetch_factory_search", factory_answer(["a", "b"], total=30, pages=2))
    answer = api.suppliers_search(**dict(FACTORIES, page=5))
    assert answer["results"] == [] and len(site.made) == 1
    assert answer["pagination"] == {"page": 5, "items_per_page": 20, "total_pages": 2, "total_count": 30}


def test_a_factory_page_that_repeats_page_one_gets_a_new_session(site):
    sessions = iter(["old" * 10, "new" * 10])
    asked = []

    def answer(query, page, filters, session_id):
        asked.append((page, session_id))
        if page == 1:
            return factory_answer(["a", "b", "c", "d"], session=next(sessions))
        return factory_answer(["a", "b", "c", "x"] if session_id.startswith("old") else ["p", "q", "r", "s"])
    site.script("fetch_factory_search", answer)
    found = api.suppliers_search(**dict(FACTORIES, page=2))
    assert asked == [(1, ""), (2, "old" * 10), (1, ""), (2, "new" * 10)]
    assert [row["member_id"] for row in found["results"]] == ["p", "q", "r", "s"]


def test_a_factory_search_without_a_list_is_an_upstream_error(site):
    site.script("fetch_factory_search", {"code": "500", "data": {}})
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        api.suppliers_search(**FACTORIES)
    site.script("fetch_factory_search", raw("factory_search_no_match.json"))
    assert api.suppliers_search(**dict(FACTORIES, query="qzxvjwkqpl"))["results"] == []


def test_every_public_sort_and_filter_has_a_token():
    assert set(refs.SORTS) == {"relevance", "sales", "price_asc", "price_desc"}
    assert set(refs.IMAGE_SORTS) <= set(refs.SORTS)
    assert set(refs.REVIEW_SORTS) == {"recommended", "newest"}
    assert refs.DEFAULT_LANGUAGE == refs.LANGUAGES[0] == "zh" and len(refs.LANGUAGES) == 14
