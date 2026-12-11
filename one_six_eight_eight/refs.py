"""Reference resolvers, links and the option tables for /1688/*.

ONE param per input: `product` accepts a bare product id OR any 1688
product link; `supplier` a member id OR a link that carries it; `category`
a category id OR a link that carries it. Resolvers raise ValueError with a
user-facing message (RefField turns it into a 400).

Identifier shapes:
  * product   the offer id: 9 to 15 digits (787646790056). Links:
              detail.1688.com/offer/<id>.html, m.1688.com/offer/<id>.html,
              or any 1688 link with `offerId=<id>` / `offerIds=<id>`.
  * supplier  the member id: `b2b-` + digits and hex (b2b-221777946497387d9e),
              or for an old account its login name in ASCII (shengdecn).
              Links: sale.1688.com/factory/card.html?memberId=<id>,
              m.1688.com/winport/<id>.html, www.1688.com/factory/<id>.html,
              winport.m.1688.com/page/index.html?memberId=<id>.
              A shop address (<name>.1688.com) is NOT a member id: the name
              is the shop's, and the site has no open call that turns it
              into the member id (measured 2026-12-02).
  * category  the category id: digits (1044714), any of the three levels
              of /1688/categories/list.

The option tables hold the exact tokens the site's own filter bar sends
(read from the search page's batchGetNavigationAndConfigData answer and,
for the supplier search, from the factory search page's getSmartNavigation
answer, 2026-12-10).
"""
import re
from urllib.parse import parse_qs, quote, urlparse

SITE = "https://www.1688.com"
SEARCH_SITE = "https://s.1688.com"
DETAIL_SITE = "https://detail.1688.com"
CARD_SITE = "https://sale.1688.com"
SHOP_SITE = "https://winport.m.1688.com"
COMPANY_SEARCH_SITE = "https://search.1688.com"
IMAGE_SITE = "https://cbu01.alicdn.com"

PRODUCT_ID_RE = re.compile(r"^[0-9]{9,15}$")
MEMBER_ID_RE = re.compile(r"^(?:b2b-[0-9a-z]{6,40}|[A-Za-z][A-Za-z0-9_]{1,39})$")
CATEGORY_ID_RE = re.compile(r"^[0-9]{1,12}$")

_OFFER_PATH_RE = re.compile(r"/offer/([0-9]{9,15})\.html")
_WINPORT_PATH_RE = re.compile(r"/winport/([A-Za-z0-9_\-]{2,44})\.html")
_FACTORY_PATH_RE = re.compile(r"/factory/(b2b-[0-9a-z]{6,40}|[A-Za-z][A-Za-z0-9_]{1,39})\.html")

# Hosts of the site that are not a shop's own address.
_SITE_HOSTS = {"www", "s", "detail", "m", "sale", "winport", "air", "global", "search", "page", "show", "h5api",
               "offer", "trade", "work", "login", "r", "factory", "pages-fast", "dj", "cart", "order"}

# sort -> (sortType, descendOrder) of the list call. `relevance` sends neither.
SORTS = {
    "relevance": (None, None),
    "sales": ("va_sales360", True),
    "price_asc": ("price", False),
    "price_desc": ("price", True),
}
# The sorts the image lists were measured with (2026-12-02): the sort token alone.
IMAGE_SORTS = {
    "relevance": None,
    "sales": "va_sales360",
    "price_asc": "price",
}
# merchant_type -> filtMemberTags
MERCHANT_TYPES = {
    "super_factory": "3938689",
    "source_flagship": "5343297",
    "power_merchant": "5179713,5125953",
}
# business_type -> bizType
BUSINESS_TYPES = {
    "manufacturer": "1",
    "wholesaler": "2",
}
DROPSHIPPING_TAGS = "1988226,98306,235906"      # filtOfferTags of the "一件代发" filter
SHIPS_IN_48H_TAG = "21186"                      # filtOfferTags of the "48H发货" filter
NEW_ARRIVALS_TAG = "289794"                     # tags of the "新品" filter
ONE_PER_SUPPLIER = "userid"                     # uniqfield of the "合并供应商" switch

# Supplier search. type -> which of the site's two supplier lists answers:
# `all` is the supplier search page's list (factories and traders, 3 pages),
# `factories` the factory search page's (factories only, every page).
SUPPLIER_TYPES = ("all", "factories")
# sort -> sortType of the supplier search page's list: its four sort buttons.
# `relevance` sends none. The factory list has relevance only: its own
# "回头率" button changes the rows without putting them in that order
# (measured 2026-12-10, with and without descendOrder).
SUPPLIER_SORTS = {
    "relevance": None,
    "repeat_rate": "lookback",
    "response_rate": "wwResponseRate",
    "orders": "bookedCount",
}
SUPER_FACTORY_TAG = "超级工厂"                    # factoryTag of the "超级工厂" switch
# min_factory_area (m²) -> factorySize: the six steps of the "工厂面积" filter
FACTORY_AREAS = {"1000": "GE:1000", "5000": "GE:5000", "10000": "GE:10000", "30000": "GE:30000", "50000": "GE:50000",
                 "100000": "GE:100000"}
