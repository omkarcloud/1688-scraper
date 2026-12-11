"""1688 transport: plain curl_cffi with chrome TLS. No browser and no login.
Every request leaves through the exit config.ONE_SIX_EIGHT_EIGHT_EXIT names
(a clean datacenter pool; the notes in notes/config/one_six_eight_eight.md
hold the measurements). A retryable failure drops the thread's session, so
the retry rides a fresh exit, and a call's last try rides the pool
config.ONE_SIX_EIGHT_EIGHT_FALLBACK_EXIT names.

Five kinds of upstream:

  signed calls   h5api.m.1688.com/h5/<api>/<version>/, the gateway the
              site's own pages call. Each call is signed:
                  sign = md5(token & t & appKey & data)
              where the token is the first half of the `_m_h5_tk` cookie. A
              call sent without it answers FAIL_SYS_TOKEN_EMPTY and sets the
              cookie (with `_m_h5_tk_enc`). The cookie stamps its own expiry
              150 minutes out and works from any address: one token serves
              every thread (an identity_pool.Pool) and is replaced once when
              the site refuses it (FAIL_SYS_TOKEN_EXOIRED, the site's spelling).
    mtop.relationrecommend.WirelessRecommend.recommend (2.0)
        appId 32517   the list service: getOfferList (search, category),
                      batchGetNavigationAndConfigData (the filter bar),
                      uploadBase64WithRequest / imageOfferSearchService
                      (search by a picture), imageSimilarSearchV2 (products
                      that look like one of the site's own pictures)
        appId 39799   the search box's suggestions
    mtop.1688.trade.service.MtopRateService.queryItemRatedListV2 / queryDsrRateDataV2
                      a product's reviews, and their summary
    mtop.com.alibaba.china.factory.card.common.fn.mtop.tpp.faas
                      the factory card's service factoryCoreInfoService
    mtop.com.alibaba.china.factory.extra.info.mtop.tpp.faas
                      facAuthInfoNoLoginService (a supplier's registration)
    mtop.cbu.national.multilang.pcindex.catelist   the category tree
    mtop.cbu.national.multi.ai.text.trans          the site's own translation
              Two more are sent the way their pages load them, as a script
              (a JSONP GET with the same signature; the POST form of the
              first was refused 14 of 14 on 2026-12-10):
    …WirelessRecommend.recommend, appId 32517, getCompanyList
                      the factory search page's list
    mtop.alibaba.alisite.cbu.server.ModuleAsyncService
                      a shop page's modules: its header, its categories and
                      its contact card. Each call carries a visitor cookie
                      of its own (one value served about 15 calls) and goes
                      out as one of SHOP_PROFILES: the service turns some
                      browser profiles away whatever the token.

  pages       detail.1688.com/offer/<id>.html (the product, as
              `window.context`) and sale.1688.com/factory/card.html (the
              supplier, as `window.$$pageData`). One address is served two
              product pages and then a check page, so every product page
              takes an exit of its own.

  files       the product description, a script file on the site's CDN
              (`var offer_details={"content": …}`), and the caller's picture
              for a search by image.

  the shop    winport.m.1688.com/winport/asyncView, the call the mobile
              shop's list page loads its next rows with: a shop's whole
              product list, 100 a page, as HTML rows. No cookie, no token.

  the supplier search   search.1688.com/service/companySearchBusinessService,
              the supplier search page's list. No cookie and no token: sent
              with a visitor cookie it was refused 4 of 4. The site turns
              one address-and-browser pair away at a time ({"rgv587_flag":
              "sm"} with HTTP 200), so every try takes a new exit and the
              next browser profile of COMPANY_PROFILES, and a profile that
              was refused twice in a row rests for a while (the supplier
              search section below).

The visitor cookie. The list service serves every signed-out visitor the
first three pages of a list and sends some of them to the sign-in page from
there on (code 5503), decided by the `cna` visitor cookie alone: a value
either always gets its deeper pages or never does (measured 2026-12-10:
three of four new values got pages 2 to 34, the fourth pages 2 and 3
only). The scraper writes its own value, checks it once on a fifth page,
shares it with every thread and replaces it when the site turns it away.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  OneSixEightEightUpstreamError  transport failure / 5xx / unexpected body   retryable
  OneSixEightEightBlocked        403 / 429 / the check page or notice         retryable
  OneSixEightEightBadRequest     the site rejected the parameters             never retried
  OneSixEightEightNotFound       unknown product / supplier / category        never retried
"""
import base64
import hashlib
import json
import os
import re
import threading
import time
from urllib.parse import quote, urlencode

import config
import egress
import identity_pool
from one_six_eight_eight.refs import CARD_SITE, COMPANY_SEARCH_SITE, DETAIL_SITE, SEARCH_SITE, SHOP_SITE, gbk_quoted
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import pictures, retry, sessions
from scraper_utils.pages import page_title as _page_title

IMPERSONATE = "chrome"
PAGE_TIMEOUT = 20          # a product page is 100 to 400 KB and arrives in 4 to 7 s (2026-12-10); an exit that hangs is given up for the next
CALL_TIMEOUT = 30          # a list answer is about 1 MB
UPLOAD_TIMEOUT = 60
COMPANY_TIMEOUT = 20       # the supplier search list answers in 3 to 14 s (2026-12-10); an exit that hangs is given up for the next profile and exit

MTOP = "https://h5api.m.1688.com/h5"
APP_KEY = "12574478"                                 # the appKey every page of the site signs with
LIST_APP = 32517                                     # the list service
SUGGEST_APP = 39799                                  # the search box's suggestions
LIST_PAGE_ID = "FbTfF3v9RMHFlPItssOurW2XgDZ658LuKMof0WcB75PDurMC"   # the search page's own id of itself, the same on 2026-12-02 and 2026-12-10

