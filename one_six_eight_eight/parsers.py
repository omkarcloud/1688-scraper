"""Raw 1688 answers -> clean dicts for every /1688/* endpoint. Pure functions, no I/O.

Fixtures (one_six_eight_eight/fixtures/, captured 2026-12-10 through the
package's own fetch.py; a signed call's fixture is the answer's `data`):

  search_page2.json.gz            page 2 of a keyword search: 60 rows, sponsored and not
  search_price_asc.json.gz        a search in English, cheapest first, from CNY 10
  search_no_match.json.gz         a nonsense word: the "no matches" cell, then recommendations
  search_past_end.json            page 35: no rows
  search_sign_in.json             code 5503: this visitor is sent to the sign-in page
  search_bad_keyword.json         code 5401: a keyword the list service cannot read
  filters.json                    the filter bar of a keyword search
  category_products.json.gz       page 1 of a category
  category_unknown.json           a category the site does not know (also: a page past its end)
  suggestions.json                the search box's suggestions
  categories.json.gz              the category tree
  product_787646790056.html.gz    a product priced per variant (84 variants)
  product_724823650158.html.gz    a product priced by quantity, one variant, with a video
  product_not_found.html          an id the site does not know
  product_old.html                a product from before the site's current pages (no data)
  description_787646790056.js     a product's description file
  rating_summary.json             the review summary of a product
  rating_summary_unknown.json     the same for a product the site does not know
  reviews_page1.json              10 reviews
  reviews_with_photos.json        10 reviews with pictures
  reviews_last_page.json          the last page (8 reviews)
  image_search_page1.json.gz      page 1 of the products that match an uploaded picture
  image_search_past_end.json      page 13 of the same: no rows
  image_search_bad_id.json        code 4: an image id the site no longer keeps
  similar_page1.json.gz           products that look like a product's main picture
  supplier_card.html.gz           a factory's card page
  supplier_card_trader.html.gz    a supplier that is not a factory: registration and reviews only
  supplier_card_unknown.html.gz   a member id the site does not know
  supplier_core.json              the same factory through the card's own service
  supplier_registration.json      its registration through the card's own service
  translations_en.json            three texts translated to English
  company_search_page1.json.gz    the supplier search list, page 1: 20 rows, 3 of them sponsored
  company_search_page2.json.gz    page 2 of the same: traders, no sponsored row
  company_search_no_match.json    the same list for a nonsense word: counts of 0 and no list
  company_search_refused.json     the list's refusal ({"rgv587_flag": "sm"})
  factory_search_page1.json.gz    the factory search list, page 1: 20 factories and the sponsored rows
  factory_search_no_match.json    the same for a nonsense word: no rows
  shop_products_page1.html.gz     page 1 of a shop's whole product list (the rows as HTML: the list call's `content`)
  shop_products_last_page.html.gz the last page of a shop's list
  shop_products_past_end.html     a page past the end: no rows
  shop_products_unknown.html      the list's answer for a member the site does not know
  shop_header.json                a factory's shop header
  shop_header_trader.json         a trader's shop header (no factory facts)
  shop_header_unknown.json        the header of a member the site does not know
  shop_categories.json            a shop's own categories, two levels
  shop_categories_unknown.json    the same for a member the site does not know
  shop_contact.json               a shop's contact card: person, job title, phone, mobile
  shop_contact_no_person.json     a contact card without a person's name
  shop_contact_unknown.json       the card of a member the site does not know: empty

Forms the site uses: prices are CNY as text ("1.98"); a title carries
`<font color=red>` around the matched words; a variant's name writes ">"
as `&gt;`; `window.context` is a JavaScript literal whose maps of variant
ids have bare numeric keys; a review's variant text writes ";" as `#3B`,
":" as `#3A` and "|" as `#7C`; times are China time.
"""
import html as html_lib
import json
import re

from one_six_eight_eight import refs
from scraper_utils.dates import epoch_utc as _epoch_utc, wall_clock_utc as _wall_clock_utc
from scraper_utils.pages import assigned_json as _assigned_json
from scraper_utils.text import clean as _clean, html_to_text as _html_to_text, plain as _plain, text_list as _text_list
from scraper_utils.values import as_dict as _as_dict, as_list as _as_list, first_float as _first_float, g as _g
from scraper_utils.values import number as _number, to_int as _to_int

CURRENCY = "CNY"
SITE_ZONE = "Asia/Shanghai"
IMAGE_HOST = "https://cbu01.alicdn.com"

LIST_PAGE_SIZE = 60
MAX_LIST_PAGE = 34            # the last page the list service serves
MAX_LIST_TOTAL = 2000         # and the total it publishes at most
MAX_IMAGE_PAGE = 12           # the last page of an image list (698 matches of one picture)
REVIEWS_PAGE_SIZE = 10
SUPPLIERS_PAGE_SIZE = 20             # both supplier lists
MAX_COMPANY_PAGE = 3                 # the last page of the supplier search list a signed-out visitor is served
SHOP_PAGE_SIZE = 100                 # a shop's whole product list
NO_MATCH_CELL = "pc_less_search"     # the list's "no matches, recommended for you" cell


# ---- small readers ---------------------------------------------------------------------

def _text(value):
    """Plain text of a value the site may write with tags or entities; None for empty."""
    if value is None or isinstance(value, (dict, list, bool)):
        return None
    return _plain(str(value))


def _bool(value):
    """True / False for a real bool and for the site's "Y" / "N" and "true" / "false"; else None."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low in ("y", "true", "1"):
            return True
        if low in ("n", "false", "0"):
            return False
    return None


def _percent(value):
    """'58%' / '40.82%' / 69 -> the number; None for anything without one."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    return _number(_first_float(value))


def _link(value):
    """A link with its scheme: '//img.alicdn.com/x.jpg' and 'http://…' -> https."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if value.startswith("//"):
        return "https:" + value
    if value.startswith("http://"):
        return "https://" + value[len("http://"):]
    return value


def _image(value):
    """A picture link: a path of the site's image host ('img/ibank/x.jpg', '/img/ibank/x.jpg') gets the host."""
    if not isinstance(value, str) or not value.strip():
        return None
    value = value.strip()
    if value.startswith(("http://", "https://", "//")):
        return _link(value)
    return IMAGE_HOST + "/" + value.lstrip("/")


def _bare_link(value):
    """A link without its query string (the site appends tracking to shop links)."""
    link = _link(value)
    return link.split("?", 1)[0] if link else None


def _site_time(value):
    """A time of the site -> UTC, ISO: '2026-10-11 12:43:14' (China time) or epoch milliseconds."""
    if isinstance(value, bool) or value in (None, ""):
        return None
    if isinstance(value, (int, float)):
        return _epoch_utc(value / 1000)
    return _wall_clock_utc(str(value), SITE_ZONE)


_CN_DATE_RE = re.compile(r"^\s*(\d{4})年(\d{1,2})月(\d{1,2})日")
_DOT_MONTH_RE = re.compile(r"^\s*(\d{4})[.\-/](\d{1,2})\s*$")


def _site_date(value):
    """'2025年12月18日' -> '2025-12-18'; '2025.12' -> '2025-12'; anything else -> None ('长期' is no date)."""
    if not isinstance(value, str):
        return None
    match = _CN_DATE_RE.match(value)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}-{int(match.group(3)):02d}"
    match = _DOT_MONTH_RE.match(value)
    if match:
        return f"{match.group(1)}-{int(match.group(2)):02d}"
    return None


def _split(value, pattern=r"[;；,，\s]+"):
    """A text the site writes as a list ('清加工 包工包料', 'iPhone保护套;手机保护套') -> its parts."""
    if not isinstance(value, str):
        return []
    return _text_list(re.split(pattern, value))


