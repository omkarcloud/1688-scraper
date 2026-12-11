"""Marshmallow request schemas for every /1688/* route.

ONE param per input (never a sibling `url` / `id` pair):

    product    a product id (787646790056) OR any 1688 product link
    supplier   a supplier's member id (b2b-221777946497387d9e) OR a 1688
               link that carries it (the factory card, the mobile shop)
    category   a category id (1044714) OR a 1688 link that carries it
    image      a picture link (search by image)

The list filters are the site's own filter bar (one_six_eight_eight/refs.py
holds the tokens). A value the site would ignore is refused here: a
province outside its area filter, a city not written in Chinese, an
attribute token of the wrong shape, a `max_price` under `min_price`.
"""
from marshmallow import ValidationError, validates_schema

from one_six_eight_eight import parsers, refs
from schema_fields import BaseSchema, ChoiceField, Flag, PageField, PositiveInt, Price, QueryField, RefField, StrippedString
from scraper_utils import pictures
from scraper_utils.schema import max_length

MAX_SUPPLIER_PRODUCT_PAGE = 200    # 100 a page; the largest shop walked to its end held 1,642 products (17 pages)
MAX_FACTORY_PAGE = 200             # 20 a page; the widest factory search counted 3,000 factories (151 pages)
FACTORY_ONLY = ("super_factory", "min_factory_area", "certificate")
MAX_REVIEW_PAGE = 500              # 10 a page; a page past the last one answers no rows
MAX_TAG_LENGTH = 30


class ProductRefField(RefField):
    resolver = staticmethod(refs.resolve_product)


class SupplierRefField(RefField):
    resolver = staticmethod(refs.resolve_supplier)


class CategoryRefField(RefField):
    resolver = staticmethod(refs.resolve_category)


class ImageRefField(RefField):
    resolver = staticmethod(pictures.resolve_link)


def _language():
    return ChoiceField(list(refs.LANGUAGES), load_default=refs.DEFAULT_LANGUAGE, metadata={
        "description": "language of the titles and attribute texts: zh (the site's own, default) or one the site's own "
                       "translation offers: " + ", ".join(refs.LANGUAGES[1:])})


class _ListFilters(BaseSchema):
    """The filters and the sort of the site's list (search and category)."""
    page = PageField(max_page=parsers.MAX_LIST_PAGE, metadata={
        "description": "page number, 60 products a page; 34 is the last page the site serves (2,000 products)"})
    sort = ChoiceField(list(refs.SORTS), load_default="relevance", metadata={
        "description": "relevance (default), sales, price_asc or price_desc"})
    min_price = Price(metadata={"description": "lowest price, in CNY"})
    max_price = Price(metadata={"description": "highest price, in CNY"})
    min_order = PositiveInt(max_value=100000000, metadata={
        "description": "the quantity you want to buy: products whose minimum order is at most this"})
    province = RefField(resolver=refs.resolve_provinces, required=False, load_default=None, metadata={
        "description": "supplier's province, in Chinese (广东) or English (guangdong); several separated by commas"})
    city = RefField(resolver=refs.resolve_city, required=False, load_default=None, metadata={
        "description": "supplier's city, in Chinese (广州, 义乌市); /1688/products/filters lists the cities"})
    merchant_type = ChoiceField(list(refs.MERCHANT_TYPES), metadata={
        "description": "super_factory, source_flagship or power_merchant"})
    business_type = ChoiceField(list(refs.BUSINESS_TYPES), metadata={"description": "manufacturer or wholesaler"})
    free_shipping = Flag(metadata={"description": "true = only products with free shipping"})
    dropshipping = Flag(metadata={"description": "true = only products sold one piece at a time for dropshipping"})
    ships_in_48h = Flag(metadata={"description": "true = only products that ship within 48 hours"})
    new_arrivals = Flag(metadata={"description": "true = only new products"})
    one_per_supplier = Flag(metadata={"description": "true = at most one product of each supplier"})
    attributes = RefField(resolver=refs.resolve_attributes, required=False, load_default=None, metadata={
        "description": "attribute tokens from /1688/products/filters, separated by commas (10027621:109098)"})
    exclude_ads = Flag(metadata={
        "description": "true = leave the sponsored products out (a page then holds fewer than 60 rows)"})
    language = _language()

    @validates_schema
    def _price_range(self, data, **kwargs):
        low, high = data.get("min_price"), data.get("max_price")
        if low is not None and high is not None and high < low:
            raise ValidationError("Must not be under min_price.", "max_price")


class ProductsSearchSchema(_ListFilters):
    query = QueryField(max_length=100, metadata={"description": "what to search for, in any language"})


class CategoryProductsSchema(_ListFilters):
    category = CategoryRefField(metadata={
        "description": "category id from /1688/categories/list (1044714), or a 1688 link with postCategoryId="})


class QuerySchema(BaseSchema):
    query = QueryField(max_length=100, metadata={"description": "search text, in any language"})


class ProductSchema(BaseSchema):
    product = ProductRefField(metadata={
        "description": "product id (787646790056), or a 1688 product link (https://detail.1688.com/offer/787646790056.html)"})
    language = _language()