TOKEN_COOKIES = ("_m_h5_tk", "_m_h5_tk_enc")
TOKEN_ERRORS = ("FAIL_SYS_TOKEN_EMPTY", "FAIL_SYS_TOKEN_EXOIRED", "FAIL_SYS_TOKEN_EXPIRED", "FAIL_SYS_ILLEGAL_ACCESS")
CHECK_ERRORS = ("FAIL_SYS_USER_VALIDATE", "RGV587_ERROR")
SYSTEM_ERROR = "SYSTEM_ERROR"                        # the review call's answer for a transient failure, an unknown product and a page past the end
CHECK_MARKERS = ("_____tmd_____", "x5secdata", "rgv587_flag")
SIGN_IN_HOSTS = ("login.1688.com", "login.taobao.com")
NOT_FOUND_TITLE = "404-阿里巴巴"
NOT_FOUND_PATH = "/shtml/static/wrongpage"

CODE_NO_LOGIN = 5503       # the list service sends this visitor to the sign-in page
CODE_BAD_KEYWORD = 5401    # a keyword the list service cannot read
CODE_BAD_IMAGE_ID = 4      # "params invalid": an image id that is no longer kept
CODE_PICTURE = 2110001     # "download picture timeout": the picture link could not be read

# Every call goes out as the site's own page sends it (captured 2026-12-10).
# Left to the session: user-agent, the sec-ch-ua client hints,
# accept-language (it follows the exit) and accept-encoding.
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,image/apng,"
               "*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}
_CALL_HEADERS = {
    "accept": "application/json",
    "content-type": "application/x-www-form-urlencoded",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
}
# the product page loads its description as a script of the site's CDN
# a call its page loads as a script (JSONP): the factory search list, a shop's modules
_SCRIPT_HEADERS = {
    "accept": "*/*",
    "sec-fetch-dest": "script",
    "sec-fetch-mode": "no-cors",
    "sec-fetch-site": "same-site",
}
# the mobile shop's list page asking for its next rows
_SHOP_LIST_HEADERS = {
    "accept": "application/json, text/javascript, */*; q=0.01",
    "bx-v": "2.5.38",
    "priority": "u=1, i",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "x-requested-with": "XMLHttpRequest",
}
# the supplier search page asking for its list
_COMPANY_LIST_HEADERS = {
    "accept": "*/*",
    "origin": SEARCH_SITE,
    "priority": "u=1, i",
    "referer": SEARCH_SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
}
DESCRIPTION_HEADERS = {
    "accept": "*/*",
    "referer": DETAIL_SITE + "/",
    "sec-fetch-dest": "script",
    "sec-fetch-mode": "no-cors",
    "sec-fetch-site": "cross-site",
}

# One row per signed call: the api, its version, and the query params its
# page adds around the signature, in the page's own order.
_SEARCH_PAGE = SEARCH_SITE + "/selloffer/offer_search.htm"
RECOMMEND_CALL = {"api": "mtop.relationrecommend.WirelessRecommend.recommend", "v": "2.0", "jsv": "2.7.4",
                  "before": (), "after": (("type", "originaljson"), ("timeout", "20000"), ("dataType", "jsonp")),
                  "origin": SEARCH_SITE}
CATEGORIES_CALL = dict(RECOMMEND_CALL, api="mtop.cbu.national.multilang.pcindex.catelist", v="1.0")
CARD_CALL = dict(RECOMMEND_CALL, api="mtop.com.alibaba.china.factory.card.common.fn.mtop.tpp.faas", v="1.0")
CARD_EXTRA_CALL = dict(RECOMMEND_CALL, api="mtop.com.alibaba.china.factory.extra.info.mtop.tpp.faas", v="1.0")
REVIEWS_CALL = {"api": "mtop.1688.trade.service.MtopRateService.queryItemRatedListV2", "v": "1.0", "jsv": "2.7.4",
                "before": (("_bx-login", "new"),),
                "after": (("dataType", "jsonp"), ("type", "originaljson"), ("timeout", "20000")),
                "origin": DETAIL_SITE}
RATINGS_CALL = dict(REVIEWS_CALL, api="mtop.1688.trade.service.MtopRateService.queryDsrRateDataV2", before=())
TRANSLATE_CALL = {"api": "mtop.cbu.national.multi.ai.text.trans", "v": "1.0", "jsv": "2.7.2",
                  "before": (("ecode", "1"), ("type", "json"), ("valueType", "string")), "after": (("dataType", "jsonp"),),
                  "origin": "https://pages-fast.1688.com"}
# The two calls sent as a script (`jsonp`): a GET with `data` in the query, answered wrapped in the callback.
FACTORY_LIST_CALL = {"api": "mtop.relationrecommend.WirelessRecommend.recommend", "v": "2.0", "jsv": "2.7.2",
                     "before": (),
                     "after": (("jsonpIncPrefix", "reqTppId_32517_getCompanyList"), ("type", "jsonp"), ("dataType", "jsonp"),
                               ("callback", "mtopjsonpreqTppId_32517_getCompanyList2")),
                     "origin": SEARCH_SITE, "jsonp": True}
MODULE_CALL = {"api": "mtop.alibaba.alisite.cbu.server.ModuleAsyncService", "v": "1.0", "jsv": "2.7.5",
               "before": (),
               "after": (("type", "jsonp"), ("valueType", "string"), ("dataType", "jsonp"), ("timeout", "10000"),
                         ("callback", "mtopjsonp1")),
               "origin": "https://www.1688.com", "jsonp": True}

