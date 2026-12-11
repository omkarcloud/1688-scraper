"""The /1688/* endpoint functions (route_glue's route_table calls them with
the schema's loaded kwargs).

What is fetched once and shared (cache.cached_call, keyed on the params
that reach the site):

  the product page   parsed once per product id (1688.product). details
                     takes all of it; reviews take the seller's login id
                     the review calls need; similar takes the main picture.
  a list page        search, category, image and supplier lists are kept
                     as the site answered them, sponsored rows included and
                     in Chinese. `exclude_ads` and `language` are applied to
                     a copy afterwards, so they never cost a second list call.
  an uploaded picture  its id on the site, for the pages of one search.
  a supplier         the factory card and the three modules of its shop page
                     (header, categories, contact card) are asked for side
                     by side and kept as one record. A part the site did
                     not answer is left null and the record is then kept
                     for minutes, not a day, so the next call asks again.
  a factory search   page 1 is kept with the list's own session id: the
                     pages after it are asked for with that id (without it
                     the list answers page 1 again).

`language` other than zh sends the texts of an answer through the site's
own translation call (300 texts a call) and puts the translations in their
place. A text the site sends back unchanged stays as it was.
"""
import copy
from concurrent.futures import ThreadPoolExecutor

import config
from cache import DontCache, cached_call
from one_six_eight_eight import cache_config as ttl
from one_six_eight_eight import fetch, parsers, refs, schemas
from scraper_utils import fanout

CHINESE = refs.DEFAULT_LANGUAGE
SHOP_WORKERS = 32          # threads that ask for the modules of a shop page while the request thread asks for the factory card
_shop_pool = ThreadPoolExecutor(max_workers=SHOP_WORKERS, thread_name_prefix="1688-shop")


# ---- translation ---------------------------------------------------------------------

def _translations(texts, language):
    """{text: translation} for the Chinese texts among `texts`, through the
    site's own translation call."""
    wanted = []
    for text in texts:
        if parsers.translatable(text) and text not in wanted:
            wanted.append(text)
    table = {}
    size = config.ONE_SIX_EIGHT_EIGHT_TRANSLATE_BATCH
    for start in range(0, len(wanted), size):
        table.update(fetch.fetch_translations(wanted[start:start + size], language))
    return table


def _put(holder, key, table):
    value = holder.get(key)
    if isinstance(value, str) and isinstance(table.get(value), str) and table[value].strip():
        holder[key] = table[value].strip()


def _translate_rows(answer, language, keys=("title",)):
    """A list answer with its rows' texts in `language` (a copy; the cached answer stays as it is)."""
    answer = copy.deepcopy(answer)
    language = language or CHINESE          # an empty `language=` loads as None: the site's own text
    answer["language"] = language
    if language == CHINESE:
        return answer
    rows = answer.get("results") or []
    table = _translations([row.get(key) for row in rows for key in keys], language)
    for row in rows:
        for key in keys:
            _put(row, key, table)
    return answer


def _without_ads(answer, exclude_ads):
    if exclude_ads:
        answer = dict(answer, results=[row for row in answer.get("results") or [] if not row.get("is_ad")])
    return answer


# ---- products/search, categories/products ----------------------------------------------

def _filters(sort, min_price, max_price, min_order, province, city, merchant_type, business_type, free_shipping,
             dropshipping, ships_in_48h, new_arrivals, one_per_supplier, attributes):
    offer_tags = [tag for tag, on in ((refs.DROPSHIPPING_TAGS, dropshipping), (refs.SHIPS_IN_48H_TAG, ships_in_48h)) if on]
    return fetch.list_filters(
        sort=refs.SORTS[sort or "relevance"], min_price=min_price, max_price=max_price, min_order=min_order,
        province=province, city=city, merchant_tags=refs.MERCHANT_TYPES.get(merchant_type),
        business_type=refs.BUSINESS_TYPES.get(business_type), free_shipping=free_shipping,
        offer_tags=";".join(offer_tags) or None,            # the site's filter bar joins two picked values with ";"
        tags=refs.NEW_ARRIVALS_TAG if new_arrivals else None,
        one_per_supplier=refs.ONE_PER_SUPPLIER if one_per_supplier else None, attributes=attributes)


def _search_page(query, page, **filters):
    answer = fetch.fetch_search(query, page, _filters(**filters))
    parsed = parsers.parse_list(answer, page)
    if parsed is None:
        raise fetch.OneSixEightEightUpstreamError(
            f"the search answered no list (code {parsers.answer_code(answer)})")
    return {"query": query, "results": parsed["results"], "pagination": parsed["pagination"]}


