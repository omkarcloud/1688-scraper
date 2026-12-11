"""Offline tests for one_six_eight_eight/fetch.py: the signature, the token
and visitor-cookie pools, the calls sent as a script, the supplier search's
browser profiles, the fallback pool of a call's last try, and how an answer
is read into the error taxonomy.

    python -m pytest one_six_eight_eight/test_fetch.py -q

No network: every request is answered from a script.
"""
import gzip
import hashlib
import json
import os
import sys
from urllib.parse import parse_qsl, urlsplit

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from one_six_eight_eight import fetch  # noqa: E402
from scraper_utils import pictures  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")
TOKEN = {"_m_h5_tk": "aaaabbbbccccdddd_1796892301941", "_m_h5_tk_enc": "eeeeffff"}
NEW_TOKEN = {"_m_h5_tk": "1111222233334444_1796899999999", "_m_h5_tk_enc": "55556666"}
SIGN_IN = {"code": 5503, "flag": "pc_search_no_login_intercept", "errorMessage": "no login", "success": False}
LIST = {"code": 200, "data": {"OFFER": {"found": 2000, "hasMore": True, "items": []}}}


def fixture(name):
    opener = gzip.open if name.endswith(".gz") else open
    with opener(os.path.join(FIXTURES, name), "rt", encoding="utf-8") as f:
        return f.read()


def ok(data):
    return json.dumps({"api": "x", "data": data, "ret": ["SUCCESS::调用成功"], "v": "1.0"}, ensure_ascii=False)


def refusal(ret):
    return json.dumps({"api": "x", "data": {}, "ret": [ret], "v": "1.0"}, ensure_ascii=False)


class Response:
    def __init__(self, text, status=200, url="https://h5api.m.1688.com/h5/x/1.0/", cookies=None):
        self.text, self.status_code, self.url, self.cookies = text, status, url, cookies or {}


@pytest.fixture
def wire(monkeypatch):
    """Scripted answers for fetch._send, and what was sent. An entry is a
    Response, a text (a 200), or a function of the request."""
    sent, script = [], []

    def send(method, url, label, timeout, **kwargs):
        request = {"method": method, "url": url, "label": label, **kwargs}
        sent.append(request)
        answer = script.pop(0) if len(script) > 1 else script[0]
        answer = answer(request) if callable(answer) else answer
        return answer if isinstance(answer, Response) else Response(answer)

    tokens, visitors = iter([TOKEN, NEW_TOKEN, NEW_TOKEN]), iter(f"visitor{n}" for n in range(1, 40))
    fetch._tokens.reset()
    fetch._visitors.reset()
    monkeypatch.setattr(fetch, "_send", send)
    monkeypatch.setattr(fetch._tokens, "_mint_fn", lambda key, hint: next(tokens))
    monkeypatch.setattr(fetch._visitors, "_mint_fn", lambda key, hint: next(visitors))
    monkeypatch.setattr(fetch._visitors, "min_interval", None)
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    dropped = []
    monkeypatch.setattr(fetch, "_drop_session", lambda: dropped.append(1))
    yield type("Wire", (), {"sent": sent, "script": script, "dropped": dropped})
    fetch._tokens.reset()
    fetch._visitors.reset()


def query_of(request):
    return dict(parse_qsl(urlsplit(request["url"]).query))


def data_of(request):
    return json.loads(dict(parse_qsl(request["data"]))["data"])


def params_of(request):
    return json.loads(data_of(request)["params"])


# ---- the signature -----------------------------------------------------------------------

def test_signed_query_is_the_pages_own():
    data = '{"appId":32517,"params":"{}"}'
    query = fetch._signed_query(fetch.RECOMMEND_CALL, data, "aaaabbbbccccdddd")
    assert [key for key, _ in query] == ["jsv", "appKey", "t", "sign", "api", "v", "type", "timeout", "dataType"]
    as_dict = dict(query)
    assert as_dict["appKey"] == "12574478" and as_dict["api"] == "mtop.relationrecommend.WirelessRecommend.recommend"
    assert as_dict["sign"] == hashlib.md5(f"aaaabbbbccccdddd&{as_dict['t']}&12574478&{data}".encode()).hexdigest()
    reviews = [key for key, _ in fetch._signed_query(fetch.REVIEWS_CALL, "{}", "t")]
    assert reviews == ["jsv", "appKey", "t", "sign", "_bx-login", "api", "v", "dataType", "type", "timeout"]


def test_compact_writes_json_as_the_site_does():
    assert fetch._compact({"keywords": "手机壳", "page": 2, "site": None}) == '{"keywords":"手机壳","page":2,"site":null}'


def test_a_signed_call_sends_the_token_and_reads_the_answer(wire):
    wire.script.append(ok({"rows": 1}))
    ret, data = fetch._signed(fetch.RECOMMEND_CALL, '{"a":1}', "a call", cookies={"cna": "v"})
    assert ret.startswith("SUCCESS") and data == {"rows": 1}
    request = wire.sent[0]
    assert request["method"] == "POST"
    assert request["url"].startswith("https://h5api.m.1688.com/h5/mtop.relationrecommend.wirelessrecommend.recommend/2.0/?")
    assert request["cookies"] == {**TOKEN, "mtop_partitioned_detect": "1", "cna": "v"}
    assert dict(parse_qsl(request["data"])) == {"data": '{"a":1}'}
    assert request["headers"]["origin"] == "https://s.1688.com" and request["headers"]["accept"] == "application/json"
    assert "accept-language" not in request["headers"] and "user-agent" not in request["headers"]
    query = query_of(request)
    assert query["sign"] == hashlib.md5(f"aaaabbbbccccdddd&{query['t']}&12574478&" '{"a":1}'.encode()).hexdigest()