LIST_PAGE_SIZE = 60                # the search page's own size (100 is the largest the call serves; 101 falls back to 60)
REVIEWS_PAGE_SIZE = 10             # what the review call serves, whatever size is asked
SUPPLIERS_PAGE_SIZE = 20           # both supplier lists: the size their pages ask for (the general list serves no more)
SHOP_PAGE_SIZE = 100               # the largest size the shop's list serves (200, 500 and 1,000 answered 100 rows)
SHOP_HEADER, SHOP_CATEGORIES, SHOP_CONTACT = "wp_pc_common_header", "wp_pc_common_topnav", "wp_pc_contactsmall"
UNKNOWN_SHOP_MARKER = "/page/archive.html?memberId="      # the shop list's answer for a member the site does not know: a small page that leads there
# The browser profiles a shop page's modules answer, in the order a call's tries take them. From the pod on
# 2026-12-10, two tries on each of two pools per module: edge101 12 of 12, chrome136 11 of 12, chrome124 10 of 12;
# chrome131 and the pod's own `chrome` (Chrome 154) 0 of 12. The token works under any of them.
SHOP_PROFILES = ("chrome136", "edge101", "chrome124")
# The browser profiles the supplier search list answers, in the order they are tried. From the pod on 2026-12-10,
# two pools each: chrome136, safari17_0, edge101 and safari260 passed both, chrome124 one; chrome131 neither.
COMPANY_PROFILES = ("chrome136", "safari17_0", "edge101", "safari260", "chrome124")
VISITOR_PROBE = {"keywords": "手机壳", "beginPage": 5, "pageSize": 20}    # the call a new visitor cookie is checked with: a value that is turned away is served pages 1 to 3 all the same

# The site's overseas cookies: with them the list service reads a keyword in
# any language ("wireless earbuds": 2,000 matches with them, 103 without;
# 2026-12-10). Prices stay in CNY and titles in Chinese.
OVERSEAS_COOKIES = {"oversearegion": "GLOBAL", "overseacountries": "US", "overseacurrency": "USD", "oversealanguage": "en"}

PICTURE_USER_AGENT = "OneSixEightEightScraper/1.0 (https://1688-scraper.omkar.cloud; picture download for a search by image)"
PICTURE_MAX_SIDE = 800             # the upload is re-encoded to stay far under the size the site reads (491 KB passed, 960 KB got an empty answer)
PICTURE_QUALITY = 85

_JSONP_RE = re.compile(r"^\s*[\w$.]+\s*\(")


class OneSixEightEightUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class OneSixEightEightBlocked(OneSixEightEightUpstreamError, Blocked):
    """403 / 429, the check page or the check notice — retryable on a fresh exit."""


class OneSixEightEightBadRequest(BadRequest):
    """The site rejected the parameters — never retried."""


class OneSixEightEightNotFound(NotFound):
    """No such product, supplier or category — never retried."""


def dump_debug(name, text):
    """Keep a refused answer in $ONE_SIX_EIGHT_EIGHT_DEBUG_DIR for a post-mortem."""
    from scraper_utils import debug
    debug.dump("ONE_SIX_EIGHT_EIGHT_DEBUG_DIR", name, text)


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). It carries nothing of its own: the token and the visitor
# cookie live in the pools below and are sent with each call.
_local = threading.local()


def _exit():
    """The exit a new session takes: config.ONE_SIX_EIGHT_EIGHT_EXIT, and on
    a call's last try (run_flagged's flag) the pool behind it, when one is
    named: a call the first pool refused twice then leaves from other
    addresses in other countries."""
    fallback = getattr(_local, "last_try", False) and config.ONE_SIX_EIGHT_EIGHT_FALLBACK_EXIT
    _local.on_fallback = bool(fallback) or getattr(_local, "on_fallback", False)
    return fallback or config.ONE_SIX_EIGHT_EIGHT_EXIT


def _session(profile=None):
    """The thread's session. A call that names a browser profile of its own
    (a shop page's modules) gets a session of that profile: the one the
    thread holds is replaced when it is of another."""
    profile = profile or IMPERSONATE
    if getattr(_local, "profile", profile) != profile:
        sessions.drop(_local)
    _local.profile = profile
    return sessions.thread_session(_local, lambda: egress.exit_session(_exit(), impersonate=profile))


def _drop_session():
    """Close the thread's session so the retry rides a fresh exit."""
    sessions.drop(_local)
    _local.pages = 0


def _retrying(fn):
    """fn() under the shared retry policy: only OneSixEightEightUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once.
    The last try is flagged, so its session rides the fallback pool; that
    session is not kept."""
    try:
        return retry.run_flagged(fn, config, OneSixEightEightUpstreamError, lambda e: _drop_session(), _local,
                                 flag="last_try")
    finally:
        if getattr(_local, "on_fallback", False):
            _drop_session()
            _local.on_fallback = False


def is_check_page(text):
    """True for the site's check page or check notice (a captcha, or a redirect to one)."""
    head = (text or "")[:6000]
    return any(marker in head for marker in CHECK_MARKERS)


def _send(method, url, label, timeout, profile=None, **kwargs):
    try:
        sess = _session(profile)
        if "cookies" in kwargs:
            # a call sends the cookies it is given and nothing else: what an
            # earlier answer set on this thread's session is dropped
            sess.cookies.clear()
        return sess.request(method, url, timeout=timeout, **kwargs)
    except Exception as e:
        raise OneSixEightEightUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")


# ---- the token of the signed calls ---------------------------------------------------