def _products_search(exclude_ads, language, **params):
    page = cached_call("1688.search_page", params, _search_page, ttl.SEARCH_CACHE)
    return _translate_rows(_without_ads(page, exclude_ads), language)


def products_search(**data):
    return cached_call("1688.products_search", data, _products_search, ttl.SEARCH_CACHE)


def _category_page(category, page, **filters):
    answer = fetch.fetch_category_products(category, page, _filters(**filters))
    parsed = parsers.parse_list(answer, page, stop_at_no_match=False)
    if parsed is None:
        if page == 1:
            raise fetch.OneSixEightEightNotFound(f"category {category} not found: /1688/categories/list has the ids")
        # the list service answers a page past a category's end the way it answers an unknown category
        parsed = {"results": [], "pagination": {"page": page, "items_per_page": parsers.LIST_PAGE_SIZE,
                                                "total_pages": None, "total_count": None, "has_next": False}}
    return {"category_id": category, "results": parsed["results"], "pagination": parsed["pagination"]}


def _category_products(exclude_ads, language, **params):
    page = cached_call("1688.category_page", params, _category_page, ttl.CATEGORY_PRODUCTS_CACHE)
    return _translate_rows(_without_ads(page, exclude_ads), language)


def category_products(**data):
    return cached_call("1688.category_products", data, _category_products, ttl.CATEGORY_PRODUCTS_CACHE)


# ---- products/filters, products/suggestions, categories/list ---------------------------

def _products_filters(query):
    answer = fetch.fetch_filters(query)
    return {"query": query, **parsers.parse_filters(answer)}


def products_filters(**data):
    return cached_call("1688.products_filters", data, _products_filters, ttl.FILTERS_CACHE)


def _products_suggestions(query):
    suggestions = parsers.parse_suggestions(fetch.fetch_suggestions(query))
    return {"query": query, "count": len(suggestions), "suggestions": suggestions}


def products_suggestions(**data):
    return cached_call("1688.products_suggestions", data, _products_suggestions, ttl.SUGGESTIONS_CACHE)


def _categories_list():
    tree = parsers.parse_categories(fetch.fetch_categories())
    top, second, third = parsers.count_categories(tree)
    return {"categories_count": top + second + third, "top_level_count": top, "second_level_count": second,
            "third_level_count": third, "categories": tree}


def categories_list(**data):
    return cached_call("1688.categories_list", data, _categories_list, ttl.CATEGORIES_CACHE)


# ---- the shared product record ---------------------------------------------------------

def _product_record(product):
    record = parsers.parse_product(fetch.fetch_product_page(product), product)
    if record is None:
        raise fetch.OneSixEightEightUpstreamError(f"product {product}: the page's data could not be read")
    return record


def _record(product):
    return cached_call("1688.product", {"product": product}, _product_record, ttl.PRODUCT_CACHE)


def _description(link):
    return parsers.parse_description(fetch.fetch_description(link))


# ---- products/details ------------------------------------------------------------------

def _translate_product(product, language):
    language = language or CHINESE          # an empty `language=` loads as None: the site's own text
    product["language"] = language
    if language == CHINESE:
        return product
    texts = [product.get("title"), product.get("unit"), product.get("sold_text"), product.get("sold_everywhere_text"),
             _g(product, "shipping", "fee_note")] + list(product.get("labels") or [])
    for attribute in product.get("attributes") or []:
        texts += [attribute.get("name"), attribute.get("value")]
    for variant in product.get("variants") or []:
        texts += [variant.get("name")] + [value.get("name") for value in variant.get("values") or []]
    for service in product.get("services") or []:
        texts += [service.get("name"), service.get("description")]
    texts += [_g(product, "shipping", "delivery_text"), _g(product, "shipping", "ships_from")]
    table = _translations(texts, language)
    for key in ("title", "unit", "sold_text", "sold_everywhere_text"):
        _put(product, key, table)
    product["labels"] = [table.get(label) or label for label in product.get("labels") or []]
    for attribute in product.get("attributes") or []:
        _put(attribute, "name", table)
        _put(attribute, "value", table)
    for variant in product.get("variants") or []:
        _put(variant, "name", table)
        for value in variant.get("values") or []:
            _put(value, "name", table)
    for sku in product.get("skus") or []:
        sku["options"] = [table.get(option) or option for option in sku.get("options") or []]
    for service in product.get("services") or []:
        _put(service, "name", table)
        _put(service, "description", table)
    if isinstance(product.get("shipping"), dict):
        for key in ("delivery_text", "ships_from", "fee_note"):
            _put(product["shipping"], key, table)
    return product