def test_an_expired_token_is_replaced_once_and_the_call_sent_again(wire):
    wire.script.extend([refusal("FAIL_SYS_TOKEN_EXOIRED::令牌过期"), ok({"rows": 2})])
    ret, data = fetch._signed(fetch.RECOMMEND_CALL, "{}", "a call")
    assert data == {"rows": 2} and len(wire.sent) == 2
    assert wire.sent[0]["cookies"]["_m_h5_tk"] == TOKEN["_m_h5_tk"]
    assert wire.sent[1]["cookies"]["_m_h5_tk"] == NEW_TOKEN["_m_h5_tk"]
    assert fetch._tokens.get().value == NEW_TOKEN


def test_a_token_refused_twice_is_an_upstream_error(wire):
    wire.script.append(refusal("FAIL_SYS_TOKEN_EMPTY::令牌为空"))
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        fetch._signed(fetch.RECOMMEND_CALL, "{}", "a call")
    assert len(wire.sent) == 2


@pytest.mark.parametrize("answer", [
    refusal("FAIL_SYS_USER_VALIDATE"),
    json.dumps({"ret": ["RGV587_ERROR::SM::哎哟喂,被挤爆啦,请稍后重试"], "data": {"url": "https://x/_____tmd_____/punish"}}),
    '{"rgv587_flag": "sm", "url": "/service/x/_____tmd_____/punish?x5secdata=xg57"}',
    '<html><script>var url = "//s.1688.com/_____tmd_____/punish?x5secdata=x"</script></html>',
    Response("", status=403),
    Response("", status=429),
])
def test_a_check_answer_is_blocked(wire, answer):
    wire.script.append(answer)
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch._signed(fetch.RECOMMEND_CALL, "{}", "a call")


@pytest.mark.parametrize("answer", [Response("", status=502), "<html>maintenance</html>", '{"no": "ret"}'])
def test_an_unexpected_answer_is_an_upstream_error(wire, answer):
    wire.script.append(answer)
    with pytest.raises(fetch.OneSixEightEightUpstreamError) as error:
        fetch._signed(fetch.RECOMMEND_CALL, "{}", "a call")
    assert not isinstance(error.value, fetch.OneSixEightEightBlocked)


def test_a_jsonp_answer_is_read(wire):
    wire.script.append(" mtopjsonp1(" + ok({"rows": 3}) + ")")
    assert fetch._signed(fetch.TRANSLATE_CALL, "{}", "a call")[1] == {"rows": 3}


def test_other_refusals_are_handed_back_for_the_caller(wire):
    wire.script.append(refusal("SYSTEM_ERROR::null"))
    ret, data = fetch._signed(fetch.REVIEWS_CALL, "{}", "a call")
    assert ret == "SYSTEM_ERROR::null" and data == {}


# ---- the list service --------------------------------------------------------------------

def test_search_sends_the_pages_params_the_visitor_and_the_overseas_cookies(wire):
    wire.script.append(ok(LIST))
    answer = fetch.fetch_search("100%棉 T恤", 3, fetch.list_filters(sort=("price", False), min_price=5, province="广东"))
    assert answer == LIST
    request = wire.sent[0]
    assert data_of(request)["appId"] == 32517
    params = params_of(request)
    assert params["keywords"] == "100%25棉 T恤"            # a bare % is read as the start of an escape
    assert params["beginPage"] == 3 and params["pageSize"] == 60 and params["method"] == "getOfferList"
    assert params["searchScene"] == "pcOfferSearch" and params["verticalProductFlag"] == "pcmarket"
    assert params["sortType"] == "price" and params["descendOrder"] is False
    assert params["priceStart"] == 5 and params["province"] == "广东"
    assert "priceEnd" not in params and "city" not in params and "filtMemberTags" not in params
    assert request["cookies"]["cna"] == "visitor1"
    assert {k: request["cookies"][k] for k in fetch.OVERSEAS_COOKIES} == fetch.OVERSEAS_COOKIES
    assert request["headers"]["referer"].startswith("https://s.1688.com/selloffer/offer_search.htm?keywords=")


def test_search_referer_writes_the_keyword_as_the_site_does():
    assert fetch._search_referer("手机壳") == "https://s.1688.com/selloffer/offer_search.htm?keywords=%CA%D6%BB%FA%BF%C7"
    assert fetch._search_referer(None) == "https://s.1688.com/selloffer/offer_search.htm"
    assert "keywords=" in fetch._search_referer("auriculares inalámbricos 😀")       # not in GBK: sent as UTF-8