def _compact(value):
    """JSON as the site's scripts write it (JSON.stringify): no spaces, text as it is."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _signed_query(call, data, token):
    stamp = str(int(time.time() * 1000))
    sign = hashlib.md5(f"{token}&{stamp}&{APP_KEY}&{data}".encode()).hexdigest()
    return [("jsv", call["jsv"]), ("appKey", APP_KEY), ("t", stamp), ("sign", sign), *call["before"],
            ("api", call["api"]), ("v", call["v"]), *call["after"]]


def _call_url(call):
    return f"{MTOP}/{call['api'].lower()}/{call['v']}/"


def _call_headers(call, referer=None):
    return {**_CALL_HEADERS, "origin": call["origin"], "referer": referer or call["origin"] + "/"}


def _suggest_data(query):
    return _compact({"appId": SUGGEST_APP, "params": _compact({
        "bizName": "input_suggest", "keyword": query, "verticalProductFlag": "pcmarket", "integrateTrace": True,
        "type": "offer", "appName": "nodeSearchWork"})})


def _mint_token(key, hint):
    """The pool's mint: one suggestions call sent without a token. The site
    answers FAIL_SYS_TOKEN_EMPTY and sets the two token cookies."""
    data = _suggest_data("手机壳")
    sess = egress.exit_session(_exit(), impersonate=IMPERSONATE)      # its own: it must carry no cookie
    try:
        resp = sess.post(_call_url(RECOMMEND_CALL) + "?" + urlencode(_signed_query(RECOMMEND_CALL, data, "")),
                         data=urlencode({"data": data}), headers=_call_headers(RECOMMEND_CALL, _SEARCH_PAGE),
                         timeout=CALL_TIMEOUT)
    except Exception as e:
        raise OneSixEightEightUpstreamError(f"request failed for the token call: {type(e).__name__}: {e}")
    finally:
        sessions.close_quietly(sess)
    found = {name: resp.cookies.get(name) for name in TOKEN_COOKIES}
    if not all(found.values()):
        if is_check_page(resp.text) or any(error in (resp.text or "")[:400] for error in CHECK_ERRORS):
            raise OneSixEightEightBlocked("the check notice for the token call")
        raise OneSixEightEightUpstreamError(f"the token call set no token: {(resp.text or '')[:120]!r}")
    return found


_tokens = identity_pool.Pool("1688-token", _mint_token, max_age=lambda: config.ONE_SIX_EIGHT_EIGHT_TOKEN_MAX_AGE_S)


def _ret(payload):
    values = payload.get("ret")
    return "; ".join(str(v) for v in values) if isinstance(values, list) else str(values)


def _decode(resp, label):
    """The JSON a signed call answered, also when it came wrapped as JSONP."""
    text = resp.text or ""
    try:
        return json.loads(text)
    except ValueError:
        pass
    wrapped = _JSONP_RE.match(text)
    if wrapped:
        try:
            return json.loads(text[wrapped.end():].rstrip().rstrip(";").rstrip()[:-1])
        except ValueError:
            pass
    if is_check_page(text):
        raise OneSixEightEightBlocked(f"the check page for {label}")
    raise OneSixEightEightUpstreamError(f"non-JSON answer for {label}: {text[:120]!r}")


def _signed(call, data, label, referer=None, cookies=None, timeout=CALL_TIMEOUT, profile=None):
    """One signed call -> (ret, the answer's `data`). `data` is the JSON text
    the call sends: in the body of a POST, or for a call its page loads as a
    script (`jsonp`) in the query of a GET, with the browser profile the
    caller names. A refused token is replaced once for every thread and
    the call is sent again; the check notice is OneSixEightEightBlocked. A
    ret that is neither a success nor a token or check refusal is handed
    back for the caller to read."""
    ident = _tokens.get()
    for attempt in (1, 2):
        jar = {**ident.value, "mtop_partitioned_detect": "1", **(cookies or {})}
        token = jar["_m_h5_tk"].split("_")[0]
        query = _signed_query(call, data, token)
        if call.get("jsonp"):
            # the page's own script loader writes the query with encodeURIComponent
            link = _call_url(call) + "?" + urlencode(query + [("data", data)], quote_via=quote, safe="!'()*")
            resp = _send("GET", link, label, timeout, profile=profile,
                         headers={**_SCRIPT_HEADERS, "referer": referer or call["origin"] + "/"}, cookies=jar)
        else:
            resp = _send("POST", _call_url(call) + "?" + urlencode(query), label, timeout,
                         data=urlencode({"data": data}), headers=_call_headers(call, referer), cookies=jar)
        if resp.status_code in (403, 429):
            raise OneSixEightEightBlocked(f"HTTP {resp.status_code} for {label}")
        if resp.status_code != 200:
            raise OneSixEightEightUpstreamError(f"HTTP {resp.status_code} for {label}")
        payload = _decode(resp, label)
        if not isinstance(payload, dict) or "ret" not in payload:
            if is_check_page(resp.text):
                raise OneSixEightEightBlocked(f"the check notice for {label}")
            raise OneSixEightEightUpstreamError(f"unexpected answer for {label}: {(resp.text or '')[:160]!r}")
        ret = _ret(payload)
        if any(error in ret for error in CHECK_ERRORS):
            dump_debug("check_notice", resp.text)
            raise OneSixEightEightBlocked(f"the check notice for {label}")
        if any(error in ret for error in TOKEN_ERRORS):
            if attempt == 1:
                ident = _tokens.get(replace=ident)
                continue
            raise OneSixEightEightUpstreamError(f"{label}: the token was refused twice ({ret[:80]})")
        data_out = payload.get("data")
        return ret, data_out if isinstance(data_out, dict) else {}
    raise OneSixEightEightUpstreamError(f"{label}: the token was refused twice")


def _succeeded(ret, label):
    if not ret.startswith("SUCCESS"):
        raise OneSixEightEightUpstreamError(f"{label} answered {ret[:160]!r}")


# ---- the list service ----------------------------------------------------------------

def _recommend(app_id, params, label, referer=None, cookies=None, timeout=CALL_TIMEOUT):
    """One call of the recommend gateway -> the service's own answer
    ({code, data, success, errorMessage, …})."""
    data = _compact({"appId": app_id, "params": _compact(params)})
    ret, answer = _signed(RECOMMEND_CALL, data, label, referer=referer or _SEARCH_PAGE, cookies=cookies, timeout=timeout)
    _succeeded(ret, label)
    return answer


def new_visitor_value():
    """A visitor cookie of the form the site's own counter hands out: 24
    characters of base64."""
    return base64.b64encode(os.urandom(18)).decode().replace("+", "a").replace("/", "b")


def _mint_visitor(key, hint):
    """The pool's mint: a new visitor cookie, checked on the fifth page of
    a search. A value the list service sends to the sign-in page (code 5503)
    is thrown away and the next one is tried."""
    params = _list_params("getOfferList", "pcOfferSearch", **VISITOR_PROBE)
    for _ in range(config.ONE_SIX_EIGHT_EIGHT_VISITOR_TRIES):
        value = new_visitor_value()
        answer = _recommend(LIST_APP, params, "the visitor cookie check", cookies={"cna": value})
        if answer.get("code") != CODE_NO_LOGIN:
            return value
    raise OneSixEightEightBlocked(
        f"no visitor cookie was let past page 3 in {config.ONE_SIX_EIGHT_EIGHT_VISITOR_TRIES} tries")


_visitors = identity_pool.Pool("1688-visitor", _mint_visitor,
                               min_interval=lambda: config.ONE_SIX_EIGHT_EIGHT_VISITOR_REFRESH_INTERVAL_S)


def _list_params(method, scene, **extra):
    params = {"beginPage": 1, "pageSize": LIST_PAGE_SIZE, "method": method, "pageId": LIST_PAGE_ID,
              "searchScene": scene, "verticalProductFlag": "pcmarket", "charset": "GBK", "spm": "a26352.13672862"}
    params.update({k: v for k, v in extra.items() if v is not None})
    return params


def _search_referer(query):
    if not query:
        return _SEARCH_PAGE
    try:
        return _SEARCH_PAGE + "?keywords=" + quote(query.encode("gbk"))
    except UnicodeEncodeError:
        return _SEARCH_PAGE + "?keywords=" + quote(query)


def _list_call(params, label, referer=None, overseas=False):
    """One call of the list service, with the shared visitor cookie. A
    visitor cookie the site turns away (code 5503) is replaced once for
    every thread and the call is sent again."""
    def once():
        ident = _visitors.get()
        for attempt in (1, 2):
            cookies = {"cna": ident.value, **(OVERSEAS_COOKIES if overseas else {})}
            answer = _recommend(LIST_APP, params, label, referer=referer, cookies=cookies)
            if answer.get("code") != CODE_NO_LOGIN:
                return answer
            if attempt == 1:
                ident = _visitors.get(replace=ident)
        raise OneSixEightEightBlocked(f"{label}: the list service asks this visitor to sign in")
    return _retrying(once)


def list_filters(sort=None, min_price=None, max_price=None, min_order=None, province=None, city=None,
                 merchant_tags=None, business_type=None, free_shipping=None, offer_tags=None, tags=None,
                 one_per_supplier=None, attributes=None):
    """The list call's own keys for the filters and the sort, as the site's
    filter bar sends them. `sort` is (sortType, descendOrder)."""
    sort_type, descending = sort or (None, None)
    return {
        "sortType": sort_type, "descendOrder": descending,
        "priceStart": min_price, "priceEnd": max_price, "quantityBegin": min_order,
        "province": province, "city": city,
        "filtMemberTags": merchant_tags, "bizType": business_type,
        "freeShipping": 1 if free_shipping else None,
        "filtOfferTags": offer_tags, "tags": tags,
        "uniqfield": one_per_supplier, "featurePair": attributes,
    }


def fetch_search(query, page, filters=None):
    """One page of a keyword search: the list service's answer
    ({code, data: {OFFER: {found, hasMore, items}}}). A keyword it cannot
    read is OneSixEightEightBadRequest."""
    label = f"search {query!r} page {page}"
    # the list service reads a bare % as the start of an escape (code 5401)
    params = _list_params("getOfferList", "pcOfferSearch", beginPage=page, keywords=query.replace("%", "%25"),
                          **(filters or {}))
    answer = _list_call(params, label, referer=_search_referer(query), overseas=True)
    if answer.get("code") == CODE_BAD_KEYWORD:
        raise OneSixEightEightBadRequest("1688 could not read this search text.")
    return answer


def fetch_filters(query):
    """The filter bar of a keyword search (sorts, areas, merchant kinds, tags, attributes)."""
    label = f"filters of {query!r}"
    params = _list_params("batchGetNavigationAndConfigData", "pcOfferSearch", keywords=query.replace("%", "%25"))
    answer = _list_call(params, label, referer=_search_referer(query), overseas=True)
    if answer.get("code") == CODE_BAD_KEYWORD:
        raise OneSixEightEightBadRequest("1688 could not read this search text.")
    return answer


def fetch_category_products(category_id, page, filters=None):
    """One page of a category's products: the list call with `postCategoryId`
    and no keyword. A category the site does not know answers no list at
    all (the parser says so)."""
    params = _list_params("getOfferList", "pcOfferSearch", beginPage=page, postCategoryId=int(category_id),
                          **(filters or {}))
    return _list_call(params, f"category {category_id} page {page}")


def fetch_suggestions(query):
    """The search box's suggestions for a text."""
    label = f"suggestions for {query!r}"
    params = {"bizName": "input_suggest", "keyword": query, "verticalProductFlag": "pcmarket", "integrateTrace": True,
              "type": "offer", "appName": "nodeSearchWork"}
    return _retrying(lambda: _recommend(SUGGEST_APP, params, label, referer=_search_referer(query)))


# ---- search by a picture -------------------------------------------------------------

_IMAGE_COMMON = {"searchScene": "pcImageSearch", "appName": "pctusou"}     # the image search page's own common params


def picture_base64(link):
    """The caller's picture, downloaded and re-encoded as a JPEG the site
    reads -> its base64 text. A link that is no picture is a BadRequest."""
    try:
        jpeg = pictures.fetch_jpeg(link, user_agent=PICTURE_USER_AGENT, max_side=PICTURE_MAX_SIDE,
                                   quality=PICTURE_QUALITY)
    except pictures.PictureError as e:
        raise OneSixEightEightBadRequest(str(e))
    return base64.b64encode(jpeg).decode()


def upload_picture(picture):
    """Send a picture (base64 text) the way the search box does -> the
    site's id of it, for fetch_image_search."""
    params = dict(_IMAGE_COMMON, beginPage=1, pageSize=LIST_PAGE_SIZE, method="uploadBase64WithRequest",
                  imageBase64=picture)

    def once():
        answer = _recommend(LIST_APP, params, "picture upload", cookies={"cna": _visitors.get().value},
                            timeout=UPLOAD_TIMEOUT)
        image_id = (answer.get("data") or {}).get("imageId") if isinstance(answer.get("data"), dict) else None
        if not image_id:
            raise OneSixEightEightUpstreamError(
                f"the picture upload answered no image id: {str(answer.get('errorMessage') or answer)[:120]!r}")
        return str(image_id)
    return _retrying(once)


def fetch_image_search(image_id, page, sort_type=None):
    """One page of the products that match an uploaded picture. An image id
    the site no longer keeps answers code 4 (the caller uploads again)."""
    params = dict(_IMAGE_COMMON, beginPage=page, pageSize=LIST_PAGE_SIZE, method="imageOfferSearchService",
                  imageId=image_id, tab="imageSearch")
    if sort_type:
        params["sortType"] = sort_type
    return _list_call(params, f"image search {image_id} page {page}")


def fetch_similar(image_link, page):
    """One page of the products that look like one of the site's own
    pictures (a product's main image)."""
    params = dict(_IMAGE_COMMON, beginPage=page, pageSize=LIST_PAGE_SIZE, method="imageSimilarSearchV2",
                  tab="imageSearch", imageAddress=image_link)
    return _list_call(params, f"similar products page {page}")


# ---- categories ----------------------------------------------------------------------

def fetch_categories():
    """The site's category tree (three levels)."""
    def once():
        ret, data = _signed(CATEGORIES_CALL, _compact({"version": "alitrading", "userId": 0}), "categories",
                            referer=_SEARCH_PAGE)
        _succeeded(ret, "categories")
        tree = (data.get("data") or {}).get("treeData") if isinstance(data.get("data"), dict) else None
        if not isinstance(tree, list) or not tree:
            raise OneSixEightEightUpstreamError("the category call answered no tree")
        return data
    return _retrying(once)


# ---- reviews -------------------------------------------------------------------------

def fetch_rating_summary(product_id, login_id=None):
    """The review summary of a product: the tabs with their counts, the
    score, the fulfilment rates. A product without reviews, and one the
    site does not know, answer no `model`."""
    label = f"review summary of {product_id}"
    body = {"loginId": login_id, "scene": "item", "offerId": int(product_id), "site": None}
    if not login_id:
        body.pop("loginId")

    def once():
        ret, data = _signed(RATINGS_CALL, _compact(body), label)
        _succeeded(ret, label)
        return data
    return _retrying(once)


def fetch_reviews(product_id, login_id, page, order, tag_name, tag_type):
    """One page of a product's reviews (10 a page). The call answers
    SYSTEM_ERROR for a transient failure as it does for a page past the
    end, so it is sent again up to config.ONE_SIX_EIGHT_EIGHT_REVIEW_TRIES
    times on the same session; the caller asks only for pages the summary
    says exist."""
    label = f"reviews of {product_id} page {page}"
    body = _compact({"orderFieldForMtop": order, "page": page, "scene": "item", "itemId": int(product_id),
                     "loginId": login_id, "site": None, "pageSize": REVIEWS_PAGE_SIZE, "tagName": tag_name,
                     "tagType": tag_type})

    def once():
        ret = ""
        for attempt in range(config.ONE_SIX_EIGHT_EIGHT_REVIEW_TRIES):
            if attempt:
                time.sleep(config.ONE_SIX_EIGHT_EIGHT_REVIEW_PAUSE_S)
            ret, data = _signed(REVIEWS_CALL, body, label)
            if ret.startswith("SUCCESS"):
                return data
            if SYSTEM_ERROR not in ret:
                break
        raise OneSixEightEightUpstreamError(f"{label} answered {ret[:120]!r}")
    return _retrying(once)


# ---- the factory card's services -----------------------------------------------------

def _card_service(call, service, params, label):
    def once():
        ret, data = _signed(call, _compact({"serviceName": service, "params": _compact(params)}), label,
                            referer=_SEARCH_PAGE)
        _succeeded(ret, label)
        return data
    return _retrying(once)


def fetch_supplier_core(member_id):
    """The factory card's own record of a supplier, as the card page loads it."""
    params = {"memberId": member_id, "extendParam": {"query": "", "trafficSource": "factory_card@detail_pc"}}
    return _card_service(CARD_CALL, "factoryCoreInfoService", params, f"supplier {member_id}")


def fetch_supplier_registration(member_id):
    """A supplier's business registration, as the card page loads it."""
    return _card_service(CARD_EXTRA_CALL, "facAuthInfoNoLoginService", {"memberId": member_id},
                         f"registration of supplier {member_id}")


# ---- a supplier's shop ---------------------------------------------------------------

def fetch_shop_products(member_id, page, sort_type):
    """One page of a shop's whole product list (100 a page), the way the
    mobile shop's list page loads its next rows -> the rows as HTML ('' for
    a page past the end). A member the site does not know ->
    OneSixEightEightNotFound."""
    label = f"products of shop {member_id} page {page}"
    query = [("_lark_module_type", "page"), ("_lark_source", "mwp"), ("memberId", member_id), ("_lark_need_auth", "true"),
             ("pageIndex", page), ("pageSize", SHOP_PAGE_SIZE), ("sortType", sort_type), ("lastIntervalStat", "allOther"),
             ("_async_id", "offerlist:offers")]
    headers = {**_SHOP_LIST_HEADERS, "referer": f"{SHOP_SITE}/page/offerlist.html?memberId={quote(member_id, safe='')}"}

    def once():
        link = f"{SHOP_SITE}/winport/asyncView?" + urlencode(query + [("_", int(time.time() * 1000))])
        resp = _send("GET", link, label, CALL_TIMEOUT, headers=headers, cookies={})
        text = resp.text or ""
        if resp.status_code in (403, 429):
            raise OneSixEightEightBlocked(f"HTTP {resp.status_code} for {label}")
        if resp.status_code >= 500:
            raise OneSixEightEightUpstreamError(f"HTTP {resp.status_code} for {label}")
        try:
            payload = json.loads(text)
        except ValueError:
            payload = None
        if isinstance(payload, dict) and isinstance(payload.get("content"), str):
            return payload["content"]
        if UNKNOWN_SHOP_MARKER in text:
            raise OneSixEightEightNotFound(f"supplier {member_id} not found")
        if is_check_page(text) or any(host in text[:2000] for host in SIGN_IN_HOSTS):
            dump_debug("check_page", text)
            raise OneSixEightEightBlocked(f"the check page for {label}")
        raise OneSixEightEightUpstreamError(f"{label} answered no list (HTTP {resp.status_code}): {text[:120]!r}")
    return _retrying(once)


def fetch_shop_module(member_id, key, referer=None):
    """One module of a supplier's shop page (SHOP_HEADER, SHOP_CATEGORIES or
    SHOP_CONTACT), as the shop page loads it -> the module's answer (a
    member the site does not know, and a shop without a contact card,
    answer an empty one). Every try sends a visitor cookie of its own (one
    value served about 15 calls, and a new one costs nothing) and takes the
    next profile of SHOP_PROFILES: the service turns some browser profiles
    away on every exit, whatever the token."""
    label = f"shop module {key} of {member_id}"
    params = {"memberId": member_id}
    if key == SHOP_HEADER:
        params["appdata"] = {"sellerType": "super_factory", "version": "2025V2"}
    data = _compact({"componentKey": key, "params": _compact(params)})
    tries = [0]

    def once():
        profile = SHOP_PROFILES[tries[0] % len(SHOP_PROFILES)]
        tries[0] += 1
        ret, answer = _signed(MODULE_CALL, data, label, referer=referer, cookies={"cna": new_visitor_value()},
                              profile=profile)
        _succeeded(ret, label)
        return answer
    return _retrying(once)


# ---- the supplier search -------------------------------------------------------------

def _random_text(length):
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    return "".join(alphabet[byte % len(alphabet)] for byte in os.urandom(length))


def supplier_filters(sort_type=None, province=None, city=None, super_factory=None, min_factory_area=None,
                     certificate=None):
    """The supplier lists' own keys for the sort and the filters. The last
    three are read by the factory list only."""
    return {"sortType": sort_type, "province": province, "city": city, "factoryTag": super_factory,
            "factorySize": min_factory_area, "featurePair": certificate}


def fetch_factory_search(query, page, filters=None, session_id=""):
    """One page of the factory search list (appId 32517, getCompanyList), sent
    as the factory search page sends it: a script, with a page id made up
    per call. Pages 2 and up take the `sessionId` page 1 answered. -> the
    service's own answer ({code, data: {OFFER: {companyWithOfferLists,
    totalCount, pageCount, sessionId}}})."""
    label = f"factory search {query!r} page {page}"
    params = {"beginPage": page, "pageSize": SUPPLIERS_PAGE_SIZE, "method": "getCompanyList", "pageId": _random_text(48),
              "verticalProductFlag": "pcfactory", "searchScene": "pcCompanySearch", "charset": "GBK",
              "keywords": gbk_quoted(query), "sessionId": session_id or ""}
    params.update({k: v for k, v in (filters or {}).items() if v is not None})
    data = _compact({"appId": LIST_APP, "params": _compact(params)})

    def once():
        ret, answer = _signed(FACTORY_LIST_CALL, data, label)
        _succeeded(ret, label)
        return answer
    return _retrying(once)


# The supplier search list turns away about one new exit in eight whatever
# the profile (2026-12-10: 71 of 82 tries answered, the refusals on 11
# different addresses), and a profile hammered on its own is refused on
# every exit for about 6 minutes. So every try takes a new exit and the next
# profile, and a profile refused twice in a row rests.
_company_lock = threading.Lock()
_company_resting = {}          # profile -> the time it may be tried again
_company_refusals = {}         # profile -> refusals in a row
_company_turn = [0]


def _company_profile(tried=()):
    """The next browser profile for the supplier search list: round robin
    over the profiles that are not resting, one this call has not `tried`
    yet first; when all rest, the one that rests the shortest."""
    now = time.time()
    with _company_lock:
        start = _company_turn[0]
        _company_turn[0] = (start + 1) % len(COMPANY_PROFILES)
        order = COMPANY_PROFILES[start:] + COMPANY_PROFILES[:start]
        awake = [profile for profile in order if _company_resting.get(profile, 0) <= now]
        if awake:
            return next((profile for profile in awake if profile not in tried), awake[0])
        return min(order, key=lambda profile: _company_resting[profile])


def _company_answered(profile, refused):
    """Keep the profile's count: two refusals in a row put it to rest."""
    with _company_lock:
        _company_refusals[profile] = _company_refusals.get(profile, 0) + 1 if refused else 0
        if _company_refusals[profile] >= 2:
            _company_refusals[profile] = 0
            _company_resting[profile] = time.time() + config.ONE_SIX_EIGHT_EIGHT_COMPANY_PROFILE_REST_S


def _company_retrying(fn):
    """fn() up to config.ONE_SIX_EIGHT_EIGHT_COMPANY_TRIES times, a short
    pause between two tries: each one takes a new exit and the next profile
    by itself, so there is nothing to wait for. The last two tries leave
    from the fallback pool."""
    tries = config.ONE_SIX_EIGHT_EIGHT_COMPANY_TRIES
    last = None
    try:
        for attempt in range(1, tries + 1):
            _local.last_try = tries > 2 and attempt > tries - 2
            try:
                return fn()
            except OneSixEightEightUpstreamError as e:
                last = e
                if attempt < tries:
                    time.sleep(config.ONE_SIX_EIGHT_EIGHT_COMPANY_PAUSE_S)
        raise last
    finally:
        _local.last_try = _local.on_fallback = False


def fetch_company_search(query, page, filters=None):
    """One page of the supplier search list (20 rows; the site serves a
    signed-out visitor pages 1 to 3) -> the service's own answer ({data:
    {data: {companyWithOfferLists, totalCount, pageCount}}}). Sent without
    any cookie, each try on a new exit with the next browser profile. The
    refusal ({"rgv587_flag": "sm"}) is OneSixEightEightBlocked."""
    label = f"supplier search {query!r} page {page}"
    extra = "".join(f"&{key}={quote(str(value), safe='')}" for key, value in (filters or {}).items() if value is not None)

    tried = []

    def once():
        profile = _company_profile(tried)
        tried.append(profile)
        # the page's own query, in its order; its `requestId` is 32 letters and digits and the time
        link = (f"{COMPANY_SEARCH_SITE}/service/companySearchBusinessService?keywords={gbk_quoted(query)}&async=true"
                f"&asyncCount={SUPPLIERS_PAGE_SIZE}&beginPage={page}&pageSize={SUPPLIERS_PAGE_SIZE}"
                f"&requestId={_random_text(32)}{int(time.time() * 1000)}&startIndex=0&pageName=supplier{extra}")
        sess = None
        try:
            sess = egress.exit_session(_exit(), impersonate=profile)        # its own: no cookie, another profile
            resp = sess.get(link, headers=_COMPANY_LIST_HEADERS, timeout=COMPANY_TIMEOUT)
            text, status = resp.text or "", resp.status_code
        except Exception as e:
            raise OneSixEightEightUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")
        finally:
            sessions.close_quietly(sess)
        refused = status in (403, 429) or is_check_page(text)
        _company_answered(profile, refused)
        if refused:
            raise OneSixEightEightBlocked(f"the supplier search turned this visitor away ({profile}) for {label}")
        if status != 200:
            raise OneSixEightEightUpstreamError(f"HTTP {status} for {label}")
        try:
            payload = json.loads(text)
        except ValueError:
            raise OneSixEightEightUpstreamError(f"non-JSON answer for {label}: {text[:120]!r}")
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            raise OneSixEightEightUpstreamError(f"unexpected answer for {label}: {text[:160]!r}")
        return payload
    return _company_retrying(once)


# ---- the site's own translation ------------------------------------------------------

def fetch_translations(texts, language):
    """{text: its translation} for up to 300 texts in one call (the site's
    own translation of its pages; 300 texts took 7 s on 2026-12-10)."""
    label = f"translation of {len(texts)} texts to {language}"
    cookies = dict(OVERSEAS_COOKIES, oversealanguage=language)
    body = _compact({"textList": list(texts), "url": "https://pages-fast.1688.com/wow/cbu/srch_rec/image_search/youyuan/index.html"})

    def once():
        ret, data = _signed(TRANSLATE_CALL, body, label, cookies=cookies, timeout=UPLOAD_TIMEOUT)
        _succeeded(ret, label)
        found = (data.get("data") or {}).get("transMap") if isinstance(data.get("data"), dict) else None
        if not isinstance(found, dict):
            raise OneSixEightEightUpstreamError(f"{label} answered no translations")
        return found
    return _retrying(once)


# ---- pages ---------------------------------------------------------------------------

def _page_session():
    """The thread's session for a product page: one address is served two
    product pages and then the check page, so the session is replaced by a
    new exit after config.ONE_SIX_EIGHT_EIGHT_PAGES_PER_EXIT pages."""
    if getattr(_local, "pages", 0) >= config.ONE_SIX_EIGHT_EIGHT_PAGES_PER_EXIT:
        _drop_session()
    _local.pages = getattr(_local, "pages", 0) + 1


def _get_page(url, label, counted=False):
    """GET one page -> (html, the address it ended on, HTTP status)."""
    if counted:
        _page_session()
    resp = _send("GET", url, label, PAGE_TIMEOUT, headers=PAGE_HEADERS, cookies={}, allow_redirects=True)
    final = str(resp.url or url)
    if resp.status_code in (403, 429):
        raise OneSixEightEightBlocked(f"HTTP {resp.status_code} for {label}")
    if resp.status_code >= 500:
        raise OneSixEightEightUpstreamError(f"HTTP {resp.status_code} for {label}")
    return resp.text or "", final, resp.status_code


def fetch_product_page(product_id):
    """A product's page (its data is `window.context`). An id the site does
    not know -> OneSixEightEightNotFound; the check page or the sign-in
    page -> OneSixEightEightBlocked."""
    label = f"product {product_id}"

    def once():
        text, final, status = _get_page(f"{DETAIL_SITE}/offer/{product_id}.html", label, counted=True)
        if status == 404 or NOT_FOUND_PATH in final or _page_title(text) == NOT_FOUND_TITLE:
            raise OneSixEightEightNotFound(f"{label} not found")
        if "window.context=" in text:
            return text
        if is_check_page(text) or any(host in final for host in SIGN_IN_HOSTS):
            dump_debug("check_page", text)
            raise OneSixEightEightBlocked(f"the check page for {label}")
        if re.search(r'<meta charset="gbk"', text[:600], re.I):
            # a product from before the site's current pages: an old page without data
            raise OneSixEightEightNotFound(f"{label} is no longer sold: the site keeps no data for it")
        dump_debug("page_without_data", text)
        raise OneSixEightEightUpstreamError(f"{label} came without its data ({len(text)} characters, HTTP {status})")
    return _retrying(once)


def fetch_description(link):
    """A product's description: the script file its page loads from the
    site's CDN -> the file's text (`var offer_details={"content": …}`)."""
    def once():
        resp = _send("GET", link, "product description", PAGE_TIMEOUT, headers=DESCRIPTION_HEADERS, cookies={})
        if resp.status_code == 404:
            return ""
        if resp.status_code in (403, 429):
            raise OneSixEightEightBlocked(f"HTTP {resp.status_code} for the product description")
        if resp.status_code != 200:
            raise OneSixEightEightUpstreamError(f"HTTP {resp.status_code} for the product description")
        return resp.text or ""
    return _retrying(once)


def supplier_card_link(member_id):
    return f"{CARD_SITE}/factory/card.html?__existtitle__=1&__removesafearea__=1&memberId={quote(member_id, safe='')}"


def fetch_supplier_page(member_id):
    """A supplier's factory card page (its data is `window.$$pageData`)."""
    label = f"supplier {member_id}"

    def once():
        text, final, status = _get_page(supplier_card_link(member_id), label)
        if "window.$$pageData" in text:
            return text
        if status == 404:
            raise OneSixEightEightNotFound(f"{label} not found")
        if is_check_page(text) or any(host in final for host in SIGN_IN_HOSTS):
            dump_debug("check_page", text)
            raise OneSixEightEightBlocked(f"the check page for {label}")
        raise OneSixEightEightUpstreamError(f"{label} came without its data ({len(text)} characters, HTTP {status})")
    return _retrying(once)