def _g(holder, *path):
    for key in path:
        holder = holder.get(key) if isinstance(holder, dict) else None
    return holder


def _product_details(product, language):
    """Everything the product page carries, with the description the page
    loads from the site's CDN. A description that cannot be read leaves its
    three keys null: the product is returned all the same, and that answer
    is not kept, so the next call asks for the description again."""
    record = copy.deepcopy(_record(product))
    link = record.pop("description_link", None)
    description = {"html": None, "text": None, "images": []}
    failed = False
    if link:
        try:
            description = cached_call("1688.description", {"link": link}, _description, ttl.DESCRIPTION_CACHE)
        except fetch.OneSixEightEightUpstreamError:
            failed = True
    record["description_html"] = description["html"]
    record["description_text"] = description["text"]
    record["description_images"] = description["images"]
    answer = _translate_product(record, language)
    return DontCache(answer) if failed else answer


def product_details(**data):
    return cached_call("1688.product_details", data, _product_details, ttl.PRODUCT_CACHE)


# ---- products/reviews ------------------------------------------------------------------

def _rating_summary(product, login_id):
    return fetch.fetch_rating_summary(product, login_id)


def _review_tab(name, tabs):
    """The site's own tab or tag behind a `filter` value -> (its name, its type, its count)."""
    wanted = refs.REVIEW_FILTERS.get(name.lower(), name)
    if wanted in tabs:
        return (wanted, *tabs[wanted])
    if name.lower() in refs.REVIEW_FILTERS:
        return wanted, "common", 0          # a tab the product has no review under
    tags = [tag for tag, (kind, _count) in tabs.items() if kind != "common"]
    raise fetch.OneSixEightEightBadRequest(
        "filter must be one of " + ", ".join(refs.REVIEW_FILTERS) + (
            ", or one of this product's review tags: " + ", ".join(tags) if tags else "") + ".")


def _reviews_page(product, login_id, page, order, tag_name, tag_type):
    return parsers.parse_reviews(fetch.fetch_reviews(product, login_id, page, order, tag_name, tag_type))