def test_list_filters_leave_out_what_was_not_asked():
    assert {k: v for k, v in fetch.list_filters().items() if v is not None} == {}
    filters = fetch.list_filters(sort=("va_sales360", True), free_shipping=True, merchant_tags="3938689",
                                 business_type="1", offer_tags="21186", tags="289794", one_per_supplier="userid",
                                 attributes="1:2;3:4", min_order=2, max_price=9, city="深圳")
    assert filters == {"sortType": "va_sales360", "descendOrder": True, "priceStart": None, "priceEnd": 9,
                       "quantityBegin": 2, "province": None, "city": "深圳", "filtMemberTags": "3938689", "bizType": "1",
                       "freeShipping": 1, "filtOfferTags": "21186", "tags": "289794", "uniqfield": "userid",
                       "featurePair": "1:2;3:4"}
    assert fetch.list_filters(free_shipping=False)["freeShipping"] is None


def test_a_visitor_sent_to_sign_in_is_replaced_once(wire):
    wire.script.extend([ok(SIGN_IN), ok(LIST)])
    assert fetch.fetch_search("手机壳", 5) == LIST
    assert [request["cookies"]["cna"] for request in wire.sent] == ["visitor1", "visitor2"]
    assert fetch._visitors.get().value == "visitor2"
    assert wire.dropped == []


def test_a_list_that_keeps_asking_to_sign_in_is_blocked(wire):
    wire.script.append(ok(SIGN_IN))
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch.fetch_search("手机壳", 5)
    assert len(wire.dropped) == config.MAX_RETRIES          # every retry rides a fresh exit


def test_a_keyword_the_site_cannot_read_is_a_bad_request(wire):
    wire.script.append(ok(json.loads(fixture("search_bad_keyword.json"))))
    with pytest.raises(fetch.OneSixEightEightBadRequest):
        fetch.fetch_search("x", 1)
    assert len(wire.sent) == 1


def test_category_call_sends_no_keyword_and_no_overseas_cookies(wire):
    wire.script.append(ok(LIST))
    fetch.fetch_category_products("1044714", 2, fetch.list_filters(sort=("va_sales360", True)))
    params = params_of(wire.sent[0])
    assert params["postCategoryId"] == 1044714 and params["beginPage"] == 2 and "keywords" not in params
    assert params["sortType"] == "va_sales360"
    assert "oversearegion" not in wire.sent[0]["cookies"]


def test_filters_and_suggestions_calls(wire):
    wire.script.append(ok({"code": 200, "data": {}}))
    fetch.fetch_filters("手机壳")
    assert params_of(wire.sent[0])["method"] == "batchGetNavigationAndConfigData"
    fetch.fetch_suggestions("瑜伽")
    assert data_of(wire.sent[1])["appId"] == 39799
    assert params_of(wire.sent[1]) == {"bizName": "input_suggest", "keyword": "瑜伽", "verticalProductFlag": "pcmarket",
                                       "integrateTrace": True, "type": "offer", "appName": "nodeSearchWork"}


def test_the_visitor_mint_keeps_the_first_value_that_is_let_past_page_three(wire, monkeypatch):
    monkeypatch.setattr(fetch, "new_visitor_value", iter(["closed1", "closed2", "open3"]).__next__)
    wire.script.extend([ok(SIGN_IN), ok(SIGN_IN), ok(LIST)])
    assert fetch._mint_visitor("", None) == "open3"
    assert [request["cookies"]["cna"] for request in wire.sent] == ["closed1", "closed2", "open3"]
    assert params_of(wire.sent[0])["beginPage"] == 5       # a value that is turned away is served pages 1 to 3 all the same


def test_the_visitor_mint_gives_up(wire, monkeypatch):
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_VISITOR_TRIES", 3)
    wire.script.append(ok(SIGN_IN))
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch._mint_visitor("", None)
    assert len(wire.sent) == 3


def test_new_visitor_value_has_the_sites_form():
    value = fetch.new_visitor_value()
    assert len(value) == 24 and value.isalnum() and value != fetch.new_visitor_value()


# ---- pictures ----------------------------------------------------------------------------

def test_image_calls(wire):
    wire.script.extend([ok({"code": 200, "data": {"imageId": "1045608908036263227"}}), ok(LIST), ok(LIST)])
    assert fetch.upload_picture("QUJD") == "1045608908036263227"
    upload = params_of(wire.sent[0])
    assert upload["method"] == "uploadBase64WithRequest" and upload["imageBase64"] == "QUJD"
    assert upload["searchScene"] == "pcImageSearch" and upload["appName"] == "pctusou"
    fetch.fetch_image_search("1045608908036263227", 2, "va_sales360")
    listing = params_of(wire.sent[1])
    assert listing["method"] == "imageOfferSearchService" and listing["imageId"] == "1045608908036263227"
    assert listing["beginPage"] == 2 and listing["sortType"] == "va_sales360" and listing["tab"] == "imageSearch"
    fetch.fetch_similar("https://cbu01.alicdn.com/img/ibank/a.jpg", 1)
    similar = params_of(wire.sent[2])
    assert similar["method"] == "imageSimilarSearchV2" and similar["imageAddress"].endswith("a.jpg")


def test_an_upload_without_an_image_id_is_an_upstream_error(wire):
    wire.script.append(ok({"code": 200, "data": {}}))
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        fetch.upload_picture("QUJD")


