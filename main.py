"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from one_six_eight_eight import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # A full product: price tiers, every variant with its stock, sold count, weights, shipping, photos and supplier
    save("products_details.json", run(schemas.ProductSchema, api.product_details, product='657263996656'))

    # 1688's own search suggestions for 项链 (necklace), best first
    save("products_suggestions.json", run(schemas.QuerySchema, api.products_suggestions, query='项链'))

    # 60 products for "necklace": title, price, price tiers, sold count, supplier and location
    save("products_search.json", run(schemas.ProductsSearchSchema, api.products_search, query='necklace'))
