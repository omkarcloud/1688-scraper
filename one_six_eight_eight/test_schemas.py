"""Offline tests for the /1688/* request schemas.

    python -m pytest one_six_eight_eight/test_schemas.py -q
"""
import os
import sys

import pytest
from marshmallow import ValidationError

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from one_six_eight_eight import schemas  # noqa: E402

PRODUCT = "787646790056"
SUPPLIER = "b2b-221777946497387d9e"


def errors(schema, data):
    with pytest.raises(ValidationError) as error:
        schema().load(data)
    return error.value.messages


def test_search_defaults():
    loaded = schemas.ProductsSearchSchema().load({"query": " wireless  earbuds "})
    assert loaded == {
        "query": "wireless earbuds", "page": 1, "sort": "relevance", "min_price": None, "max_price": None,
        "min_order": None, "province": None, "city": None, "merchant_type": None, "business_type": None,
        "free_shipping": None, "dropshipping": None, "ships_in_48h": None, "new_arrivals": None,
        "one_per_supplier": None, "attributes": None, "exclude_ads": None, "language": "zh"}


def test_search_accepts_every_filter():
    loaded = schemas.ProductsSearchSchema().load({
        "query": "手机壳", "page": "34", "sort": "Price_Asc", "min_price": "5", "max_price": "8.5", "min_order": "2",
        "province": "Guangdong,浙江", "city": "深圳", "merchant_type": "super_factory", "business_type": "manufacturer",
        "free_shipping": "true", "dropshipping": "1", "ships_in_48h": "yes", "new_arrivals": "false",
        "one_per_supplier": "true", "attributes": "10027621:109098, 10027633:11175202", "exclude_ads": "true",
        "language": "EN"})
    assert loaded["page"] == 34 and loaded["sort"] == "price_asc"
    assert loaded["min_price"] == 5 and loaded["max_price"] == 8.5 and loaded["min_order"] == 2
    assert loaded["province"] == "广东,浙江" and loaded["city"] == "深圳"
    assert loaded["free_shipping"] is True and loaded["dropshipping"] is True and loaded["new_arrivals"] is False
    assert loaded["attributes"] == "10027621:109098;10027633:11175202"
    assert loaded["exclude_ads"] is True and loaded["language"] == "en"


@pytest.mark.parametrize("data,field", [
    ({}, "query"),
    ({"query": ""}, "query"),
    ({"query": "x" * 101}, "query"),
    ({"query": "x", "page": "35"}, "page"),
    ({"query": "x", "page": "0"}, "page"),
    ({"query": "x", "sort": "newest"}, "sort"),
    ({"query": "x", "min_price": "-1"}, "min_price"),
    ({"query": "x", "min_price": "10", "max_price": "5"}, "max_price"),
    ({"query": "x", "min_order": "0"}, "min_order"),
    ({"query": "x", "province": "Atlantis"}, "province"),
    ({"query": "x", "city": "Shenzhen"}, "city"),
    ({"query": "x", "merchant_type": "factory"}, "merchant_type"),
    ({"query": "x", "business_type": "agent"}, "business_type"),
    ({"query": "x", "free_shipping": "maybe"}, "free_shipping"),
    ({"query": "x", "attributes": "abc"}, "attributes"),
    ({"query": "x", "language": "xx"}, "language"),
    ({"query": "x", "keyword": "y"}, "keyword"),
])
def test_search_rejects(data, field):
    assert field in errors(schemas.ProductsSearchSchema, data)


def test_error_messages_name_the_choices():
    assert "relevance, sales, price_asc, price_desc" in errors(schemas.ProductsSearchSchema, {"query": "x", "sort": "y"})["sort"][0]
    assert "guangdong" in errors(schemas.ProductsSearchSchema, {"query": "x", "province": "y"})["province"][0]
    assert "Chinese" in errors(schemas.ProductsSearchSchema, {"query": "x", "city": "y"})["city"][0]
    assert "/1688/products/filters" in errors(schemas.ProductsSearchSchema, {"query": "x", "attributes": "y"})["attributes"][0]