def test_a_link_that_is_no_picture_is_a_bad_request(monkeypatch):
    def refuse(*args, **kwargs):
        raise pictures.PictureError("image could not be used: its server answered HTTP 404")
    monkeypatch.setattr(pictures, "fetch_jpeg", refuse)
    with pytest.raises(fetch.OneSixEightEightBadRequest) as error:
        fetch.picture_base64("https://example.com/missing.jpg")
    assert "HTTP 404" in str(error.value)


# ---- reviews, categories, the card services, translation ---------------------------------

def test_reviews_call_is_sent_again_while_it_answers_system_error(wire):
    wire.script.extend([refusal("SYSTEM_ERROR::null"), refusal("SYSTEM_ERROR::null"), ok({"model": [{"id": 1}]})])
    data = fetch.fetch_reviews("800248492172", "兴创五金塑胶", 2, 1, "有图", "common")
    assert data == {"model": [{"id": 1}]} and len(wire.sent) == 3 and wire.dropped == []
    body = data_of(wire.sent[0])
    assert body == {"orderFieldForMtop": 1, "page": 2, "scene": "item", "itemId": 800248492172, "loginId": "兴创五金塑胶",
                    "site": None, "pageSize": 10, "tagName": "有图", "tagType": "common"}
    assert wire.sent[0]["headers"]["origin"] == "https://detail.1688.com"
    assert query_of(wire.sent[0])["_bx-login"] == "new"


def test_reviews_that_stay_on_system_error_are_an_upstream_error(wire):
    wire.script.append(refusal("SYSTEM_ERROR::null"))
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        fetch.fetch_reviews("800248492172", "x", 1, 2, "全部", "common")
    assert len(wire.sent) == config.ONE_SIX_EIGHT_EIGHT_REVIEW_TRIES * config.MAX_RETRIES


def test_rating_summary_call(wire):
    wire.script.append(ok({"model": {}}))
    fetch.fetch_rating_summary("800248492172", "兴创五金塑胶")
    assert data_of(wire.sent[0]) == {"loginId": "兴创五金塑胶", "scene": "item", "offerId": 800248492172, "site": None}
    fetch.fetch_rating_summary("800248492172")
    assert "loginId" not in data_of(wire.sent[1])


def test_categories_call(wire):
    wire.script.append(ok({"data": {"treeData": [{"cateId": "67", "title": "办公、文化"}]}}))
    assert fetch.fetch_categories()["data"]["treeData"][0]["cateId"] == "67"
    assert data_of(wire.sent[0]) == {"version": "alitrading", "userId": 0}
    wire.script[:] = [ok({"data": {}})]
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        fetch.fetch_categories()


def test_card_services(wire):
    wire.script.append(ok({"result": {}}))
    fetch.fetch_supplier_core("b2b-1")
    body = data_of(wire.sent[0])
    assert body["serviceName"] == "factoryCoreInfoService"
    assert json.loads(body["params"]) == {"memberId": "b2b-1", "extendParam": {"query": "", "trafficSource": "factory_card@detail_pc"}}
    fetch.fetch_supplier_registration("b2b-1")
    assert data_of(wire.sent[1])["serviceName"] == "facAuthInfoNoLoginService"
    assert "factory.extra.info" in wire.sent[1]["url"]


def test_translation_call(wire):
    wire.script.append(ok({"data": {"transMap": {"材质": "Material"}}, "failure": "false"}))
    assert fetch.fetch_translations(["材质"], "en") == {"材质": "Material"}
    assert data_of(wire.sent[0])["textList"] == ["材质"]
    assert wire.sent[0]["cookies"]["oversealanguage"] == "en" and wire.sent[0]["cookies"]["oversearegion"] == "GLOBAL"
    wire.script[:] = [ok({"data": {}})]
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        fetch.fetch_translations(["材质"], "es")


# ---- pages -------------------------------------------------------------------------------

def page(text, url="https://detail.1688.com/offer/787646790056.html", status=200):
    return Response(text, status=status, url=url)


def test_product_page_with_its_data(wire):
    html = fixture("product_724823650158.html.gz")
    wire.script.append(page(html))
    assert fetch.fetch_product_page("724823650158") == html
    request = wire.sent[0]
    assert request["method"] == "GET" and request["url"] == "https://detail.1688.com/offer/724823650158.html"
    assert request["cookies"] == {} and request["headers"]["sec-fetch-dest"] == "document"


@pytest.mark.parametrize("answer", [
    page(fixture("product_not_found.html"), url="https://page.1688.com/shtml/static/wrongpage.html"),
    page(fixture("product_not_found.html")),
    page("", status=404),
    page(fixture("product_old.html"), url="https://detail.1688.com/offer/1.html"),
])
def test_a_product_the_site_does_not_have_is_not_found(wire, answer):
    wire.script.append(answer)
    with pytest.raises(fetch.OneSixEightEightNotFound):
        fetch.fetch_product_page("123456789012")
    assert len(wire.sent) == 1                               # never retried