class ProductReviewsSchema(BaseSchema):
    product = ProductRefField(metadata={
        "description": "product id (787646790056), or a 1688 product link"})
    page = PageField(max_page=MAX_REVIEW_PAGE, metadata={"description": "page number, 10 reviews a page"})
    sort = ChoiceField(list(refs.REVIEW_SORTS), load_default="recommended", metadata={
        "description": "recommended (default) or newest"})
    filter = StrippedString(load_default="all", validate=max_length(MAX_TAG_LENGTH), metadata={
        "description": "all (default), with_photos, positive, neutral, negative, or one of the product's review tags "
                       "(`summary.tags[].name` of this endpoint's answer)"})


class SearchByImageSchema(BaseSchema):
    image = ImageRefField(metadata={"description": "link of the picture to search by (JPEG, PNG or WebP)"})
    page = PageField(max_page=parsers.MAX_IMAGE_PAGE, metadata={
        "description": "page number, 60 products a page; 12 is the last page the site serves"})
    sort = ChoiceField(list(refs.IMAGE_SORTS), load_default="relevance", metadata={
        "description": "relevance (default), sales or price_asc"})
    exclude_ads = Flag(metadata={"description": "true = leave the sponsored products out"})
    language = _language()


class SimilarProductsSchema(BaseSchema):
    product = ProductRefField(metadata={
        "description": "product id (787646790056), or a 1688 product link"})
    page = PageField(max_page=parsers.MAX_IMAGE_PAGE, metadata={
        "description": "page number, 60 products a page; 12 is the last page the site serves"})
    exclude_ads = Flag(metadata={"description": "true = leave the sponsored products out"})
    language = _language()


class CategoriesListSchema(BaseSchema):
    """/1688/categories/list takes no params."""


class SupplierSchema(BaseSchema):
    supplier = SupplierRefField(metadata={
        "description": "supplier's member id (b2b-221777946497387d9e; `supplier.member_id` of a product), or a 1688 link "
                       "that carries it (https://sale.1688.com/factory/card.html?memberId=…)"})


class SupplierProductsSchema(BaseSchema):
    supplier = SupplierRefField(metadata={
        "description": "supplier's member id (b2b-221777946497387d9e), or a 1688 link that carries it"})
    page = PageField(max_page=MAX_SUPPLIER_PRODUCT_PAGE, metadata={
        "description": "page number, 100 products a page: the shop's whole list, to its end"})
    sort = ChoiceField(list(refs.SHOP_PRODUCT_SORTS), load_default="default", metadata={
        "description": "default (the shop's own order), newest, sales, price_asc or price_desc"})
    language = _language()


class SuppliersSearchSchema(BaseSchema):
    query = RefField(resolver=refs.resolve_supplier_query, metadata={
        "description": "what the supplier makes or sells, or a company name, in Chinese or Latin text (手机壳, yoga mat)"})
    type = ChoiceField(list(refs.SUPPLIER_TYPES), load_default="all", metadata={
        "description": "all (default): factories and traders, 60 suppliers a search at most; factories: factories only, "
                       "every page, with the three factory filters"})
    page = PageField(max_page=MAX_FACTORY_PAGE, metadata={
        "description": "page number, 20 suppliers a page; type=all serves pages 1 to 3"})
    sort = ChoiceField(list(refs.SUPPLIER_SORTS), load_default="relevance", metadata={
        "description": "relevance (default); with type=all also repeat_rate (the share of buyers who order again), "
                       "response_rate or orders (orders of the last 90 days), highest first"})
    province = RefField(resolver=refs.resolve_provinces, required=False, load_default=None, metadata={
        "description": "supplier's province, in Chinese (广东) or English (guangdong); several separated by commas"})
    city = RefField(resolver=refs.resolve_city, required=False, load_default=None, metadata={
        "description": "supplier's city, in Chinese (深圳, 金华)"})
    super_factory = Flag(metadata={"description": "type=factories only: true = only the site's Super Factories"})
    min_factory_area = ChoiceField(list(refs.FACTORY_AREAS), metadata={
        "description": "type=factories only: smallest factory floor area in m²: " + ", ".join(refs.FACTORY_AREAS)})
    certificate = ChoiceField(list(refs.CERTIFICATES), metadata={
        "description": "type=factories only: a certificate the factory holds: " + ", ".join(refs.CERTIFICATES)})
    exclude_ads = Flag(metadata={"description": "true = leave the sponsored suppliers out"})

    @validates_schema
    def _by_type(self, data, **kwargs):
        if data.get("type") == "factories":
            if (data.get("sort") or "relevance") != "relevance":          # an empty `sort=` loads as None
                raise ValidationError("Works with type=all only: the factory list has no such order.", "sort")
            return
        if data.get("page", 1) > parsers.MAX_COMPANY_PAGE:
            raise ValidationError(f"type=all serves pages 1 to {parsers.MAX_COMPANY_PAGE}; type=factories has every page.",
                                  "page")
        for name in FACTORY_ONLY:
            if data.get(name) not in (None, False):
                raise ValidationError("Works with type=factories only.", name)