# certificate -> featurePair: the "工厂资质" and "质量认证" filters
CERTIFICATES = {
    "ccc": "98021:7743", "ce": "98021:7777", "rohs": "98021:14404", "cqc": "98021:8013", "cb": "98021:7738",
    "pse": "98021:13681", "e_mark": "98021:8723", "jet": "98021:10721",
    "iso9000": "118762:1189727", "iso9001": "118762:1189728", "iso9003": "118762:10558", "iso13485": "118762:10551",
    "iso14000": "118762:10552", "iso14001": "118762:10553", "iso20000": "118762:10554", "iso22000": "118762:10555",
    "qc080000": "118762:14017", "sa8000": "118762:14452", "haccp": "118762:1340583",
}
# A shop's product list. sort -> sortType of the mobile shop's list call.
SHOP_PRODUCT_SORTS = {
    "default": "wangpu_score",
    "newest": "timedown",
    "sales": "tradenumdown",
    "price_asc": "priceup",
    "price_desc": "pricedown",
}

# Review sorts -> orderFieldForMtop; filters -> the name of the site's own tab.
REVIEW_SORTS = {"recommended": 2, "newest": 1}
REVIEW_FILTERS = {
    "all": "全部",
    "with_photos": "有图",
    "positive": "好评",
    "neutral": "中评",
    "negative": "差评",
}

# language -> the value of the site's own language cookie. `zh` is the
# site's own text and costs no translation call. The 13 others each came
# back translated on 2026-12-10.
LANGUAGES = ("zh", "en", "es", "ru", "ja", "ko", "pt", "vi", "th", "tr", "fr", "de", "ar", "id")
DEFAULT_LANGUAGE = "zh"


def _link_parts(value):
    """(host, path, query dict) of a pasted link, or None when the value is not a link."""
    if not re.match(r"^(https?:)?//", value) and not re.match(r"^[A-Za-z0-9.\-]+\.1688\.com(/|$|\?)", value):
        return None
    url = value if re.match(r"^https?://", value) else ("https:" + value if value.startswith("//") else "https://" + value)
    parsed = urlparse(url)
    return (parsed.hostname or "").lower(), parsed.path or "", parse_qs(parsed.query)


def _is_1688(host):
    return host == "1688.com" or host.endswith(".1688.com")


def resolve_product(value):
    """A bare product id or a 1688 product link -> the id (text of digits)."""
    value = (value or "").strip()
    if PRODUCT_ID_RE.match(value):
        return value
    parts = _link_parts(value)
    if parts:
        host, path, query = parts
        if not _is_1688(host):
            raise ValueError("Must be a 1688.com link.")
        match = _OFFER_PATH_RE.search(path)
        if match:
            return match.group(1)
        for key in ("offerId", "offerIds", "offer_id", "itemId"):
            found = (query.get(key) or [""])[0].split(",")[0].strip()
            if PRODUCT_ID_RE.match(found):
                return found
        raise ValueError("Must be a 1688 product link (https://detail.1688.com/offer/<id>.html).")
    raise ValueError("Must be a product id (787646790056) or a 1688 product link "
                     "(https://detail.1688.com/offer/787646790056.html).")


def resolve_supplier(value):
    """A member id or a link that carries it -> the member id."""
    value = (value or "").strip()
    if MEMBER_ID_RE.match(value):
        return value
    parts = _link_parts(value)
    if parts:
        host, path, query = parts
        if not _is_1688(host):
            raise ValueError("Must be a 1688.com link.")
        found = (query.get("memberId") or query.get("factoryMemberId") or [""])[0].strip()
        if MEMBER_ID_RE.match(found):
            return found
        match = _WINPORT_PATH_RE.search(path) or _FACTORY_PATH_RE.search(path)
        if match and MEMBER_ID_RE.match(match.group(1)):
            return match.group(1)
        label = host[:-len(".1688.com")] if host.endswith(".1688.com") else ""
        if label and label not in _SITE_HOSTS:
            raise ValueError("A shop address (<name>.1688.com) does not carry the supplier's member id. Pass the member id "
                             "(`supplier.member_id` of a search row or of /1688/products/details), or a link with memberId=.")
        raise ValueError("Must be a 1688 link that carries the member id "
                         "(https://sale.1688.com/factory/card.html?memberId=<id>).")
    raise ValueError("Must be a supplier's member id (b2b-221777946497387d9e) or a 1688 link that carries it "
                     "(https://sale.1688.com/factory/card.html?memberId=b2b-221777946497387d9e).")


def resolve_category(value):
    """A category id or a 1688 link that carries it -> the id (text of digits)."""
    value = (value or "").strip()
    if CATEGORY_ID_RE.match(value):
        return value
    parts = _link_parts(value)
    if parts:
        host, _path, query = parts
        if not _is_1688(host):
            raise ValueError("Must be a 1688.com link.")
        for key in ("postCategoryId", "categoryId", "cateId"):
            found = (query.get(key) or [""])[0].strip()
            if CATEGORY_ID_RE.match(found):
                return found
        raise ValueError("Must be a 1688 link that carries the category id (…?postCategoryId=<id>).")
    raise ValueError("Must be a category id (1044714): see /1688/categories/list.")