@pytest.mark.parametrize("answer", [
    page('<html><script>var url = "//detail.1688.com/_____tmd_____/punish?x5secdata=x"</script></html>'),
    page("<html><title>登录</title></html>", url="https://login.taobao.com/member/login.jhtml?from=sm"),
    page("", status=403),
])
def test_a_check_page_is_blocked_and_retried_on_a_fresh_exit(wire, answer):
    wire.script.append(answer)
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch.fetch_product_page("787646790056")
    assert len(wire.sent) == config.MAX_RETRIES and len(wire.dropped) >= config.MAX_RETRIES


def test_a_product_page_without_data_is_an_upstream_error(wire):
    wire.script.append(page("<html><title>阿里巴巴</title></html>"))
    with pytest.raises(fetch.OneSixEightEightUpstreamError) as error:
        fetch.fetch_product_page("787646790056")
    assert not isinstance(error.value, fetch.OneSixEightEightBlocked)


def test_every_product_page_takes_a_new_exit(wire, monkeypatch):
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_PAGES_PER_EXIT", 1)
    fetch._local.pages = 0
    wire.script.append(page(fixture("product_724823650158.html.gz")))
    for _ in range(3):
        fetch._local.pages = 1 if wire.sent else 0          # what the page before left on this thread
        fetch.fetch_product_page("724823650158")
    assert len(wire.dropped) == 2                            # the second and the third page each dropped the session


def test_supplier_page(wire):
    html = fixture("supplier_card.html.gz")
    wire.script.append(page(html, url="https://sale.1688.com/factory/card.html"))
    assert fetch.fetch_supplier_page("b2b-221777946497387d9e") == html
    assert wire.sent[0]["url"] == ("https://sale.1688.com/factory/card.html?__existtitle__=1&__removesafearea__=1"
                                   "&memberId=b2b-221777946497387d9e")
    wire.script[:] = [page("<html>_____tmd_____</html>")]
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch.fetch_supplier_page("b2b-1")


def test_description_file(wire):
    text = fixture("description_787646790056.js")
    wire.script.append(Response(text, url="https://itemcdn.tmall.com/1688offer/x"))
    assert fetch.fetch_description("https://itemcdn.tmall.com/1688offer/x") == text
    assert wire.sent[0]["headers"]["sec-fetch-dest"] == "script" and wire.sent[0]["headers"]["referer"] == "https://detail.1688.com/"
    wire.script[:] = [Response("", status=404)]
    assert fetch.fetch_description("https://itemcdn.tmall.com/1688offer/gone") == ""


def test_is_check_page():
    assert fetch.is_check_page('{"rgv587_flag": "sm"}') and fetch.is_check_page("x _____tmd_____ y")
    assert not fetch.is_check_page("<html>ok</html>") and not fetch.is_check_page(None)


# ---- the token mint ----------------------------------------------------------------------

class MintSession:
    def __init__(self, response, sent):
        self.response, self.sent, self.closed = response, sent, False

    def post(self, url, data=None, headers=None, timeout=None):
        self.sent.append({"url": url, "data": data, "headers": headers})
        return self.response

    def close(self):
        self.closed = True


def test_token_mint_reads_the_cookies_an_unsigned_call_sets(monkeypatch):
    sent = []
    session = MintSession(Response(refusal("FAIL_SYS_TOKEN_EMPTY::令牌为空"), cookies=dict(TOKEN)), sent)
    monkeypatch.setattr(fetch.egress, "exit_session", lambda exit, impersonate="chrome": session)
    assert fetch._mint_token("", None) == TOKEN
    assert session.closed and query_of(sent[0])["sign"] == hashlib.md5(
        f"&{query_of(sent[0])['t']}&12574478&{dict(parse_qsl(sent[0]['data']))['data']}".encode()).hexdigest()


def test_token_mint_without_cookies(monkeypatch):
    blocked = MintSession(Response(refusal("FAIL_SYS_USER_VALIDATE")), [])
    monkeypatch.setattr(fetch.egress, "exit_session", lambda exit, impersonate="chrome": blocked)
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch._mint_token("", None)
    odd = MintSession(Response("<html>maintenance</html>"), [])
    monkeypatch.setattr(fetch.egress, "exit_session", lambda exit, impersonate="chrome": odd)
    with pytest.raises(fetch.OneSixEightEightUpstreamError) as error:
        fetch._mint_token("", None)
    assert not isinstance(error.value, fetch.OneSixEightEightBlocked)


# ---- the calls sent as a script ----------------------------------------------------------

def jsonp(data, callback="mtopjsonp1"):
    return f" {callback}({ok(data)})"


def test_a_script_call_is_a_get_with_its_data_in_the_query(wire):
    wire.script.append(jsonp({"rows": 1}))
    ret, data = fetch._signed(fetch.MODULE_CALL, '{"componentKey":"x","params":"{\\"memberId\\":\\"胜德\\"}"}', "a module",
                              cookies={"cna": "v"})
    assert ret.startswith("SUCCESS") and data == {"rows": 1}
    request = wire.sent[0]
    assert request["method"] == "GET" and "data" not in request
    assert request["url"].startswith("https://h5api.m.1688.com/h5/mtop.alibaba.alisite.cbu.server.moduleasyncservice/1.0/?")
    assert [key for key, _ in parse_qsl(urlsplit(request["url"]).query)] == [
        "jsv", "appKey", "t", "sign", "api", "v", "type", "valueType", "dataType", "timeout", "callback", "data"]
    query = query_of(request)
    assert query["jsv"] == "2.7.5" and query["callback"] == "mtopjsonp1" and query["type"] == "jsonp"
    assert query["sign"] == hashlib.md5(f"aaaabbbbccccdddd&{query['t']}&12574478&{query['data']}".encode()).hexdigest()
    assert "%E8%83%9C%E5%BE%B7" in request["url"] and "+" not in request["url"]      # written as encodeURIComponent writes it
    assert request["headers"] == {"accept": "*/*", "sec-fetch-dest": "script", "sec-fetch-mode": "no-cors",
                                  "sec-fetch-site": "same-site", "referer": "https://www.1688.com/"}
    assert request["cookies"] == {**TOKEN, "mtop_partitioned_detect": "1", "cna": "v"}