def test_category_products():
    loaded = schemas.CategoryProductsSchema().load({"category": "1044714", "sort": "sales", "page": "2"})
    assert loaded["category"] == "1044714" and loaded["sort"] == "sales" and loaded["page"] == 2
    link = schemas.CategoryProductsSchema().load({"category": "https://s.1688.com/selloffer/offer_search.htm?postCategoryId=18"})
    assert link["category"] == "18"
    assert "query" not in loaded
    assert "category" in errors(schemas.CategoryProductsSchema, {})
    assert "category" in errors(schemas.CategoryProductsSchema, {"category": "yoga"})
    assert "query" in errors(schemas.CategoryProductsSchema, {"category": "18", "query": "yoga"})


def test_query_schema():
    assert schemas.QuerySchema().load({"query": "瑜伽"}) == {"query": "瑜伽"}
    assert "query" in errors(schemas.QuerySchema, {})
    assert "page" in errors(schemas.QuerySchema, {"query": "x", "page": "2"})


@pytest.mark.parametrize("value", [PRODUCT, f"https://detail.1688.com/offer/{PRODUCT}.html?spm=a",
                                   f"m.1688.com/offer/{PRODUCT}.html"])
def test_product_schema_accepts_id_and_link(value):
    assert schemas.ProductSchema().load({"product": value}) == {"product": PRODUCT, "language": "zh"}


@pytest.mark.parametrize("value", ["", "abc", "123", "https://www.taobao.com/item/787646790056.html"])
def test_product_schema_rejects(value):
    messages = errors(schemas.ProductSchema, {"product": value})
    assert "product" in messages


def test_product_schema_rejects_sibling_params():
    assert "url" in errors(schemas.ProductSchema, {"product": PRODUCT, "url": "https://detail.1688.com/"})


def test_reviews_schema():
    assert schemas.ProductReviewsSchema().load({"product": PRODUCT}) == \
        {"product": PRODUCT, "page": 1, "sort": "recommended", "filter": "all"}
    loaded = schemas.ProductReviewsSchema().load({"product": PRODUCT, "page": "3", "sort": "newest", "filter": "质量不错"})
    assert loaded == {"product": PRODUCT, "page": 3, "sort": "newest", "filter": "质量不错"}
    assert "sort" in errors(schemas.ProductReviewsSchema, {"product": PRODUCT, "sort": "oldest"})
    assert "page" in errors(schemas.ProductReviewsSchema, {"product": PRODUCT, "page": "501"})
    assert "filter" in errors(schemas.ProductReviewsSchema, {"product": PRODUCT, "filter": "x" * 31})


def test_search_by_image_schema():
    loaded = schemas.SearchByImageSchema().load({"image": "https://cbu01.alicdn.com/img/ibank/a.jpg"})
    assert loaded == {"image": "https://cbu01.alicdn.com/img/ibank/a.jpg", "page": 1, "sort": "relevance",
                      "exclude_ads": None, "language": "zh"}
    assert schemas.SearchByImageSchema().load({"image": "example.com/a.jpg", "sort": "price_asc"})["image"] == \
        "https://example.com/a.jpg"
    assert "image" in errors(schemas.SearchByImageSchema, {})
    assert "image" in errors(schemas.SearchByImageSchema, {"image": "not a link"})
    assert "sort" in errors(schemas.SearchByImageSchema, {"image": "https://example.com/a.jpg", "sort": "price_desc"})
    assert "page" in errors(schemas.SearchByImageSchema, {"image": "https://example.com/a.jpg", "page": "13"})


def test_similar_schema():
    assert schemas.SimilarProductsSchema().load({"product": PRODUCT, "page": "12"}) == \
        {"product": PRODUCT, "page": 12, "exclude_ads": None, "language": "zh"}
    assert "page" in errors(schemas.SimilarProductsSchema, {"product": PRODUCT, "page": "13"})
    assert "sort" in errors(schemas.SimilarProductsSchema, {"product": PRODUCT, "sort": "sales"})


def test_categories_list_takes_no_params():
    assert schemas.CategoriesListSchema().load({}) == {}
    assert "language" in errors(schemas.CategoriesListSchema, {"language": "en"})