ATTRIBUTE_PAIR_RE = re.compile(r"^[0-9]{1,12}:[0-9]{1,12}$")
MAX_ATTRIBUTES = 10


def resolve_attributes(value):
    """`attributes`: the tokens of /1688/products/filters, comma separated
    ("10027621:109098,10027633:11175202") -> the site's own featurePair
    text: the tokens joined with a semicolon, as the site's filter bar
    writes several picked values (its p_index.js)."""
    tokens = []
    for token in re.split(r"[,;]", value or ""):
        token = token.strip()
        if not token:
            continue
        if not ATTRIBUTE_PAIR_RE.match(token):
            raise ValueError(f"'{token}' is not an attribute token. Take the tokens from /1688/products/filters "
                             "(10027621:109098).")
        if token not in tokens:
            tokens.append(token)
    if not tokens:
        raise ValueError("Must be one or more attribute tokens from /1688/products/filters (10027621:109098).")
    if len(tokens) > MAX_ATTRIBUTES:
        raise ValueError(f"At most {MAX_ATTRIBUTES} attribute tokens.")
    return ";".join(tokens)


# The provinces of the site's own area filter (2026-12-10), each under the
# name a caller may also write it by. The list call takes the Chinese name.
PROVINCES = {
    "beijing": "北京", "shanghai": "上海", "tianjin": "天津", "chongqing": "重庆", "guangdong": "广东",
    "zhejiang": "浙江", "jiangsu": "江苏", "shandong": "山东", "hebei": "河北", "henan": "河南", "fujian": "福建",
    "liaoning": "辽宁", "anhui": "安徽", "guangxi": "广西", "shanxi": "山西", "hainan": "海南",
    "inner mongolia": "内蒙古", "jilin": "吉林", "heilongjiang": "黑龙江", "hubei": "湖北", "hunan": "湖南",
    "jiangxi": "江西", "ningxia": "宁夏", "xinjiang": "新疆", "qinghai": "青海", "shaanxi": "陕西", "gansu": "甘肃",
    "sichuan": "四川", "yunnan": "云南", "guizhou": "贵州", "tibet": "西藏", "hong kong": "香港", "macau": "澳门",
    "taiwan": "台湾", "overseas": "海外",
}
_PROVINCE_NAMES = set(PROVINCES.values())
MAX_PROVINCES = 8
_CHINESE_RE = re.compile(r"[\u4e00-\u9fff]")


def resolve_provinces(value):
    """`province`: one or more provinces, comma separated, each in Chinese
    (广东) or by its English name (guangdong) -> the list call's own text
    ("广东,浙江")."""
    names = []
    for part in re.split(r"[,，;]", value or ""):
        part = part.strip()
        if not part:
            continue
        name = part if part in _PROVINCE_NAMES else PROVINCES.get(re.sub(r"[\s_\-]+", " ", part).lower())
        if not name:
            raise ValueError(f"'{part}' is not a province of the site's area filter. Use a Chinese name (广东) or one of: "
                             + ", ".join(PROVINCES) + ".")
        if name not in names:
            names.append(name)
    if not names:
        raise ValueError("Must be a province (广东, or guangdong).")
    if len(names) > MAX_PROVINCES:
        raise ValueError(f"At most {MAX_PROVINCES} provinces.")
    return ",".join(names)


def resolve_city(value):
    """`city`: a city's Chinese name, as the site's area filter writes it
    (广州, 义乌市). The list call matches the name as text, so a name in
    another script matches nothing: it is refused here."""
    value = (value or "").strip()
    if not _CHINESE_RE.search(value) or len(value) > 30:
        raise ValueError("Must be a city's Chinese name (广州, 深圳, 义乌市): /1688/products/filters lists the cities of "
                         "each province.")
    return value


def resolve_supplier_query(value):
    """`query` of the supplier search: the two supplier lists read their
    keyword as GBK text, so Chinese and Latin text pass and a text GBK
    cannot write (Korean, Arabic, Thai) is refused here."""
    value = " ".join((value or "").split())
    if not value:
        raise ValueError("Missing data for required field.")
    if len(value) > 100:
        raise ValueError("Must be at most 100 characters.")
    try:
        value.encode("gbk")
    except UnicodeEncodeError:
        raise ValueError("The supplier search reads Chinese or Latin text (手机壳, phone case).")
    return value


def gbk_quoted(text):
    """A keyword as the supplier lists take it: percent-encoded GBK ('手机壳' -> '%CA%D6%BB%FA%BF%C7')."""
    return quote(text.encode("gbk", "replace"))


def product_link(product_id):
    return f"{DETAIL_SITE}/offer/{product_id}.html" if product_id else None


def supplier_link(member_id):
    return f"{CARD_SITE}/factory/card.html?memberId={quote(str(member_id), safe='')}" if member_id else None


def shop_link(member_id):
    """A supplier's shop by its member id: the mobile shop site takes the id, every shop has one."""
    return f"{SHOP_SITE}/page/index.html?memberId={quote(str(member_id), safe='')}" if member_id else None