def test_shop_modules_send_their_key_and_a_visitor_of_their_own(wire):
    wire.script.append(jsonp({"companyName": "x"}))
    assert fetch.fetch_shop_module("shengdecn", fetch.SHOP_CONTACT) == {"companyName": "x"}
    fetch.fetch_shop_module("shengdecn", fetch.SHOP_HEADER, referer="https://shengdecn.1688.com/")
    fetch.fetch_shop_module("b2b-1", fetch.SHOP_CATEGORIES)
    contact, header, categories = (json.loads(query_of(request)["data"]) for request in wire.sent)
    assert contact == {"componentKey": "wp_pc_contactsmall", "params": '{"memberId":"shengdecn"}'}
    assert header["componentKey"] == "wp_pc_common_header"
    assert json.loads(header["params"]) == {"memberId": "shengdecn", "appdata": {"sellerType": "super_factory", "version": "2025V2"}}
    assert categories == {"componentKey": "wp_pc_common_topnav", "params": '{"memberId":"b2b-1"}'}
    visitors = [request["cookies"]["cna"] for request in wire.sent]
    assert len(set(visitors)) == 3 and all(len(value) == 24 for value in visitors)
    assert wire.sent[1]["headers"]["referer"] == "https://shengdecn.1688.com/"
    assert [request["profile"] for request in wire.sent] == [fetch.SHOP_PROFILES[0]] * 3      # a profile the service answers


def test_a_refused_shop_module_is_asked_again_with_another_visitor_and_the_next_profile(wire):
    wire.script.extend([refusal("FAIL_SYS_USER_VALIDATE"), refusal("FAIL_SYS_USER_VALIDATE"), jsonp({"memberId": "x"})])
    assert fetch.fetch_shop_module("x", fetch.SHOP_CATEGORIES) == {"memberId": "x"}
    assert len({request["cookies"]["cna"] for request in wire.sent}) == 3 and len(wire.dropped) == 2
    assert [request["profile"] for request in wire.sent] == list(fetch.SHOP_PROFILES[:3])
    assert "chrome131" not in fetch.SHOP_PROFILES and fetch.IMPERSONATE not in fetch.SHOP_PROFILES


def test_a_session_of_another_profile_is_replaced(monkeypatch):
    built = []
    monkeypatch.setattr(fetch.egress, "exit_session", lambda exit, impersonate="chrome": built.append(impersonate) or object())
    monkeypatch.setattr(fetch.sessions, "close_quietly", lambda sess: None)
    fetch._drop_session()
    first = fetch._session()
    assert fetch._session() is first and built == ["chrome"]
    module = fetch._session("chrome136")
    assert module is not first and fetch._session("chrome136") is module and built == ["chrome", "chrome136"]
    assert fetch._session() is not module and built == ["chrome", "chrome136", "chrome"]
    fetch._drop_session()


def test_factory_search_call(wire):
    wire.script.append(jsonp({"code": "200", "data": {"OFFER": {"companyWithOfferLists": []}}}, "mtopjsonpreqTppId_32517_getCompanyList2"))
    answer = fetch.fetch_factory_search("手机壳", 2, fetch.supplier_filters(sort_type="lookback", city="深圳", super_factory="超级工厂",
                                                                         min_factory_area="GE:10000", certificate="118762:1189728"),
                                        session_id="abc")
    assert answer["data"]["OFFER"]["companyWithOfferLists"] == []
    request = wire.sent[0]
    assert request["method"] == "GET" and request["headers"]["referer"] == "https://s.1688.com/"
    query = query_of(request)
    assert query["jsv"] == "2.7.2" and query["jsonpIncPrefix"] == "reqTppId_32517_getCompanyList"
    assert query["callback"] == "mtopjsonpreqTppId_32517_getCompanyList2"
    assert "cna" not in request["cookies"]
    body = json.loads(query["data"])
    params = json.loads(body["params"])
    assert body["appId"] == 32517 and len(params.pop("pageId")) == 48
    assert params == {"beginPage": 2, "pageSize": 20, "method": "getCompanyList", "verticalProductFlag": "pcfactory",
                      "searchScene": "pcCompanySearch", "charset": "GBK", "keywords": "%CA%D6%BB%FA%BF%C7",
                      "sessionId": "abc", "sortType": "lookback", "city": "深圳", "factoryTag": "超级工厂",
                      "factorySize": "GE:10000", "featurePair": "118762:1189728"}
    fetch.fetch_factory_search("yoga mat", 1)
    first = json.loads(json.loads(query_of(wire.sent[1])["data"])["params"])
    assert first["keywords"] == "yoga%20mat" and first["sessionId"] == "" and "sortType" not in first