def _pagination(page, per_page, total, last_page=None):
    total_pages = -(-total // per_page) if total else 0
    if last_page is not None:
        total_pages = min(total_pages, last_page)
    return {"page": page, "items_per_page": per_page, "total_pages": total_pages, "total_count": total}


# ---- product rows of the list service --------------------------------------------------

_QUANTITY_RE = re.compile(r"^\s*(?:(?P<low>\d+)\s*[~\-－]\s*(?P<high>\d+)|[≥>]=?\s*(?P<from>\d+)|(?P<one>\d+))\s*(?P<unit>\D*)$")


def _row_price_tiers(value):
    tiers = []
    for tier in _as_list(value):
        if not isinstance(tier, dict):
            continue
        match = _QUANTITY_RE.match(str(tier.get("quantity") or ""))
        low = high = unit = None
        if match:
            low = _to_int(match.group("low") or match.group("from") or match.group("one"))
            high = _to_int(match.group("high")) if match.group("high") else (low if match.group("one") else None)
            unit = _clean(match.group("unit"))
        tiers.append({"min_quantity": low, "max_quantity": high, "unit": unit, "price": _number(tier.get("value"))})
    return tiers


def _tag_texts(*lists, keep=None):
    """The texts of the site's tag lists, in order, repeats dropped. `keep`
    picks the tags by their kind (the site's `matKey`)."""
    found = []
    for values in lists:
        for item in _as_list(values):
            if isinstance(item, dict):
                if keep is not None and not keep(str(item.get("matKey") or "")):
                    continue
                text = _text(item.get("text"))
            else:
                text = _text(item)
            if text and text not in found:
                found.append(text)
    return found


def _is_promotion(kind):
    return kind.startswith("promotion")


def _is_attribute(kind):
    return kind == "cpv"


def _is_highlight(kind):
    return not _is_promotion(kind) and not _is_attribute(kind)


def _is_rate(kind):
    return kind == "return_rate"        # "回头率58%": the row's repeat_buyer_rate


def _is_not_rate(kind):
    return not _is_rate(kind)


def parse_list_row(data):
    """One product cell of the list service (search, category, image lists) -> a row."""
    product_id = str(data.get("offerId")) if data.get("offerId") else None
    shop, addition = _as_dict(data.get("shop")), _as_dict(data.get("shopAddition"))
    service = _as_dict(addition.get("tradeService"))
    member_id = _clean(data.get("memberId"))
    after = [_as_dict(data.get("afterPrice"))] + [line for line in _as_list(data.get("afterPriceList")) if isinstance(line, dict)]
    sold_text = next((_text(line.get("text")) for line in after
                      if line.get("matKey") != "quantity_begin" and _text(line.get("text"))), None)
    min_order = next((_to_int(_first_float(line.get("text"))) for line in after
                      if line.get("matKey") == "quantity_begin" and line.get("text")), None)
    tiers = _row_price_tiers(addition.get("quantityPrices"))
    is_ad = bool(data.get("isP4P") or data.get("isAd") or data.get("fmAd") or data.get("type") in ("p4p", "fm"))
    guides = (_g(data, "list", "guide", default=None), _g(data, "grid", "guide", default=None))
    return {
        "id": product_id,
        "title": _text(data.get("title")),
        "link": refs.product_link(product_id),
        "image": _link(data.get("offerPicUrl") or data.get("odPicUrl") or _g(data, "list", "cover", "pic", default=None)),
        "price": _number(_g(data, "priceInfo", "price", default=None)),
        "currency": CURRENCY,
        "price_tiers": tiers,
        "min_order_quantity": min_order if min_order is not None else (tiers[0]["min_quantity"] if tiers else None),
        "sold_text": sold_text,       # "已售100+件" (sold here), "全网2500+件" (sold on every site of the group)
        "sold_count": _to_int(data.get("saleQuantity")),
        "orders_count": _to_int(data.get("bookedCount")),
        "repurchase_rate": _percent(data.get("offerRepurchaseRate")),
        "is_ad": is_ad,
        "promotions": _tag_texts(guides[0], guides[1], keep=_is_promotion) +
        [text for text in _tag_texts(_g(data, "offerTags", "promotionTags", default=None))
         if text not in _tag_texts(guides[0], guides[1], keep=_is_promotion)],
        "highlights": _tag_texts(guides[0], guides[1], keep=_is_highlight),
        "attributes": _tag_texts(guides[0], guides[1], keep=_is_attribute),
        "tags": _tag_texts(_tag_texts(data.get("tags"), keep=_is_not_rate),
                           _g(data, "offerTags", "serviceTags", default=None), data.get("offerMiddle"),
                           data.get("marketTags")),
        "supplier": {
            "member_id": member_id,
            "login_id": _clean(data.get("loginId")),
            "name": _text(shop.get("text")),
            "link": refs.supplier_link(member_id),
            "shop_link": _bare_link(addition.get("shopLinkUrl")),
            "business_type": _clean(data.get("bizType")),
            "years_on_site": _to_int(shop.get("tpYear") if shop.get("tpYear") is not None else service.get("shopYear")),
            "repeat_buyer_rate": _percent(_g(data, "turnHead", "percent", default=None)) if data.get("turnHead")
            else _percent(next(iter(_tag_texts(data.get("tags"), keep=_is_rate)), None)),      # an image row writes it as a tag
            "response_rate_30d": _percent(service.get("shopResponseRate30d")),
            "pickup_in_48h_rate_30d": _percent(service.get("shop48hGotRate30d")),
            "is_super_factory": bool(data.get("superFactory")),
            "is_power_merchant": bool(data.get("isPower")),
            "is_factory_inspected": bool(data.get("factoryInspection")),
            "is_business_inspected": bool(data.get("businessInspection")),
            "scores": {
                "overall": _number(service.get("compositeNewScore")),
                "goods": _number(service.get("goodsScore")),
                "logistics": _number(service.get("logisticsScore")),
                "consultation": _number(service.get("consultationScore")),
                "disputes": _number(service.get("disputeScore")),
                "returns": _number(service.get("returnScore")),
            },
        },
        "location": {"province": _clean(data.get("province")), "city": _clean(data.get("city"))},
    }


def _offer(answer):
    """The list block of a list-service answer, or None when the answer carries none."""
    offer = _g(answer, "data", "OFFER", default=None)
    return offer if isinstance(offer, dict) else None


def parse_list(answer, page, stop_at_no_match=True, last_page=MAX_LIST_PAGE):
    """A list-service answer -> {results, pagination, has_matches}, or None
    when it carries no list at all (a category the site does not know).

    Sponsored rows are kept and flagged (`is_ad`). In a keyword search the
    rows after the "no matches" cell are the site's recommendations, not
    results: they are left out (stop_at_no_match). A category's list opens
    with that cell and its rows follow it, so there it is skipped."""
    offer = _offer(answer)
    if offer is None:
        return None
    rows, no_match = [], False
    for cell in _as_list(offer.get("items")):
        data = cell.get("data") if isinstance(cell, dict) else None
        if isinstance(cell, dict) and cell.get("cellType") == NO_MATCH_CELL:
            no_match = True
            if stop_at_no_match:
                break
            continue
        if isinstance(data, dict) and data.get("offerId"):
            rows.append(parse_list_row(data))
    if no_match and stop_at_no_match:
        # what stood before the cell: sponsored rows that match nothing
        rows = [row for row in rows if not row["is_ad"]]
        total = len(rows)
    else:
        total = _to_int(offer.get("found")) or 0
        if not rows and page == 1:
            total = 0
    return {
        "results": rows,
        "has_matches": not (no_match and stop_at_no_match) and bool(rows or total),
        "pagination": _pagination(page, LIST_PAGE_SIZE, total, last_page),
    }


def answer_code(answer):
    """The list service's own code of an answer (200, 5503, 5401, 4, …), or None."""
    return _to_int(answer.get("code")) if isinstance(answer, dict) else None


def parse_image_list(answer, page):
    """An image-list answer -> {results, pagination, matched_image}. The
    total is what the site says it found for this picture (about 700)."""
    parsed = parse_list(answer, page, stop_at_no_match=False, last_page=MAX_IMAGE_PAGE)
    if parsed is None:
        return None
    offer = _offer(answer)
    parsed["matched_image"] = _link(offer.get("imageAddress"))
    parsed["suggested_keywords"] = [name for name in (
        _clean(tab.get("name")) for tab in _as_list(offer.get("aiTabs"))
        if isinstance(tab, dict) and tab.get("urlKey") == "secondSearchKey") if name]
    return parsed


# ---- the filter bar --------------------------------------------------------------------

# urlKey + value of the site's own switches -> the request param that applies it
_SWITCHES = {
    ("filtMemberTags", refs.MERCHANT_TYPES["super_factory"]): ("merchant_type", "super_factory"),
    ("filtMemberTags", refs.MERCHANT_TYPES["source_flagship"]): ("merchant_type", "source_flagship"),
    ("filtMemberTags", refs.MERCHANT_TYPES["power_merchant"]): ("merchant_type", "power_merchant"),
    ("bizType", refs.BUSINESS_TYPES["manufacturer"]): ("business_type", "manufacturer"),
    ("bizType", refs.BUSINESS_TYPES["wholesaler"]): ("business_type", "wholesaler"),
    ("freeShipping", "1"): ("free_shipping", "true"),
    ("filtOfferTags", refs.DROPSHIPPING_TAGS): ("dropshipping", "true"),
    ("filtOfferTags", refs.SHIPS_IN_48H_TAG): ("ships_in_48h", "true"),
    ("tags", refs.NEW_ARRIVALS_TAG): ("new_arrivals", "true"),
    ("uniqfield", refs.ONE_PER_SUPPLIER): ("one_per_supplier", "true"),
}
_SORT_NAMES = {"normal": ["relevance"], "va_sales360": ["sales"], "price": ["price_asc", "price_desc"]}
_SHARE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")


def _attribute_groups(nodes):
    groups = []
    for node in _as_list(nodes):
        if not isinstance(node, dict):
            continue
        children = [c for c in _as_list(node.get("children")) if isinstance(c, dict)]
        values = [{"name": _text(c.get("label")), "token": _clean(c.get("value"))}
                  for c in children if c.get("urlKey") == "featurePair" and c.get("value")]
        if values:
            groups.append({"name": _text(node.get("label")), "is_multiple": bool(node.get("isMultiple")),
                           "values": values})
        nested = [c for c in children if c.get("children")]
        if nested:
            groups.extend(_attribute_groups(nested))
    return groups


def parse_filters(answer):
    """The filter bar of a keyword search -> what each request param can be
    set to for this keyword: the sorts, the attribute tokens (`attributes`),
    the areas (`province`, `city`), the switches the site offers, the price
    bands its buyers pick and the narrower searches it suggests."""
    bar = _as_dict(_g(answer, "data", "filterData", default=None))
    left = [n for n in _as_list(bar.get("filtbarLeft")) if isinstance(n, dict)]
    sorts, switches, regions, provinces, price_bands = [], [], [], [], []

    def add_switch(node):
        key = (node.get("urlKey"), str(node.get("value")))
        if key in _SWITCHES:
            param, value = _SWITCHES[key]
            switches.append({"name": _text(node.get("label")), "param": param, "value": value})

    for node in left:
        kind = node.get("type")
        if kind == "sort":
            for value in _SORT_NAMES.get(node.get("value"), []):
                if value == "price_desc" and not node.get("supportDesc"):
                    continue
                sorts.append({"name": _text(node.get("label")), "value": value})
        elif kind == "price":
            for band in _as_list(node.get("priceRecommend")):
                if isinstance(band, dict):
                    share = _SHARE_RE.search(str(band.get("label") or ""))
                    price_bands.append({"min_price": _number(band.get("priceStart")),
                                        "max_price": _number(band.get("priceEnd")),
                                        "buyers_share": _number(share.group(1)) if share else None})
        elif kind == "area":
            for child in _as_list(node.get("children")):
                if not isinstance(child, dict) or child.get("urlKey") != "province" or not child.get("value"):
                    continue
                value = str(child["value"])
                if "," in value:
                    regions.append({"name": _text(child.get("label")), "provinces": value.split(",")})
                else:
                    cities = [_clean(c.get("value")) for c in _as_list(child.get("children"))
                              if isinstance(c, dict) and c.get("urlKey") == "city" and c.get("value")]
                    provinces.append({"name": value, "cities": cities})
        elif kind == "config":
            for child in _as_list(node.get("children")):
                if isinstance(child, dict):
                    add_switch(child)
    for node in _as_list(bar.get("filtbarRight")) + _as_list(bar.get("filtbarBottom")):
        if isinstance(node, dict):
            add_switch(node)
    groups = [n for n in _as_list(bar.get("filters")) if isinstance(n, dict)]
    related = [_text(c.get("label")) for n in groups if n.get("type") == "industry_guess_you_like"
               for c in _as_list(n.get("children")) if isinstance(c, dict) and c.get("label")]
    return {
        "sorts": sorts,
        "attributes": _attribute_groups([n for n in groups if n.get("type") == "cpv"]),
        "switches": switches,
        "regions": regions,
        "provinces": provinces,
        "price_bands": price_bands,
        "related_searches": related,
    }


# ---- suggestions and categories --------------------------------------------------------

def parse_suggestions(answer):
    """The search box's suggestions -> the suggested searches, best first."""
    found = []
    for item in _as_list(answer.get("items") if isinstance(answer, dict) else None):
        keyword = _clean(_g(item, "data", "keyword", default=None))
        if keyword and keyword not in found:
            found.append(keyword)
    return found


def parse_categories(data):
    """The category call's answer -> the tree: top categories, each with
    its `children`, each of those with its own (three levels)."""
    def walk(raw, depth_left):
        out = {"id": str(raw.get("cateId")) if raw.get("cateId") else None, "name": _text(raw.get("title"))}
        if depth_left == 3:
            out["icon"] = _link(raw.get("icon"))
        if depth_left > 1:
            out["children"] = [walk(child, depth_left - 1) for child in _as_list(raw.get("children"))
                               if isinstance(child, dict)]
        return out

    tree = _g(data, "data", "treeData", default=None)
    return [walk(raw, 3) for raw in _as_list(tree) if isinstance(raw, dict)]


def count_categories(tree):
    """(top, second, third) level counts of a parsed tree."""
    second = [child for top in tree for child in top.get("children") or []]
    third = [leaf for child in second for leaf in child.get("children") or []]
    return len(tree), len(second), len(third)


def category_ids(tree):
    """Every category id of a parsed tree -> its name."""
    found = {}
    for top in tree:
        found[top["id"]] = top["name"]
        for child in top.get("children") or []:
            found[child["id"]] = child["name"]
            for leaf in child.get("children") or []:
                found[leaf["id"]] = leaf["name"]
    return found


# ---- reviews ---------------------------------------------------------------------------

_FULFILMENT_KEYS = {"商品好评": "positive_rate", "按时发货": "on_time_shipping_rate", "商品退款": "refund_rate"}
_COUNT_KEYS = {"全部": "reviews_count", "有图": "with_photos_count", "好评": "positive_count", "中评": "neutral_count",
               "差评": "negative_count", "有内容": "with_text_count", "最新": "recent_count"}


def _variant_text(value):
    """'颜色#3B透明#3A适用型号#3Biphone12#7C颜色#3B黑色' -> ['颜色: 透明, 适用型号: iphone12', '颜色: 黑色']."""
    if not isinstance(value, str) or not value.strip():
        return []
    out = []
    for item in value.split("#7C"):
        pairs = [pair.replace("#3B", ": ") for pair in item.split("#3A") if pair.strip()]
        text = _clean(", ".join(pairs))
        if text:
            out.append(text)
    return out


def _tags(values):
    return [{"name": _text(t.get("name")), "count": _to_int(t.get("count"))}
            for t in _as_list(values) if isinstance(t, dict) and t.get("name")]


def parse_rating_summary(data):
    """The review summary of a product -> counts per tab, score, rates and
    the tags buyers used; None when the product has no summary (no reviews,
    or a product the site does not know)."""
    model = data.get("model") if isinstance(data, dict) else None
    if not isinstance(model, dict):
        model = data.get("label") if isinstance(data, dict) and isinstance(data.get("label"), dict) else None
    if not isinstance(model, dict):
        return None
    out = {"rating": _number(model.get("goodsGrade")), "positive_rate": _number(model.get("goodRates"))}
    out.update({key: None for key in _COUNT_KEYS.values()})
    for tab in _as_list(model.get("commonTagNodeList")):
        if isinstance(tab, dict):
            key = _COUNT_KEYS.get(str(tab.get("name") or "").split("#")[0])
            if key:
                out[key] = _to_int(tab.get("count"))
    out.update({key: None for key in _FULFILMENT_KEYS.values() if key not in out})
    for row in _as_list(model.get("fulfillmentDataList")):
        if isinstance(row, dict) and row.get("name") in _FULFILMENT_KEYS:
            key = _FULFILMENT_KEYS[row["name"]]
            if key == "positive_rate" and out.get("positive_rate") is not None:
                continue
            out[key] = _percent(row.get("value"))
    out["default_reviews_count"] = _to_int(model.get("systemRemarkCnt"))
    out["tags"] = _tags(model.get("impressionTagNodeList"))
    return out


def summary_tabs(data):
    """{tab or tag name: (its type for the review call, its count)} of a raw review summary."""
    model = _as_dict(data.get("model") if isinstance(data, dict) else None)
    tabs = {}
    for key in ("commonTagNodeList", "impressionTagNodeList"):
        for tab in _as_list(model.get(key)):
            if isinstance(tab, dict) and tab.get("name"):
                name = str(tab["name"]).split("#")[0]
                tabs.setdefault(name, (str(tab.get("type") or "common"), _to_int(tab.get("count")) or 0))
    return tabs


def parse_review(raw, with_products=False):
    """One review. `with_products`: a supplier's review also names the
    products it is about (a product's own review names none)."""
    user = _as_dict(_g(raw, "posterUserInfo", "memberIdentityAttrModel", default=None))
    review = {
        "id": str(raw.get("id")) if raw.get("id") else None,
        "rating": _to_int(raw.get("starLevel")),
        "text": _clean(raw.get("content")),
        "created_at": _site_time(raw.get("gmtCreate")),
        "images": [link for link in (_link(i.get("url")) for i in _as_list(raw.get("images")) if isinstance(i, dict)) if link],
        "variants": _variant_text(raw.get("specInfo")),
        "quantity": _number(raw.get("quantity")),
        "unit": _clean(raw.get("unit")),
        "is_default_review": bool(raw.get("isSystemRemark") or raw.get("systemRemark")),
        "is_anonymous": bool(raw.get("isNym")),
        "is_repeat_buyer": bool(raw.get("regularCustomer")),
        "seller_reply": _clean(raw.get("explanation")),
        "seller_replied_at": _site_time(raw.get("gmtExplanation")),
        "reviewer": {
            "name": _clean(raw.get("raterUserNick")),
            "level": _clean(raw.get("raterLevel") or user.get("buyerLevel")),
            "location": _clean(raw.get("feedBackAddress")),
            "avatar": _image(_g(raw, "posterUserInfo", "portraitUrl", default=None)),
            "reviews_given": _to_int(user.get("rateBuyerNum")),
            "is_plus_member": bool(raw.get("plusUser")),
        },
    }
    if with_products:
        review["products"] = [
            {"id": str(p.get("itemId")) if p.get("itemId") else None, "title": _text(p.get("subject")),
             "link": refs.product_link(p.get("itemId")), "image": _image(p.get("picUrl")),
             "price": _number(p.get("price")), "currency": CURRENCY, "quantity_sold": _to_int(p.get("saleQuantity"))}
            for p in _as_list(raw.get("itemSummary")) if isinstance(p, dict)]
    return review


def parse_reviews(data):
    """One page of the review call -> the reviews."""
    model = data.get("model") if isinstance(data, dict) else None
    return [parse_review(raw) for raw in _as_list(model) if isinstance(raw, dict)]


# ---- the product page ------------------------------------------------------------------

_BARE_KEY_RE = re.compile(r'"(?:\\.|[^"\\])*"|([{,])(\d+):')


def _quote_bare_keys(text):
    """`window.context` is a JavaScript literal: a map keyed by variant id
    writes its keys bare ({6159638056578:1.05}). They are quoted, outside
    string values only."""
    return _BARE_KEY_RE.sub(lambda m: m.group(0) if m.group(1) is None else f'{m.group(1)}"{m.group(2)}":', text)


def page_context(html):
    """The data a product page carries (`window.context=(function…)(window.contextPath, {…})`)
    -> its `result` object; None for a page without it."""
    start = (html or "").find("window.context=")
    if start < 0:
        return None
    start = html.find("(window.contextPath,", start)
    if start < 0:
        return None
    start = html.find("{", start)
    end = html.find("</script>", start)
    if start < 0 or end < 0:
        return None
    try:
        obj, _ = json.JSONDecoder().raw_decode(_quote_bare_keys(html[start:end]))
    except ValueError:
        return None
    result = obj.get("result") if isinstance(obj, dict) else None
    return result if isinstance(result, dict) else None


def _fields(modules, name):
    return _as_dict(_g(modules, name, "fields", default=None))


def _price_tiers(values):
    tiers = []
    for tier in _as_list(values):
        if isinstance(tier, dict) and tier.get("price") not in (None, ""):
            tiers.append({"min_quantity": _to_int(tier.get("beginAmount")), "price": _number(tier.get("price"))})
    return tiers


def _attribute_value(raw):
    values = [_text(v) for v in _as_list(raw.get("values"))]
    values = [v for v in values if v]
    return ", ".join(values) if values else _text(raw.get("value"))


def _sku_options(spec):
    """'梦境紫-线条款&gt;183*80cm*8mm' -> ['梦境紫-线条款', '183*80cm*8mm']."""
    if not isinstance(spec, str):
        return []
    return [part.strip() for part in html_lib.unescape(spec).split(">") if part.strip()]


def _package(row):
    """One row of the page's weight-and-size table -> {weight_g, length_cm, …}; a 0 is 'not given'."""
    def value(key):
        number = _number(row.get(key))
        return number if number else None
    return {"weight_g": value("weight"), "length_cm": value("length"), "width_cm": value("width"),
            "height_cm": value("height"), "volume_cm3": value("volume")}


def parse_product(html, product_id=None):
    """A product page -> the product: prices, variants with their stock,
    attributes, pictures, video, weights, shipping, services, rating and
    supplier. None for a page without `window.context` (the caller decides
    what such a page is)."""
    context = page_context(html)
    if context is None:
        return None
    modules = _as_dict(context.get("data"))
    root = _as_dict(_fields(modules, "Root").get("dataJson"))
    title_block, price_block = _fields(modules, "productTitle"), _fields(modules, "mainPrice")
    gallery, shipping = _fields(modules, "gallery"), _fields(modules, "shippingServices")
    pack = _as_dict(_fields(modules, "productPackInfo").get("pieceWeightScale"))
    base, temp = _as_dict(root.get("offerBaseInfo")), _as_dict(root.get("tempModel"))
    order = _as_dict(_g(root, "orderParamModel", "orderParam", default=None))
    sku_model = _as_dict(root.get("skuModel"))
    shop = _as_dict(title_block.get("shopInfo"))
    freight = _as_dict(shipping.get("freightInfo"))

    offer_id = base.get("offerId") or temp.get("offerId") or gallery.get("offerId") or product_id
    offer_id = str(offer_id) if offer_id else None
    priced_per_sku = _g(order, "skuParam", "skuPriceType", default=None) == "skuPrice"
    current = _price_tiers(_g(price_block, "priceModel", "currentPrices", default=None)) or \
        _price_tiers(_g(order, "skuParam", "skuRangePrices", default=None))
    prices = [tier["price"] for tier in current if tier["price"] is not None]

    weights = _as_dict(freight.get("skuWeight"))
    packs = {}
    for row in _as_list(pack.get("pieceWeightScaleInfo")):
        if isinstance(row, dict):
            packs[str(row.get("skuId")) if row.get("skuId") else ""] = _package(row)

    skus = []
    for raw in _as_dict(sku_model.get("skuInfoMap")).values():
        if not isinstance(raw, dict):
            continue
        sku_id = str(raw.get("skuId")) if raw.get("skuId") else None
        size = packs.get(sku_id or "") or {}
        weight_kg = _number(weights.get(sku_id)) if sku_id else None
        skus.append({
            "id": sku_id,
            "spec_id": _clean(raw.get("specId")),
            "options": _sku_options(raw.get("specAttrs")),
            "price": _number(raw.get("discountPrice") if raw.get("discountPrice") not in (None, "") else raw.get("price")),
            "original_price": _number(raw.get("price")),
            "stock": _to_int(raw.get("canBookCount")),
            "sold_count": _to_int(raw.get("saleCount")),
            "is_on_promotion": bool(raw.get("isPromotionSku")),
            "weight_g": size.get("weight_g") or (round(weight_kg * 1000) if weight_kg else None),
            "length_cm": size.get("length_cm"),
            "width_cm": size.get("width_cm"),
            "height_cm": size.get("height_cm"),
            "volume_cm3": size.get("volume_cm3"),
        })

    variants = []
    for prop in _as_list(sku_model.get("skuProps")):
        if isinstance(prop, dict):
            variants.append({
                "name": _text(prop.get("prop")),
                "unit": _clean(prop.get("unit")),
                "values": [{"name": _text(v.get("name")), "image": _link(v.get("imageUrl"))}
                           for v in _as_list(prop.get("value")) if isinstance(v, dict) and v.get("name")],
            })

    video = _as_dict(gallery.get("video"))
    # the page's review block is the SHOP's: two products of one shop carry the same block
    # (4,404 reviews each, 2026-12-11), while the product's own summary (products/reviews) counts 108 and 209
    rate = _as_dict(title_block.get("rateInfo"))
    shop_summary = parse_rating_summary({"model": rate}) if rate else None
    whole = packs.get("")       # a product without variants: one row for the product itself
    unit_weight = _number(freight.get("unitWeight") or shipping.get("unitWeight"))
    member_id = _clean(base.get("sellerMemberId") or temp.get("sellerMemberId"))
    labels = _text_list([_text(v) for v in _as_list(title_block.get("labels"))] +
                        [_text(t.get("text")) for t in _as_list(title_block.get("tagList")) if isinstance(t, dict)])
    cross = _as_dict(root.get("offerCrossBorderModel"))
    # the page's two sold lines: "已售 1300+ 块" (sold here) and "全网销量 1400+ 块" (sold on every site of the group)
    sold_text = sold_everywhere_text = None
    for line in _as_list(title_block.get("scrollInfo")):
        if isinstance(line, dict) and line.get("text"):
            text = _clean(" ".join(str(line.get(k) or "") for k in ("prefix", "text", "suffix")))
            if "全网" in str(line.get("prefix") or ""):
                sold_everywhere_text = sold_everywhere_text or text
            else:
                sold_text = sold_text or text

    return {
        "id": offer_id,
        "title": _text(title_block.get("title") or temp.get("offerTitle") or gallery.get("subject")),
        "link": refs.product_link(offer_id),
        "category_id": str(temp.get("postCategoryId") or base.get("catId")) if (temp.get("postCategoryId") or base.get("catId")) else None,
        "top_category_id": str(temp.get("topCategoryId")) if temp.get("topCategoryId") else None,
        "price": min(prices) if prices else None,
        "price_max": max(prices) if prices else None,
        "currency": CURRENCY,
        "unit": _clean(price_block.get("unit") or temp.get("offerUnit") or title_block.get("unit")),
        "is_priced_per_variant": priced_per_sku,
        "price_tiers": [] if priced_per_sku else current,
        "min_order_quantity": _to_int(order.get("beginNum")),
        "sold_count": _to_int(order.get("saledCount") if order.get("saledCount") is not None else temp.get("saledCount")),
        "sold_text": sold_text or (_clean(title_block.get("saleNum")) if not sold_everywhere_text else None),
        "sold_everywhere_text": sold_everywhere_text,
        "stock": _to_int(order.get("canBookedAmount")),
        "images": [link for link in (_link(v) for v in _as_list(gallery.get("offerImgList") or gallery.get("mainImage"))) if link],
        "video": {
            "link": _link(video.get("videoUrl")),
            "cover": _link(video.get("coverUrl")),
            "title": _clean(video.get("title")),
        } if video.get("videoUrl") else None,
        "labels": labels,
        "attributes": [{"name": _text(a.get("name")), "value": _attribute_value(a)}
                       for a in _as_list(_fields(modules, "productAttributes").get("data"))
                       if isinstance(a, dict) and a.get("name")],
        "variants": variants,
        "skus": skus,
        "package": {
            "weight_g": (whole or {}).get("weight_g") or (round(unit_weight * 1000) if unit_weight else None),
            "length_cm": (whole or {}).get("length_cm"),
            "width_cm": (whole or {}).get("width_cm"),
            "height_cm": (whole or {}).get("height_cm"),
            "volume_cm3": (whole or {}).get("volume_cm3"),
        },
        "shipping": {
            "ships_from": _clean(freight.get("location")),
            "delivery_text": _clean(shipping.get("deliveryLimitText") or freight.get("logisticsText")),
            "ships_within_days": _to_int(freight.get("deliveryLimit")),
            "fee": _number(shipping.get("postFeeValue") if shipping.get("postFeeValue") is not None else freight.get("totalCost")),
            "fee_note": _clean(shipping.get("showFreightBenefitTag")),        # "低于均值": under the category's average
            "is_free": bool(freight.get("freeDeliverFee")),
            "lead_times": [{"min_quantity": _to_int(t.get("reserveBeginAmount")), "max_quantity": _to_int(t.get("reserveEndAmount")),
                            "days": _to_int(t.get("deliverDays"))}
                           for t in _as_list(_g(root, "reserveData", "reserveDeliverTimeInfos", default=None))
                           if isinstance(t, dict)],
        },
        "services": [{"name": _text(s.get("serviceName")), "description": _text(s.get("description"))}
                     for s in _as_list(_fields(modules, "mainServices").get("guaranteeList"))
                     if isinstance(s, dict) and s.get("serviceName")],
        "supports_mixed_batch": bool(_g(root, "mixModel", "isSupportMix", default=False)),
        "has_seven_day_returns": bool(root.get("sevenDaysRefund")),
        "is_dropshipping": bool(_g(root, "offerSign", "isDistribution", default=False)),
        "is_cross_border": bool(_g(root, "offerModelSign", "isCrossBorderOffer", default=False)),
        "cross_border": {
            "has_foreign_language_package": bool(cross.get("foreignLanguagePackageAvailable")),
            "has_foreign_language_manual": bool(cross.get("foreignLanguageInstructionAvailable")),
            "has_box_mark": bool(cross.get("boxMarkAvailable")),
            "has_fba_label": bool(cross.get("fbaLabelAvailable")),
        },
        "supplier": {
            "member_id": member_id,
            "login_id": _clean(base.get("sellerLoginId") or temp.get("sellerLoginId")),
            "user_id": str(base.get("sellerUserId")) if base.get("sellerUserId") else None,
            "name": _text(shop.get("companyName") or temp.get("companyName")),
            "link": refs.supplier_link(member_id),
            "shop_link": _bare_link(base.get("sellerWinportUrl")),
            "kind": _clean(shop.get("cardType")),
            "service_score": _number(_first_float(shop.get("sellerSlrServiceScore"))),
            "repeat_buyer_rate_3m": _percent(shop.get("byrRepeatRate3m")),
            "is_power_merchant": bool(shop.get("isPm") or shop.get("isPmPlus")),
            "is_source_factory": bool(shop.get("isPmSource")),
            "is_trust_pass_member": bool(_g(root, "sellerSign", "isTp", default=False)),
            "rating": shop_summary,
        },
        "description_link": _link(_fields(modules, "description").get("detailUrl")),
    }


def seller_of(product):
    """What the review calls need of a parsed product: (login id, main picture)."""
    return (_g(product, "supplier", "login_id", default=None), (product.get("images") or [None])[0])


_DESCRIPTION_RE = re.compile(r"^\s*var\s+offer_details\s*=\s*", re.S)
_IMG_RE = re.compile(r'<img\b[^>]*?\bsrc\s*=\s*["\']([^"\']+)["\']', re.I)
_HIDDEN_BLOCK_RE = re.compile(r'<div[^>]*display:\s*none[^>]*>.*?</div>', re.I | re.S)


def parse_description(text):
    """A product's description file (`var offer_details={"content": "<html>"};`)
    -> {html, text, images}; all None / empty for a file without content."""
    body = _DESCRIPTION_RE.sub("", text or "", count=1).strip().rstrip(";").strip()
    content = None
    if body:
        try:
            content = json.JSONDecoder().raw_decode(body)[0].get("content")
        except (ValueError, AttributeError):
            content = None
    if not isinstance(content, str) or not content.strip():
        return {"html": None, "text": None, "images": []}
    content = content.strip()
    images = []
    for link in _IMG_RE.findall(content):
        link = _link(html_lib.unescape(link))
        if link and link not in images:
            images.append(link)
    return {"html": content, "text": _html_to_text(_HIDDEN_BLOCK_RE.sub("", content)), "images": images}


# ---- suppliers -------------------------------------------------------------------------

def card_parts(page_data):
    """The blocks of a factory card page's data that the supplier record is
    read from: (the card's own record, its registration, its categories,
    the first page of its products, its reviews, the member lookup)."""
    core = registration = member = None
    categories, products, comments = [], {}, {}
    for block in _as_dict(page_data).values():
        if not isinstance(block, dict):
            continue
        if isinstance(block.get("initShopInfo"), dict) and core is None:
            core = block["initShopInfo"]
        if isinstance(block.get("memberInfo"), dict) and member is None:
            member = block["memberInfo"]
        if isinstance(block.get("authInfo"), dict) and registration is None:
            registration = block["authInfo"].get("result") if isinstance(block["authInfo"].get("result"), dict) else None
        if isinstance(block.get("initCateList"), list) and block["initCateList"]:
            categories = block["initCateList"]
        if isinstance(block.get("initOfferList"), dict):
            products = block["initOfferList"]
        if isinstance(block.get("initCommentList"), dict):
            comments = block["initCommentList"]
    return core or {}, registration, categories, products, comments, member or {}


def supplier_page_data(html):
    """The data a factory card page carries (`window.$$pageData = {…}`), or None."""
    data = _assigned_json(html or "", "window.$$pageData")
    return data if isinstance(data, dict) else None


def _measure(block, key="data"):
    block = _as_dict(block)
    value = block.get(key)
    if isinstance(value, bool) or value in (None, ""):
        return None
    number = _number(value)
    return number if number is not None else _clean(str(value))


def parse_registration(raw, show_legal_representative=False):
    """A supplier's business registration. The legal representative's name
    is in the data and not on the page: it is returned only when asked
    (config.ONE_SIX_EIGHT_EIGHT_LEGAL_REPRESENTATIVE)."""
    if not isinstance(raw, dict):
        return None
    out = {
        "company_name": _text(raw.get("companyNameCn")),
        "company_name_english": _text(raw.get("companyNameEn")),
        "credit_code": _clean(raw.get("socialCreditCode")),
        "registration_number": _clean(raw.get("regCode")),
        "registered_capital": _clean(raw.get("regCapital")),
        "company_type": _clean(raw.get("legalStatus")),
        "legal_representative": _clean(raw.get("companyPrincipal")),
        "founded": _site_date(raw.get("establishedYear") or raw.get("startYear")),
        "licensed_from": _site_date(raw.get("startYear")),
        "licensed_until": _site_date(raw.get("endYear")) or _clean(raw.get("endYear")),
        "registered_address": _clean(raw.get("addressTitle")),
        "registration_authority": _clean(raw.get("regOrgan")),
        "business_scope": _clean(raw.get("companyBusinessLine")),
        "last_annual_check_year": _to_int(raw.get("checkYear")),
        "verified_by": _clean(raw.get("authProvider")),
        "verified_on": _site_date(raw.get("authPassDate")),
    }
    if not show_legal_representative:
        del out["legal_representative"]
    return out


def parse_supplier(core, registration, member_id, categories=None, products=None, comments=None,
                   show_legal_representative=False):
    """A supplier, from the factory card's own record (`core`: the card
    page's initShopInfo, or factoryCoreInfoService's answer) and its
    registration. A supplier that is not a factory has only the
    registration (and reviews); None when the site knows neither."""
    core = _as_dict(core)
    is_factory = bool(core.get("memberId") or core.get("name"))
    if not is_factory and not isinstance(registration, dict):
        return None
    member = _clean(core.get("memberId")) or member_id
    index, scale = _as_dict(core.get("majorIndex")), _as_dict(core.get("factoryScale"))
    staff, area = _as_dict(core.get("employeeData")), _as_dict(core.get("factoryAreaData"))
    devices, gallery = _as_dict(core.get("mainDevice")), _as_dict(core.get("factoryShopGallery"))
    video = _as_dict(gallery.get("videoResult"))
    cross = _as_dict(core.get("crossBorderAbility"))
    reg = parse_registration(registration, show_legal_representative)
    pictures_, seen = [], set()

    def add_picture(link, caption=None):
        link = _link(link)
        if link and link not in seen:
            seen.add(link)
            pictures_.append({"link": link, "caption": _text(caption)})

    for item in _as_list(gallery.get("companyImg")):          # the audited pictures, each with what it shows
        if isinstance(item, dict):
            add_picture(item.get("url"), item.get("name"))
    for link in _as_list(gallery.get("imageList")):
        add_picture(link)
    for group in _as_list(core.get("factorySelfUploadImages")):
        for item in _as_list(group):
            if isinstance(item, dict):
                add_picture(item.get("imageUrl"), item.get("title"))
    for link in _as_list(_g(core, "productLine", "productLinePics", default=None)):
        add_picture(link, "生产线")
    records = [{"name": _text(r.get("name")), "count": _to_int(r.get("cnt")), "link": _link(r.get("pcLinkUrl") or r.get("linkUrl"))}
               for r in _as_dict(core.get("corporateIntegrateData")).values()
               if isinstance(r, dict) and r.get("hasInfo") and r.get("name")]
    latitude, longitude = _number(core.get("factoryLatitude")), _number(core.get("factoryLongitude"))
    summary = parse_rating_summary({"model": _as_dict(comments).get("label")}) if isinstance(_as_dict(comments).get("label"), dict) else None
    return {
        "member_id": member,
        "login_id": _clean(core.get("loginId")),
        "name": _text(core.get("name")) or (reg or {}).get("company_name"),
        "link": refs.supplier_link(member),
        "shop_link": _bare_link(core.get("shopPcWpIndexUrl")),
        "is_factory": is_factory,
        "profile": _clean(core.get("factoryProfile")),
        "main_products": _split(core.get("productionService"), r"[;；]+"),
        "years_on_site": _to_int(core.get("tpYears")),
        "founded": _site_date(core.get("companyYearStarted")) or (reg or {}).get("founded"),
        "tags": _text_list([_text(t.get("value") or t.get("txtContent")) for t in _as_list(core.get("highQualityTagList"))
                            if isinstance(t, dict)]),
        "location": {
            "city": _clean(core.get("location")),
            "address": _clean(core.get("factoryDetailedAddress")) or (reg or {}).get("registered_address"),
            "latitude": latitude if latitude else None,
            "longitude": longitude if longitude else None,
        },
        "badges": {
            "is_super_factory": bool(core.get("superFactory")),
            "is_source_flagship": bool(core.get("isOriginFlagship")),
            "is_power_merchant": bool(core.get("pm")),
            "is_gold_manufacturer": bool(core.get("goldProduction")),
            "is_verified_factory": bool(core.get("isRealFactory")),
            "medal": _clean(_g(index, "medalName", "data", default=None)),
            "audited_by": _clean(core.get("factory3rdPartyAuthProvider")),
            "audit_report_number": _clean(_g(core, "authData", "reportNum", default=None)),
            "audit_label": _text(_g(core, "factoryAuthTag", "text", default=None)),
        },
        "performance": {
            "repeat_buyer_rate": _percent(_g(index, "reBuyRate", "data", default=None)),
            "response_rate": _percent(_g(index, "responseRate", "data", default=None)),
            "on_time_rate": _percent(_g(index, "protectionRate", "data", default=None)),
            "service_stars": _number(index.get("nps_service_star")),
            "interested_buyers": _to_int(_g(index, "intendedBuyerCount", "data", default=None)),
            "custom_orders_value_text": _clean(" ".join(str(v) for v in (
                _g(index, "customGmvSum", "data", default=None), _g(index, "customGmvSum", "unit", default=None)) if v not in (None, ""))),
            "guaranteed_orders_text": _clean(" ".join(str(v) for v in (
                _g(index, "easyBuyGmvSum", "data", default=None), _g(index, "easyBuyGmvSum", "unit", default=None)) if v not in (None, ""))),
        },
        "staff": {
            "employees_text": _clean(staff.get("workerNum2")),
            "employees_audited": _to_int(staff.get("deepWorkerNum2")),
            "production_staff_text": _clean(_g(staff, "productNum", "productNum", default=None)),
            "production_staff_audited": _to_int(_g(staff, "productNum", "deepProductNum", default=None)),
        },
        "factory": {
            "area_m2": _number(area.get("factoryControlAcreage")),
            "area_audited_m2": _number(area.get("deepFactoryControlAcreage")),
            "production_lines": _to_int(_g(core, "productLine", "productLineNum", default=None)),
            "machines": _to_int(devices.get("mainDeviceNum")),
            "test_machines": _to_int(devices.get("testDeviceNum")),
            "equipment": [{"name": _text(d.get("equipName")), "model": _clean(d.get("equipVersion")), "brand": _clean(d.get("brand")),
                           "count": _to_int(d.get("equipNum")),
                           "image": next((_link(i.get("pic")) for i in _as_list(d.get("imgList")) if isinstance(i, dict) and i.get("pic")), None)}
                          for d in _as_list(devices.get("mainDevice")) + _as_list(devices.get("testDevice")) if isinstance(d, dict)],
            "annual_trade_volume": _clean(scale.get("annualTradeVolume")),
            "monthly_output_value": _clean(scale.get("monthProductValue")),
            "min_order": _clean(scale.get("minOrderNum")),
            "min_order_oem": _clean(scale.get("minOrderNumOem")),
            "material_purchase_time": _clean(scale.get("materialPurchaseDay")),
            "processing_modes": _split(scale.get("processingCapacity"), r"\s+"),
            "special_processes": _split(scale.get("specialProcess"), r"\s+"),
            "has_vat_invoice": {"有": True, "无": False}.get(_clean(scale.get("isVatInvoice"))),
            "invoice_tax_points": _number(scale.get("invoicePoint")),
            "brands_count": _to_int(_g(core, "brand", "deepBrandNum", default=None)),
            "patents_count": _to_int(_g(core, "patent", "displayPatentNum", default=None)),
            "licenses_count": _to_int(_g(core, "license", "licenseNum", default=None)),
            "partners_count": _to_int(_g(core, "partner", "partnerNum", default=None)),
        },
        "export": {
            "core_markets": _clean(cross.get("coreMarkets")),
            "annual_export_revenue": _clean(cross.get("annualExportRevenue")),
            "export_experience_years": _clean(cross.get("exportExperienceYears")),
            "overseas_warehouses": _clean(cross.get("overseasWarehouseInfos")),
        },
        "registration": reg,
        "company_records": records,
        "categories": [{"id": str(c.get("cateId")) if c.get("cateId") else None, "name": _text(c.get("cateName"))}
                       for c in _as_list(categories) if isinstance(c, dict)],
        "products_count": _to_int(_as_dict(products).get("total")),
        "images": pictures_,
        "video": {
            "link": _link(video.get("videoAddress")),
            "cover": _link(video.get("coverImg")),
        } if video.get("videoAddress") else None,
        "virtual_tour_link": _link(core.get("globalViewUrl") or _g(gallery, "fullView", "viewUrl", default=None)),
        "rating": summary,
        "latest_reviews": [parse_review(raw, with_products=True)
                           for raw in _as_list(_as_dict(comments).get("comment")) if isinstance(raw, dict)],
    }


def parse_supplier_page(html, member_id, show_legal_representative=False):
    """A factory card page -> the supplier (parse_supplier); None when the
    page has no data or the site knows no such supplier."""
    data = supplier_page_data(html)
    if data is None:
        return None
    core, registration, categories, products, comments, _member = card_parts(data)
    return parse_supplier(core, registration, member_id, categories, products, comments, show_legal_representative)


# ---- the supplier search lists ---------------------------------------------------------

_EMPLOYEES = {"a": "10人以下", "b": "11-50人", "c": "51-100人", "d": "101-500人", "e": "501-1000人", "f": "1000人以上"}   # as the site's own script prints the code
_BUSINESS_MODES = {"1": "生产加工", "2": "经销批发", "4": "招商代理", "8": "商业服务"}                                 # the same for `businessMode`
_LIST_SPLIT = r"[\x1d,，;；]+"            # the lists write their multi-valued texts with a group separator, a comma or a semicolon


def _rate(value):
    """'0.56' / '1' / 0.99639 -> 56 / 100 / 99.64 (the lists write a rate as a share of 1); None for none."""
    number = _first_float(value) if value not in (None, "") and not isinstance(value, bool) else None
    return _number(round(number * 100, 2)) if number is not None else None


def _positive(value):
    """A count or a size; the lists write 'not given' as 0, '' or -1."""
    number = _number(_first_float(value)) if value not in (None, "") and not isinstance(value, bool) else None
    return number if number and number > 0 else None


def orders_band(count):
    """An order count the way the supplier search page prints it: 684 ->
    '600+', 12 -> '10+', 7 -> '7', 170652 -> '17万+'."""
    count = _to_int(count)
    if count is None or count < 0:
        return None
    if count < 10:
        return str(count)
    for limit, step in ((100, 10), (1000, 100), (10000, 1000)):
        if count < limit:
            return f"{count // step * step}+"
    if count < 100000000:
        return f"{count // 10000}万+"
    whole, tenth = count // 100000000, count // 10000000 % 10
    return f"{whole}亿+" if not tenth else f"{whole}.{tenth}亿+"


def _json_list(value):
    """A list the site writes as JSON text inside a field ('[{"brandName": …}]')."""
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            return _as_list(json.loads(value))
        except ValueError:
            return []
    return []


def _shop_address(value):
    """'shop1744476r56323.1688.com' -> 'https://shop1744476r56323.1688.com'."""
    value = _clean(value)
    if not value:
        return None
    return _bare_link(value if value.startswith(("http", "//")) else "//" + value)


_NO_VALUE = ("", "null", "-", "--", "无", "/")          # what the list writes for an attribute left empty


def _brief_attributes(value):
    """'品牌:科思睿 适用机型:华为 适用型号:华为Pura,70、华为P60' -> [{name, value}, …]:
    the list writes a product's attributes as one text, a space between two
    of them (a space inside a value is written as a comma)."""
    out = []
    for pair in (value or "").split() if isinstance(value, str) else []:
        name, colon, text = pair.partition(":")
        if colon and name not in _NO_VALUE and text not in _NO_VALUE:
            out.append({"name": name, "value": text})
    return out


_THUMBNAIL_RE = re.compile(r"\.\d{2,4}x\d{2,4}(?=\.(?:jpe?g|png|webp)$)", re.I)


def _full_size(link):
    """A picture link without the list's thumbnail size ('…-cib.220x220.jpg' -> '…-cib.jpg')."""
    return _THUMBNAIL_RE.sub("", link) if link else link


def _supplier_product(product_id, title, image, price, unit=None, min_order=None, custom_price=None, sold=None,
                      orders=None, is_custom=False, attributes=None):
    product_id = str(product_id) if product_id else None
    return {
        "id": product_id,
        "title": _text(title),
        "link": refs.product_link(product_id),
        "image": _full_size(_image(image)),
        "price": _number(price),
        "custom_price": _number(custom_price),      # a factory's price for a made-to-order run
        "currency": CURRENCY,
        "unit": _clean(unit),
        "min_order_quantity": _to_int(min_order),
        "sold_count": _to_int(sold),
        "orders_count": _to_int(orders),
        "is_custom": bool(is_custom),
        "attributes": attributes or [],
    }


def _supplier_row(**fields):
    """One supplier of either list, every key present: the two lists fill different ones."""
    row = {
        "member_id": None, "login_id": None, "name": None, "link": None, "shop_link": None, "image": None,
        "is_ad": False, "is_factory": None, "business_mode": None, "years_on_site": None, "main_products": [],
        "location": {"province": None, "city": None, "address": None, "latitude": None, "longitude": None},
        "badges": {"is_super_factory": False, "is_verified_factory": False, "is_factory_inspected": None,
                   "is_business_inspected": None, "is_power_merchant": None, "factory_level": None,
                   "has_invoice_service": None, "has_24h_response": None},
        "tags": [], "highlights": [],
        "performance": {"repeat_buyer_rate": None, "response_rate": None, "fulfilment_rate": None, "overall_score": None,
                        "service_score": None, "interested_buyers": None, "orders_90d_text": None},
        "factory": {"area_m2": None, "employees_text": None, "equipment_count": None, "processing_modes": [],
                    "oem_modes": [], "order_types": [], "technologies": [], "min_order": None, "has_samples": None,
                    "has_free_samples": None},
        "categories": [], "rankings": [], "brands": [],
        "virtual_tour_link": None, "audit_report_link": None, "certificates_link": None,
        "products": [],
    }
    for key, value in fields.items():
        if isinstance(row.get(key), dict):
            row[key].update(value)
        else:
            row[key] = value
    return row


def _with_sales(row, sales):
    """The row with `sales_90d` right after its `performance` block."""
    out = {}
    for key, value in row.items():
        out[key] = value
        if key == "performance":
            out["sales_90d"] = sales
    return out


def _sales_numbers(orders, amount_cents, units, custom_amount, amount_text=None):
    """The figures a supplier list carries and its page does not print (it
    prints a band of the order count alone, '600+')."""
    amount = _number(_first_float(amount_cents)) if amount_cents not in (None, "") else None
    return {"orders": _to_int(orders), "units": _to_int(units),
            "amount": _number(round(amount / 100, 2)) if amount is not None else None,
            "amount_text": _clean(amount_text),          # the list's own band of the amount: "170万+"
            "custom_orders_amount": _number(round(_first_float(custom_amount), 2)) if custom_amount not in (None, "") else None,
            "currency": CURRENCY}


def parse_company_row(raw, show_sales_numbers=False):
    """One supplier of the supplier search list (factories and traders)."""
    model = _as_dict(raw.get("companyModel"))
    member_id = _clean(model.get("userId"))
    shop = _shop_address(model.get("domainUri"))
    latitude, longitude = _number(_first_float(model.get("latitude"))), _number(_first_float(model.get("longitude")))
    row = _supplier_row(
        member_id=member_id,
        login_id=_clean(model.get("loginId")),
        name=_text(model.get("company")),
        link=refs.supplier_link(member_id),
        shop_link=shop,
        image=_image(model.get("picUrl")),
        is_ad=str(model.get("algoResultType") or "").upper() == "P4P",
        is_factory=_bool(model.get("isFactory")),
        business_mode=_BUSINESS_MODES.get(str(model.get("businessMode"))),
        years_on_site=_positive(model.get("tpServiceYear")),
        main_products=_split(model.get("productionService"), r"[;；]+"),
        location={"province": _clean(model.get("province")), "city": _clean(model.get("city")),
                  "address": _clean(model.get("address")),
                  "latitude": latitude if latitude else None, "longitude": longitude if longitude else None},
        badges={"is_super_factory": bool(raw.get("superFactory")),
                "is_verified_factory": bool(raw.get("shiliFactory")),
                "is_factory_inspected": bool(raw.get("factoryInspection")),
                "is_business_inspected": bool(raw.get("businessInspection")),
                "is_power_merchant": bool(raw.get("shiliCompany")) or str(model.get("memberLevel") or "") == "PM",
                "factory_level": _clean(model.get("factoryLevel"))},
        tags=_split(raw.get("factoryTag") or model.get("factoryTag"), _LIST_SPLIT),
        performance={"repeat_buyer_rate": _rate(model.get("repeatRate")),
                     "response_rate": _rate(model.get("wwResponseRate")),
                     "fulfilment_rate": _rate(model.get("complianceRate")),
                     "overall_score": _positive(model.get("compositeNewScore")),
                     "service_score": _positive(model.get("serveScore")),
                     "interested_buyers": _to_int(model.get("buyerWillCnt")),
                     "orders_90d_text": orders_band(model.get("payMordCnt3Month"))},
        factory={"area_m2": _positive(model.get("factorySize")),
                 "employees_text": _EMPLOYEES.get(str(model.get("employeesCount") or "").lower()),
                 "equipment_count": _positive(model.get("equipNum")),
                 "processing_modes": _split(raw.get("manufactureType") or model.get("manufactureType"), _LIST_SPLIT),
                 "oem_modes": _split(raw.get("oemMode") or model.get("oemMode"), _LIST_SPLIT),
                 "order_types": _split(raw.get("orderType") or model.get("orderType"), _LIST_SPLIT),
                 "technologies": _split(raw.get("technologyType") or model.get("technologyType"), _LIST_SPLIT),
                 "min_order": _positive(model.get("minimumOrder")),
                 "has_samples": _bool(model.get("proofing")),
                 "has_free_samples": _bool(model.get("freeProofing"))},
        rankings=[{"name": _text(r.get("ranking_name")), "kind": _clean(r.get("sort_type")), "rank": _to_int(r.get("sort_no")),
                   "category_id": str(r.get("ranking_id")) if r.get("ranking_id") else None, "link": None}
                  for r in _json_list(model.get("factoryRanking")) if isinstance(r, dict)],
        brands=_text_list([_text(b.get("brandName")) for b in _json_list(model.get("brandInfo")) if isinstance(b, dict)] +
                          [_text(_g(raw, "companyBrandSiteVO", "chineseName", default=None))]),
        virtual_tour_link=_link(model.get("factoryPanorcPic")),
        audit_report_link=_link(raw.get("changfangUrl")) if raw.get("showChangfangUrl") else None,
        certificates_link=_shop_page(raw.get("zhengshuUrl")),
        products=[_supplier_product(_offer_id(p.get("detailUrl")), p.get("subject"), p.get("picUrl"), p.get("price"),
                                    unit=p.get("unit"), sold=p.get("saleQuantity"), orders=p.get("bookedCount"),
                                    is_custom=p.get("processingOffer"), attributes=_brief_attributes(p.get("brief")))
                  for p in _as_list(raw.get("companyOffers")) if isinstance(p, dict)],
    )
    if show_sales_numbers:
        row = _with_sales(row, _sales_numbers(model.get("payMordCnt3Month"), model.get("payOrdAmt3m"),
                                              model.get("saleQuantity3Month"), model.get("jgdzPayAmt"),
                                              raw.get("fuzzyPayOrdAmt3m")))
    return row


_OFFER_LINK_RE = re.compile(r"/offer/(\d{9,15})\.html")


def _offer_id(link):
    match = _OFFER_LINK_RE.search(link) if isinstance(link, str) else None
    return match.group(1) if match else None


def _shop_page(value):
    """'shop1744476r56323.1688.com/page/creditdetail_certificate.htm' -> the link, with its scheme."""
    value = _clean(value)
    if not value:
        return None
    return _link(value if value.startswith(("http", "//")) else "//" + value)


def parse_company_list(answer, page, show_sales_numbers=False):
    """The supplier search list's answer -> {results, pagination}; None
    when it carries no list. The site counts at most 2,000 suppliers and
    serves a signed-out visitor the first three pages of them."""
    data = _g(answer, "data", "data", default=None)
    if not isinstance(data, dict) or ("companyWithOfferLists" not in data and "totalCount" not in data):
        return None
    # a keyword without a match answers its counts (0) and no list
    rows = [parse_company_row(raw, show_sales_numbers) for raw in _as_list(data.get("companyWithOfferLists"))
            if isinstance(raw, dict) and isinstance(raw.get("companyModel"), dict)]
    total = _to_int(data.get("totalCount")) or 0
    if not total:
        rows = []          # what is left are sponsored rows that match nothing
    return {"results": rows, "pagination": _pagination(page, SUPPLIERS_PAGE_SIZE, total, MAX_COMPANY_PAGE)}


def _factory_ranking(feature):
    feature = _as_dict(feature)
    if not feature.get("description"):
        return None
    return {"name": _text(feature.get("description")), "kind": _clean(feature.get("type")),
            "rank": _to_int(feature.get("rankNo")),
            "category_id": str(feature.get("cateId")) if feature.get("cateId") else None,
            "link": _link(feature.get("pcLandingUrl"))}


def parse_factory_row(raw, show_sales_numbers=False):
    """One factory of the factory search list."""
    info = _as_dict(raw.get("factoryInfo"))
    more, featured = _as_dict(info.get("factoryRecommMap")), _as_dict(info.get("factoryOfferRecommMap"))
    member_id = _clean(info.get("userId"))
    products, seen = [], set()

    def add(product):
        if product["id"] and product["id"] not in seen:
            seen.add(product["id"])
            products.append(product)

    def custom_terms(recommended):
        recommended = _as_dict(recommended)
        amount = _as_dict(recommended.get("processMinBeginAmountStruct"))
        return {"custom_price": _g(recommended, "priceStruct", "processMinPrice", default=None),
                "min_order": amount.get("offerMinProcessAmount"), "unit": amount.get("offerMinProcessAmountUnit")}

    if info.get("offerId"):
        add(_supplier_product(info.get("offerId"), info.get("subject") or featured.get("title"),
                              info.get("picUrl") or featured.get("mainImageUrl"),
                              _g(info, "priceInfoModel", "price", default=None),
                              **(custom_terms(featured) if str(featured.get("itemId")) == str(info.get("offerId")) else {})))
    for item in _as_list(raw.get("factoryOfferList")):
        if isinstance(item, dict):
            add(_supplier_product(item.get("id"), item.get("subject"), item.get("picUrl"),
                                  _g(item, "priceInfoModel", "price", default=None)))
    for item in _as_list(raw.get("factoryCustomizeOffers")):
        if isinstance(item, dict):
            add(_supplier_product(item.get("id"), item.get("subject"), item.get("picUrl"),
                                  _g(item, "priceInfoModel", "price", default=None), is_custom=True,
                                  **custom_terms(item.get("factoryOfferRecommMap"))))
    rankings = [r for r in (_factory_ranking(more.get("feature")), _factory_ranking(more.get("goldProductionFeature"))) if r]
    row = _supplier_row(
        member_id=member_id,
        login_id=_clean(info.get("loginId")),
        name=_text(info.get("company") or more.get("facName")),
        link=refs.supplier_link(member_id),
        shop_link=refs.shop_link(member_id),
        image=_image(info.get("picUrl")),
        is_ad=str(info.get("type") or "").lower() in ("p4p", "bidking"),
        is_factory=_bool(info.get("isFactory")),
        years_on_site=_positive(info.get("tpServiceYear")),
        main_products=_split(info.get("productionService"), r"[;；]+"),
        location={"city": _clean(info.get("city"))},
        badges={"is_super_factory": _bool(info.get("superFactory")) or False,
                "is_verified_factory": _bool(info.get("shili")) or False,
                "is_power_merchant": _bool(more.get("isPm")),
                "factory_level": _clean(info.get("factoryLevel") or _g(more, "badge", "value", default=None)),
                "has_invoice_service": _bool(more.get("hasInvoiceService")),
                "has_24h_response": _bool(more.get("isSupport7x24h"))},
        tags=_text_list([_text(t.get("value")) for t in _as_list(more.get("highQualityTags")) if isinstance(t, dict)] +
                        [_text(w) for w in _as_list(info.get("recommendWords"))]),
        highlights=_text_list([_text(c.get("value")) for c in _as_list(more.get("recommendComments")) if isinstance(c, dict)] +
                              [_text(t) for t in _as_list(_g(more, "aiRecommend", "tags", default=None))]),
        performance={"repeat_buyer_rate": _rate(info.get("repeatRate")),
                     "response_rate": _rate(info.get("wwResponseRate")),
                     "fulfilment_rate": _rate(info.get("complianceRate")),
                     "interested_buyers": _to_int(info.get("buyerWillCnt"))},
        factory={"area_m2": _positive(info.get("factorySize")),
                 "employees_text": _EMPLOYEES.get(str(info.get("employeesCount") or "").lower())},
        categories=[{"id": str(c.get("value")) if c.get("value") else None, "name": _text(c.get("name"))}
                    for c in _as_list(more.get("recommendSaleLeafCates")) if isinstance(c, dict) and c.get("name")],
        rankings=rankings,
        virtual_tour_link=_link(info.get("factoryPanorcPic") or more.get("360link")),
        products=products,
    )
    if show_sales_numbers:
        row = _with_sales(row, _sales_numbers(None, info.get("payOrdAmt3m"), None, None))
    return row


def _factory_offer(answer):
    offer = _offer(answer)
    return offer if offer is not None and isinstance(offer.get("companyWithOfferLists"), list) else None


def factory_session(answer):
    """What the next pages of a factory search need of its first page:
    (the list's session id, its page count, its total)."""
    offer = _factory_offer(answer) or {}
    return (_clean(offer.get("sessionId") or (answer.get("sessionId") if isinstance(answer, dict) else None)),
            _to_int(offer.get("pageCount")) or 0, _to_int(offer.get("totalCount")) or 0)


def parse_factory_list(answer, page, total=None, total_pages=None, show_sales_numbers=False):
    """The factory search list's answer -> {results, pagination}; None when
    it carries no list. The list counts its matches anew on every call
    (1,158 to 1,185 for one keyword on 2026-12-10), so the caller passes
    the first page's `total` and `total_pages` for the pages after it."""
    offer = _factory_offer(answer)
    if offer is None:
        return None
    rows = [parse_factory_row(raw, show_sales_numbers) for raw in offer["companyWithOfferLists"]
            if isinstance(raw, dict) and isinstance(raw.get("factoryInfo"), dict)]
    total = _to_int(offer.get("totalCount")) or 0 if total is None else total
    total_pages = _to_int(offer.get("pageCount")) or 0 if total_pages is None else total_pages
    if not total:
        rows, total_pages = [], 0          # what is left are sponsored rows that match nothing
    return {"results": rows,
            "pagination": {"page": page, "items_per_page": SUPPLIERS_PAGE_SIZE, "total_pages": total_pages,
                           "total_count": total}}


# ---- a supplier's shop -----------------------------------------------------------------

_SHOP_ITEM_SPLIT_RE = re.compile(r'<div class="item item-')
_SHOP_ID_RE = re.compile(r'offerId=(\d{9,15})')
_SHOP_IMAGE_RE = re.compile(r'<img\b[^>]*?\bdata-src="([^"]+)"|<img\b[^>]*?\bsrc="([^"]+)"')
_SHOP_TITLE_RE = re.compile(r'<div class="title">\s*<p[^>]*>(.*?)</p>', re.S)
_SHOP_PRICE_RE = re.compile(r'<span class="price">([^<]*)<')
_SHOP_COUNT_RE = re.compile(r'<span class="count[^"]*">([^<]*)<')
_CN_COUNT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(万|亿)?")
_CN_UNITS = {"万": 10000, "亿": 100000000}


def _cn_count(value):
    """'成交441笔' -> 441; '成交1.2万笔' -> 12000; None for a text without a number."""
    match = _CN_COUNT_RE.search(value) if isinstance(value, str) else None
    if not match:
        return None
    return int(round(float(match.group(1)) * _CN_UNITS.get(match.group(2), 1)))


def parse_shop_product(block):
    """One row of a shop's product list (a block of the list's HTML)."""
    found = _SHOP_ID_RE.search(block)
    product_id = found.group(1) if found else None
    image = _SHOP_IMAGE_RE.search(block)
    title, price, count = _SHOP_TITLE_RE.search(block), _SHOP_PRICE_RE.search(block), _SHOP_COUNT_RE.search(block)
    orders_text = _clean(count.group(1)) if count else None
    return {
        "id": product_id,
        "title": _text(title.group(1)) if title else None,
        "link": refs.product_link(product_id),
        "image": _link(html_lib.unescape(image.group(1) or image.group(2))) if image else None,
        "price": _number(_first_float(price.group(1))) if price and price.group(1).strip() else None,
        "currency": CURRENCY,
        "orders_count": _cn_count(orders_text),          # "成交441笔": deals closed; "成交1.2万笔" is 12000
        "is_shop_pick": 'class="icon-dianbao"' in block,     # the shop's own mark on its best sellers
    }


def parse_shop_products(content, page):
    """One page of a shop's whole product list (the rows as HTML) ->
    {results, pagination}. The list publishes no total: a full page says
    there may be more."""
    rows = [row for row in (parse_shop_product(block) for block in _SHOP_ITEM_SPLIT_RE.split(content or "")[1:])
            if row["id"]]
    return {"results": rows,
            "pagination": {"page": page, "items_per_page": SHOP_PAGE_SIZE, "total_pages": None, "total_count": None,
                           "has_next": len(rows) >= SHOP_PAGE_SIZE}}


_HEADER_FACTS = {"acreage": "factory_area_m2", "worker_num": "employees", "mainDevice": "equipment_count",
                 "patent_num": "patents_count", "patentsNum": "certificates_count", "patentsName": "certificate_name"}
_HEADER_SCORES = {"售后体验": "after_sales", "商品体验": "goods", "物流体验": "logistics", "咨询体验": "consultation"}


def _coordinates(value):
    """'119.548983,25.484497' (longitude first) -> (latitude, longitude); (None, None) for none."""
    parts = [_number(_first_float(part)) for part in str(value or "").split(",") if part.strip()]
    if len(parts) != 2 or not all(parts):
        return None, None
    return parts[1], parts[0]


def _fans(value):
    """'3.6w' / '4.2k' / '65' -> 36000 / 4200 / 65."""
    match = re.match(r"\s*(\d+(?:\.\d+)?)\s*([wWkK万千]?)", str(value or ""))
    if not match:
        return None
    return int(round(float(match.group(1)) * {"w": 10000, "万": 10000, "k": 1000, "千": 1000}.get(match.group(2).lower(), 1)))


def parse_shop_header(answer):
    """A shop page's header module -> the shop's own facts; None when the
    module answers none (a member the site does not know)."""
    data = _g(answer, "data", default=None)
    if not isinstance(data, dict) or not data.get("companyName"):
        return None
    address = _as_dict(data.get("addr"))
    latitude, longitude = _coordinates(address.get("memberLbs"))
    facts = {key: None for key in _HEADER_FACTS.values()}
    for fact in _as_list(data.get("cardDetail")):
        if isinstance(fact, dict) and fact.get("code") in _HEADER_FACTS:
            key = _HEADER_FACTS[fact["code"]]
            facts[key] = _clean(fact.get("info")) if key == "certificate_name" else _number(_first_float(fact.get("info")))
    scores = {key: None for key in _HEADER_SCORES.values()}
    for tag in _as_list(data.get("businessTags")):
        if isinstance(tag, dict) and tag.get("text") in _HEADER_SCORES:
            scores[_HEADER_SCORES[tag["text"]]] = _number(_first_float(tag.get("value")))
    certificate, rank = _as_dict(data.get("certInfo")), _as_dict(data.get("rank"))
    return {
        "company_name": _text(data.get("companyName")),
        "company_id": str(data.get("companyId")) if data.get("companyId") else None,
        "main_category": _text(data.get("mainCate")),
        "founded": _site_date(data.get("establishedYear")),
        "years_on_site": _to_int(_first_float(data.get("tpYear"))),
        "followers_count": _fans(_g(data, "fans", "num", default=None)),
        "rating": _number(_first_float(data.get("customerStar"))),
        "repeat_buyer_rate": _percent(data.get("byrRepeatRateText")),
        "pickup_rate": _percent(data.get("lgtFulfillGotRateText")),
        "scores": scores,
        "tags": _text_list([_text(t.get("text")) for t in _as_list(data.get("pcV2FactoryTags")) if isinstance(t, dict)]),
        "guarantees": _text_list([_text(t.get("title")) for t in _as_list(data.get("businessModelList")) if isinstance(t, dict)]),
        "ranking": {"name": _text(rank.get("rankText")), "link": _link(rank.get("rankUrl"))} if rank.get("rankText") else None,
        "audit": {"by": _clean(certificate.get("certType")),
                  "report_number": _clean(re.sub(r"^\s*编号[:：]\s*", "", str(certificate.get("certNum") or ""))),
                  "report_link": _link(certificate.get("linkUrl"))} if certificate else None,
        "facts": facts,
        "location": {"province": _clean(address.get("province")), "address": _clean(address.get("entAddress")),
                     "latitude": latitude, "longitude": longitude},
        "chat_link": _link(_g(data, "commonUrl", "wangWangUrl", default=None)),
    }


def parse_shop_categories(answer):
    """A shop page's navigation module -> the shop's own categories, each
    with its product count and its `children` (two levels)."""
    def walk(raw, with_children):
        out = {"id": str(raw.get("id")) if raw.get("id") else None, "name": _text(raw.get("name")),
               "products_count": _to_int(raw.get("count"))}
        if with_children:
            out["children"] = [walk(child, False) for child in _as_list(raw.get("children")) if isinstance(child, dict)]
        return out
    return [walk(raw, True) for raw in _as_list(_g(answer, "category", "offerCategoryList", default=None))
            if isinstance(raw, dict) and raw.get("name")]


def _phone(value):
    """'86 0591 87456158' -> '+86 0591 87456158'; a number without the country code stays as written; the
    country code alone ('86': the card's value when the shop gives no landline, 2026-12-11) -> None."""
    value = _clean(value)
    if not value or re.fullmatch(r"\+?86", value):
        return None
    return "+" + value if re.match(r"^86[\s\-]", value) else value


def parse_shop_contact(answer):
    """A shop page's contact card -> the company, its contact person,
    phone numbers, address and map point; None when the card is empty.
    The card's `isMale` is left out: it reads "false" for a card without a
    person too, so it does not tell a woman from "not given"."""
    if not isinstance(answer, dict) or not (answer.get("companyName") or answer.get("phoneNum") or answer.get("mobileNo")
                                            or answer.get("name") or answer.get("address")):
        return None
    latitude, longitude = _coordinates(answer.get("memberLbs"))
    return {
        "company_name": _text(answer.get("companyName")),
        "contact_name": _clean(answer.get("name")),
        "job_title": _clean(answer.get("jobTitle")),
        "phone": _phone(answer.get("phoneNum")),
        "mobile": _clean(answer.get("mobileNo")),
        "address": _clean(answer.get("address")),
        "postal_code": _clean(answer.get("zipCode")),
        "latitude": latitude,
        "longitude": longitude,
        "map_link": _link(answer.get("jumpUrl")),
    }


def supplier_from_shop(member_id, header, contact):
    """A supplier the factory card and the registration service know
    nothing of, from its shop page alone: parse_supplier's record with the
    keys the shop fills. None when the shop is unknown too."""
    if not header and not contact:
        return None
    record = parse_supplier({"name": (header or {}).get("company_name") or (contact or {}).get("company_name")}, None, member_id)
    record["is_factory"] = None          # the shop page does not say
    return record


def with_shop(record, header, categories, contact):
    """A supplier record with what its shop page adds: `shop` (the header),
    `shop_categories` and `contact`. A part the site did not answer is
    None (or an empty list); values the card left empty are filled from the
    shop."""
    record = dict(record)
    header = header or None
    shop = None
    if header:
        shop = {key: value for key, value in header.items() if key not in ("location", "company_name")}
        location = dict(record.get("location") or {})
        for key in ("address", "latitude", "longitude"):
            if location.get(key) in (None, ""):
                location[key] = header["location"].get(key)
        location.setdefault("province", None)
        location["province"] = location.get("province") or header["location"].get("province")
        record["location"] = location
        record["name"] = record.get("name") or header.get("company_name")
        record["years_on_site"] = record.get("years_on_site") if record.get("years_on_site") is not None else header.get("years_on_site")
        record["founded"] = record.get("founded") or header.get("founded")
    if contact:
        location = dict(record.get("location") or {})
        for key in ("address", "latitude", "longitude"):
            if location.get(key) in (None, ""):
                location[key] = contact.get(key)
        record["location"] = location
        record["name"] = record.get("name") or contact.get("company_name")
    record["shop_link"] = record.get("shop_link") or refs.shop_link(record.get("member_id"))
    out = {}
    for key, value in record.items():          # contact right after the location, the shop's parts after the card's own
        out[key] = value
        if key == "location":
            out["contact"] = contact or None
    out.setdefault("contact", contact or None)
    out["shop"] = shop
    out["shop_categories"] = categories or []
    return out


# ---- translation -----------------------------------------------------------------------

def translatable(value):
    """True for a text worth sending to the translation call: it holds a Chinese character."""
    return isinstance(value, str) and bool(re.search(r"[一-鿿]", value))