@pytest.mark.parametrize("value", [SUPPLIER, f"https://sale.1688.com/factory/card.html?memberId={SUPPLIER}",
                                   f"https://m.1688.com/winport/{SUPPLIER}.html"])
def test_supplier_schema_accepts_id_and_link(value):
    assert schemas.SupplierSchema().load({"supplier": value}) == {"supplier": SUPPLIER}


def test_supplier_schema_rejects():
    assert "supplier" in errors(schemas.SupplierSchema, {})
    message = errors(schemas.SupplierSchema, {"supplier": "https://shengdecn.1688.com/"})["supplier"][0]
    assert "member id" in message
    assert "supplier" in errors(schemas.SupplierSchema, {"supplier": "兴创五金塑胶"})


def test_supplier_products_schema():
    assert schemas.SupplierProductsSchema().load({"supplier": "shengdecn", "page": "2"}) == \
        {"supplier": "shengdecn", "page": 2, "sort": "default", "language": "zh"}
    loaded = schemas.SupplierProductsSchema().load({"supplier": "shengdecn", "sort": "Price_Desc", "page": "200"})
    assert loaded["sort"] == "price_desc" and loaded["page"] == 200
    assert "page" in errors(schemas.SupplierProductsSchema, {"supplier": "shengdecn", "page": "201"})
    assert "sort" in errors(schemas.SupplierProductsSchema, {"supplier": "shengdecn", "sort": "cheapest"})


def test_suppliers_search_schema():
    assert schemas.SuppliersSearchSchema().load({"query": " 手机壳 "}) == {
        "query": "手机壳", "type": "all", "page": 1, "sort": "relevance", "province": None, "city": None,
        "super_factory": None, "min_factory_area": None, "certificate": None, "exclude_ads": None}
    loaded = schemas.SuppliersSearchSchema().load({
        "query": "yoga mat", "type": "factories", "page": "59", "sort": "relevance", "province": "guangdong,浙江",
        "city": "深圳", "super_factory": "true", "min_factory_area": "10000", "certificate": "ISO9001", "exclude_ads": "1"})
    assert loaded == {"query": "yoga mat", "type": "factories", "page": 59, "sort": "relevance", "province": "广东,浙江",
                      "city": "深圳", "super_factory": True, "min_factory_area": "10000", "certificate": "iso9001",
                      "exclude_ads": True}
    assert schemas.SuppliersSearchSchema().load({"query": "x", "page": "3", "super_factory": "false"})["page"] == 3
    for sort in ("repeat_rate", "response_rate", "orders"):
        assert schemas.SuppliersSearchSchema().load({"query": "x", "sort": sort})["sort"] == sort
    # an empty `sort=` is no sort asked for: the factory list takes it
    assert schemas.SuppliersSearchSchema().load({"query": "x", "type": "factories", "sort": ""})["sort"] is None


def test_suppliers_search_schema_rejects():
    schema = schemas.SuppliersSearchSchema
    assert "query" in errors(schema, {})
    assert "Chinese or Latin" in errors(schema, {"query": "휴대폰 케이스"})["query"][0]
    assert "type" in errors(schema, {"query": "x", "type": "traders"})
    assert "sort" in errors(schema, {"query": "x", "sort": "sales"})
    assert "type=all" in errors(schema, {"query": "x", "type": "factories", "sort": "repeat_rate"})["sort"][0]
    assert "city" in errors(schema, {"query": "x", "city": "Shenzhen"})
    assert "province" in errors(schema, {"query": "x", "province": "atlantis"})
    assert "type=factories" in errors(schema, {"query": "x", "page": "4"})["page"][0]
    assert "page" in errors(schema, {"query": "x", "type": "factories", "page": "201"})
    for name, value in (("super_factory", "true"), ("min_factory_area", "5000"), ("certificate", "ce")):
        assert "type=factories" in errors(schema, {"query": "x", name: value})[name][0]
    assert "min_factory_area" in errors(schema, {"query": "x", "type": "factories", "min_factory_area": "1234"})
    assert "certificate" in errors(schema, {"query": "x", "type": "factories", "certificate": "iso1"})
    assert "exclude" in str(errors(schema, {"query": "x", "exclude": "true"}))


def test_every_field_has_a_description():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name} has no description"