# ---- a shop's product list ---------------------------------------------------------------

def test_shop_products_call(wire):
    wire.script.append(json.dumps({"success": True, "content": "<div class=\"item item-odd\">x</div>", "assets": {}}))
    assert fetch.fetch_shop_products("b2b-1", 3, "timedown") == '<div class="item item-odd">x</div>'
    request = wire.sent[0]
    assert request["method"] == "GET" and request["cookies"] == {}
    assert request["url"].startswith("https://winport.m.1688.com/winport/asyncView?")
    query = query_of(request)
    assert query.pop("_").isdigit()
    assert query == {"_lark_module_type": "page", "_lark_source": "mwp", "memberId": "b2b-1", "_lark_need_auth": "true",
                     "pageIndex": "3", "pageSize": "100", "sortType": "timedown", "lastIntervalStat": "allOther",
                     "_async_id": "offerlist:offers"}
    assert request["headers"]["referer"] == "https://winport.m.1688.com/page/offerlist.html?memberId=b2b-1"
    assert request["headers"]["x-requested-with"] == "XMLHttpRequest" and request["headers"]["bx-v"] == "2.5.38"


def test_a_page_past_the_end_of_a_shop_is_empty(wire):
    wire.script.append(json.dumps({"success": True, "content": "\n\n", "assets": {}}))
    assert fetch.fetch_shop_products("b2b-1", 99, "wangpu_score").strip() == ""


def test_an_unknown_shop_is_not_found(wire):
    wire.script.append(fixture("shop_products_unknown.html"))
    with pytest.raises(fetch.OneSixEightEightNotFound):
        fetch.fetch_shop_products("zzzznotaseller", 1, "wangpu_score")
    assert len(wire.sent) == 1


def test_a_refused_shop_list_is_retried(wire):
    wire.script.extend(['<html><script>location="/_____tmd_____/punish?x5secdata=1"</script></html>', Response("", status=503),
                        json.dumps({"success": True, "content": "rows"})])
    assert fetch.fetch_shop_products("b2b-1", 1, "wangpu_score") == "rows"
    assert len(wire.sent) == 3 and len(wire.dropped) == 2
    wire.script[:] = ["<html>something else</html>"]
    with pytest.raises(fetch.OneSixEightEightUpstreamError):
        fetch.fetch_shop_products("b2b-1", 1, "wangpu_score")


# ---- the supplier search list ------------------------------------------------------------

class CompanySession:
    def __init__(self, log, answers, exit, profile):
        self.log, self.answers, self.exit, self.profile, self.cookies = log, answers, exit, profile, {}

    def get(self, url, headers=None, timeout=None):
        self.log.append({"url": url, "headers": headers, "exit": self.exit, "profile": self.profile})
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, Response) else Response(answer)

    def close(self):
        self.log[-1]["closed"] = True


@pytest.fixture
def company(monkeypatch):
    log, answers = [], []
    monkeypatch.setattr(fetch.egress, "exit_session",
                        lambda exit, impersonate="chrome": CompanySession(log, answers, exit, impersonate))
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    fetch._company_resting.clear()
    fetch._company_refusals.clear()
    fetch._company_turn[0] = 0
    yield type("Company", (), {"log": log, "answers": answers})
    fetch._company_resting.clear()
    fetch._company_refusals.clear()
    fetch._company_turn[0] = 0


def test_company_search_call(company):
    company.answers.append(fixture("company_search_no_match.json"))
    answer = fetch.fetch_company_search("手机壳", 2, fetch.supplier_filters(sort_type="lookback", province="广东,浙江", city="深圳"))
    assert answer["data"]["data"]["totalCount"] == 0
    sent = company.log[0]
    path, _, query = sent["url"].partition("?")
    assert path == "https://search.1688.com/service/companySearchBusinessService"
    pairs = [pair.partition("=")[::2] for pair in query.split("&")]
    assert [key for key, _ in pairs] == ["keywords", "async", "asyncCount", "beginPage", "pageSize", "requestId", "startIndex",
                                         "pageName", "sortType", "province", "city"]
    sent_query = dict(pairs)
    assert sent_query["keywords"] == "%CA%D6%BB%FA%BF%C7" and sent_query["beginPage"] == "2" and sent_query["pageSize"] == "20"
    assert sent_query["asyncCount"] == "20" and sent_query["startIndex"] == "0" and sent_query["pageName"] == "supplier"
    assert len(sent_query["requestId"]) == 45 and sent_query["requestId"][32:].isdigit()
    assert sent_query["province"] == "%E5%B9%BF%E4%B8%9C%2C%E6%B5%99%E6%B1%9F"
    assert sent["headers"] == {"accept": "*/*", "origin": "https://s.1688.com", "priority": "u=1, i",
                               "referer": "https://s.1688.com/", "sec-fetch-dest": "empty", "sec-fetch-mode": "cors",
                               "sec-fetch-site": "same-site"}
    assert sent["exit"] == config.ONE_SIX_EIGHT_EIGHT_EXIT and sent["profile"] == fetch.COMPANY_PROFILES[0] and sent["closed"]