def _product_reviews(product, page, sort, filter):
    login_id, _picture = parsers.seller_of(_record(product))
    summary_raw = cached_call("1688.rating_summary", {"product": product, "login_id": login_id}, _rating_summary,
                              ttl.RATING_SUMMARY_CACHE)
    tabs = parsers.summary_tabs(summary_raw)
    tag_name, tag_type, total = _review_tab(filter or "all", tabs)
    size = parsers.REVIEWS_PAGE_SIZE
    total_pages = min(-(-total // size), schemas.MAX_REVIEW_PAGE)          # the last page the endpoint takes
    reviews = []
    # the review call answers a page past the end the way it answers a failure, so only pages the summary counts are asked for
    if login_id and 1 <= page <= total_pages:
        reviews = cached_call("1688.reviews_page",
                              {"product": product, "login_id": login_id, "page": page,
                               "order": refs.REVIEW_SORTS[sort or "recommended"],
                               "tag_name": tag_name, "tag_type": tag_type}, _reviews_page, ttl.REVIEWS_CACHE)
    return {
        "product_id": product,
        "summary": parsers.parse_rating_summary(summary_raw),
        "results": reviews,
        "pagination": {"page": page, "items_per_page": size, "total_pages": total_pages, "total_count": total},
    }


def product_reviews(**data):
    return cached_call("1688.product_reviews", data, _product_reviews, ttl.REVIEWS_CACHE)


# ---- products/search-by-image, products/similar ----------------------------------------

def _image_id(image):
    return fetch.upload_picture(fetch.picture_base64(image))


def _image_list(answer, page, label):
    parsed = parsers.parse_image_list(answer, page)
    if parsed is None:
        raise fetch.OneSixEightEightUpstreamError(
            f"{label} answered no list (code {parsers.answer_code(answer)}: {str(answer.get('errorMessage'))[:80]})")
    return parsed


def _image_page(image, page, sort):
    image_id = cached_call("1688.image_id", {"image": image}, _image_id, ttl.IMAGE_ID_CACHE)
    answer = fetch.fetch_image_search(image_id, page, refs.IMAGE_SORTS[sort or "relevance"])
    if parsers.answer_code(answer) == fetch.CODE_BAD_IMAGE_ID:
        # the site no longer keeps this id: the picture is sent again
        image_id = cached_call("1688.image_id", {"image": image}, _image_id, ttl.IMAGE_ID_CACHE, refresh=True)
        answer = fetch.fetch_image_search(image_id, page, refs.IMAGE_SORTS[sort or "relevance"])
    parsed = _image_list(answer, page, "the image search")
    return {"image": image, "matched_image": parsed["matched_image"], "suggested_keywords": parsed["suggested_keywords"],
            "results": parsed["results"], "pagination": parsed["pagination"]}


def _search_by_image(exclude_ads, language, **params):
    page = cached_call("1688.image_page", params, _image_page, ttl.IMAGE_SEARCH_CACHE)
    return _translate_rows(_without_ads(page, exclude_ads), language)


def products_search_by_image(**data):
    return cached_call("1688.products_search_by_image", data, _search_by_image, ttl.IMAGE_SEARCH_CACHE)


def _similar_page(product, page):
    _login_id, picture = parsers.seller_of(_record(product))
    if not picture:
        raise fetch.OneSixEightEightNotFound(f"product {product} has no picture to compare by")
    parsed = _image_list(fetch.fetch_similar(picture, page), page, "the similar-products list")
    return {"product_id": product, "matched_image": parsed["matched_image"] or picture,
            "results": [row for row in parsed["results"] if row.get("id") != product], "pagination": parsed["pagination"]}


def _products_similar(exclude_ads, language, **params):
    page = cached_call("1688.similar_page", params, _similar_page, ttl.SIMILAR_CACHE)
    return _translate_rows(_without_ads(page, exclude_ads), language)


def products_similar(**data):
    return cached_call("1688.products_similar", data, _products_similar, ttl.SIMILAR_CACHE)


# ---- suppliers/search ------------------------------------------------------------------

def _supplier_filters(sort, province, city, super_factory=None, min_factory_area=None, certificate=None):
    return fetch.supplier_filters(
        sort_type=refs.SUPPLIER_SORTS[sort or "relevance"], province=province, city=city,
        super_factory=refs.SUPER_FACTORY_TAG if super_factory else None,
        min_factory_area=refs.FACTORY_AREAS.get(str(min_factory_area)) if min_factory_area else None,
        certificate=refs.CERTIFICATES.get(certificate) if certificate else None)


def _company_page(query, page, sort, province, city):
    """One page of the supplier search list (factories and traders)."""
    answer = fetch.fetch_company_search(query, page, _supplier_filters(sort, province, city))
    parsed = parsers.parse_company_list(answer, page, config.ONE_SIX_EIGHT_EIGHT_SUPPLIER_SALES_NUMBERS)
    if parsed is None:
        raise fetch.OneSixEightEightUpstreamError("the supplier search answered no list")
    return {"query": query, "type": "all", "results": parsed["results"], "pagination": parsed["pagination"]}


def _repeats(rows, first_rows):
    """True when a later page holds mostly the suppliers of page 1: the
    list no longer knows the session id and answered its first page again."""
    ids = {row["member_id"] for row in rows if not row["is_ad"]}
    first = {row["member_id"] for row in first_rows if not row["is_ad"]}
    return bool(ids) and len(ids & first) * 2 >= len(ids)


def _factory_page(query, page, **filters):
    """One page of the factory search list, kept with the list's session
    id. A page after the first takes the id, the total and the page count
    of page 1; a page past the count is an empty page."""
    sent = _supplier_filters(**filters)
    show = config.ONE_SIX_EIGHT_EIGHT_SUPPLIER_SALES_NUMBERS
    key = dict(filters, query=query)

    def first_page(refresh=False):
        return cached_call("1688.factory_page", dict(key, page=1), _factory_page, ttl.SUPPLIER_SEARCH_CACHE, refresh=refresh)

    def ask(first):
        session_id = first["session_id"] if first else ""
        answer = fetch.fetch_factory_search(query, page, sent, session_id)
        totals = (first["pagination"]["total_count"], first["pagination"]["total_pages"]) if first else (None, None)
        parsed = parsers.parse_factory_list(answer, page, *totals, show_sales_numbers=show)
        if parsed is None:
            raise fetch.OneSixEightEightUpstreamError(
                f"the factory search answered no list (code {parsers.answer_code(answer)})")
        return parsed, session_id or parsers.factory_session(answer)[0]

    first = first_page() if page > 1 else None
    if first and page > first["pagination"]["total_pages"]:
        return {"query": query, "type": "factories", "results": [], "pagination": dict(first["pagination"], page=page),
                "session_id": first["session_id"]}
    parsed, session_id = ask(first)
    if first and _repeats(parsed["results"], first["results"]):
        first = first_page(refresh=True)
        parsed, session_id = ask(first)
    return {"query": query, "type": "factories", "results": parsed["results"], "pagination": parsed["pagination"],
            "session_id": session_id}


def _suppliers_search(query, type, page, sort, province, city, super_factory, min_factory_area, certificate, exclude_ads):
    if type == "factories":
        found = cached_call("1688.factory_page",
                            {"query": query, "page": page, "sort": sort, "province": province, "city": city,
                             "super_factory": super_factory, "min_factory_area": min_factory_area,
                             "certificate": certificate}, _factory_page, ttl.SUPPLIER_SEARCH_CACHE)
        found = {key: value for key, value in found.items() if key != "session_id"}
    else:
        found = cached_call("1688.company_page",
                            {"query": query, "page": page, "sort": sort, "province": province, "city": city},
                            _company_page, ttl.SUPPLIER_SEARCH_CACHE)
    return _without_ads(found, exclude_ads)


def suppliers_search(**data):
    return cached_call("1688.suppliers_search", data, _suppliers_search, ttl.SUPPLIER_SEARCH_CACHE)


# ---- suppliers/details -----------------------------------------------------------------

_FAILED = object()          # a part of the supplier the site did not answer on any try


def _card_record(supplier):
    """The supplier from its factory card page; when the page is refused on
    every try, from the two services the page itself loads. None when the
    card and the registration know no such supplier."""
    show = config.ONE_SIX_EIGHT_EIGHT_LEGAL_REPRESENTATIVE
    try:
        html = fetch.fetch_supplier_page(supplier)
    except fetch.OneSixEightEightNotFound:
        return None
    except fetch.OneSixEightEightUpstreamError:
        core = fetch.fetch_supplier_core(supplier).get("result")
        registration = fetch.fetch_supplier_registration(supplier).get("result")
        return parsers.parse_supplier(core, registration, supplier, show_legal_representative=show)
    if parsers.supplier_page_data(html) is None:
        raise fetch.OneSixEightEightUpstreamError(f"supplier {supplier}: the page's data could not be read")
    return parsers.parse_supplier_page(html, supplier, show_legal_representative=show)


def _supplier_record(supplier):
    """{"record": the supplier, "complete": every part answered}. The
    factory card and the three modules of the shop page are four calls, sent
    side by side; one that fails on every try costs its own part only, as
    long as another part still names the supplier."""
    def soft(fn):
        return fanout.soft(fn, _FAILED, (fetch.OneSixEightEightUpstreamError,))

    card, header, categories, contact = fanout.on_pool_caller_first(_shop_pool, [
        soft(lambda: _card_record(supplier)),
        soft(lambda: parsers.parse_shop_header(fetch.fetch_shop_module(supplier, fetch.SHOP_HEADER))),
        soft(lambda: parsers.parse_shop_categories(fetch.fetch_shop_module(supplier, fetch.SHOP_CATEGORIES))),
        soft(lambda: parsers.parse_shop_contact(fetch.fetch_shop_module(supplier, fetch.SHOP_CONTACT))),
    ])
    parts = {"card": card, "header": header, "categories": categories, "contact": contact}
    failed = [name for name, part in parts.items() if part is _FAILED]
    card, header, categories, contact = (None if part is _FAILED else part for part in parts.values())
    record = card or parsers.supplier_from_shop(supplier, header, contact)
    if record is None:
        if failed:
            raise fetch.OneSixEightEightUpstreamError(
                f"supplier {supplier}: the site did not answer ({', '.join(failed)})")
        raise fetch.OneSixEightEightNotFound(
            f"supplier {supplier} not found: pass the member id (`supplier.member_id` of a product)")
    return {"record": parsers.with_shop(record, header, categories, contact), "complete": not failed}


def _supplier_ttl(data, result):
    return ttl.SUPPLIER_CACHE if result.get("complete") else ttl.SUPPLIER_PARTIAL_CACHE


def supplier_details(**data):
    return cached_call("1688.supplier", data, _supplier_record, _supplier_ttl)["record"]


# ---- suppliers/products ----------------------------------------------------------------

def _supplier_products_page(supplier, page, sort):
    """One page of the shop's whole product list (100 a page). A member the
    site does not know is a 404 from the list itself."""
    content = fetch.fetch_shop_products(supplier, page, refs.SHOP_PRODUCT_SORTS[sort or "default"])
    parsed = parsers.parse_shop_products(content, page)
    return {"supplier_id": supplier, "results": parsed["results"], "pagination": parsed["pagination"]}


def _supplier_products(language, **params):
    page = cached_call("1688.shop_products_page", params, _supplier_products_page, ttl.SUPPLIER_PRODUCTS_CACHE)
    return _translate_rows(page, language)


def supplier_products(**data):
    return cached_call("1688.supplier_products", data, _supplier_products, ttl.SUPPLIER_PRODUCTS_CACHE)