def test_a_refused_company_search_is_asked_again_on_the_next_profile(company):
    refused, real = fixture("company_search_refused.json"), fixture("company_search_no_match.json")
    company.answers.extend([refused, refused, real])
    assert fetch.fetch_company_search("手机壳", 1)["data"]["data"]["totalCount"] == 0
    assert [sent["profile"] for sent in company.log] == list(fetch.COMPANY_PROFILES[:3])
    assert [sent["exit"] for sent in company.log] == [config.ONE_SIX_EIGHT_EIGHT_EXIT] * 3
    assert len({sent["url"] for sent in company.log}) == 3          # a new requestId each time


def test_the_last_two_tries_of_a_company_search_leave_from_the_fallback_pool(company):
    company.answers.append(fixture("company_search_refused.json"))
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch.fetch_company_search("手机壳", 1)
    tries = config.ONE_SIX_EIGHT_EIGHT_COMPANY_TRIES
    assert tries == 5 and len(company.log) == tries
    assert [sent["exit"] for sent in company.log] == [config.ONE_SIX_EIGHT_EIGHT_EXIT] * 3 + [config.ONE_SIX_EIGHT_EIGHT_FALLBACK_EXIT] * 2
    assert len({sent["profile"] for sent in company.log}) >= 4
    assert fetch._exit() == config.ONE_SIX_EIGHT_EIGHT_EXIT          # the flag does not outlive the call


def test_company_search_failures_are_upstream_errors(company):
    company.answers.extend([OSError("timed out"), Response("", status=502), "<html>not json</html>", '{"data": null}'])
    for _ in range(2):
        with pytest.raises(fetch.OneSixEightEightUpstreamError):
            fetch.fetch_company_search("手机壳", 1)


def test_a_profile_refused_twice_in_a_row_rests(company, monkeypatch):
    first, second = fetch.COMPANY_PROFILES[:2]
    fetch._company_answered(first, True)
    assert first not in fetch._company_resting
    fetch._company_answered(first, False)          # an answer in between clears the count
    fetch._company_answered(first, True)
    assert first not in fetch._company_resting
    fetch._company_answered(first, True)
    assert fetch._company_resting[first] > fetch.time.time()
    picked = [fetch._company_profile() for _ in range(len(fetch.COMPANY_PROFILES) * 2)]
    assert first not in picked and picked.count(second) >= 2
    monkeypatch.setattr(fetch.time, "time", lambda: fetch._company_resting[first] + 1)
    assert first in [fetch._company_profile() for _ in range(len(fetch.COMPANY_PROFILES))]


def test_a_call_does_not_take_the_same_profile_twice_while_another_is_awake(company):
    first, second, third = fetch.COMPANY_PROFILES[:3]
    fetch._company_resting[second] = fetch.time.time() + 100          # its turn falls to the one after it
    company.answers.append(fixture("company_search_refused.json"))
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch.fetch_company_search("手机壳", 1)
    used = [sent["profile"] for sent in company.log]
    assert second not in used and len(set(used[:4])) == 4
    assert fetch._company_profile(tried=fetch.COMPANY_PROFILES) in fetch.COMPANY_PROFILES      # all tried: any awake one


def test_when_every_profile_rests_the_one_that_rests_shortest_is_taken(company):
    now = fetch.time.time()
    for n, profile in enumerate(fetch.COMPANY_PROFILES):
        fetch._company_resting[profile] = now + 100 + n
    fetch._company_resting[fetch.COMPANY_PROFILES[3]] = now + 5
    assert fetch._company_profile() == fetch.COMPANY_PROFILES[3]


# ---- the fallback pool -------------------------------------------------------------------

def test_the_last_try_of_a_call_leaves_from_the_fallback_pool(monkeypatch):
    monkeypatch.setattr(fetch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    exits, dropped = [], []
    monkeypatch.setattr(fetch, "_drop_session", lambda: dropped.append(1))

    def failing():
        exits.append(fetch._exit())
        raise fetch.OneSixEightEightBlocked("refused")

    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch._retrying(failing)
    assert exits == [config.ONE_SIX_EIGHT_EIGHT_EXIT] * (config.MAX_RETRIES - 1) + [config.ONE_SIX_EIGHT_EIGHT_FALLBACK_EXIT]
    assert len(dropped) == config.MAX_RETRIES + 1          # after every failure, and the fallback session is not kept
    assert fetch._exit() == config.ONE_SIX_EIGHT_EIGHT_EXIT
    exits.clear()
    monkeypatch.setattr(config, "ONE_SIX_EIGHT_EIGHT_FALLBACK_EXIT", None)
    with pytest.raises(fetch.OneSixEightEightBlocked):
        fetch._retrying(failing)
    assert exits == [config.ONE_SIX_EIGHT_EIGHT_EXIT] * config.MAX_RETRIES


def test_a_call_that_passes_at_once_stays_on_the_first_pool(monkeypatch):
    dropped = []
    monkeypatch.setattr(fetch, "_drop_session", lambda: dropped.append(1))
    assert fetch._retrying(fetch._exit) == config.ONE_SIX_EIGHT_EIGHT_EXIT and not dropped
