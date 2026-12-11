"""Cache TTL per /1688/* endpoint (cache.py, keyed on the validated params).

Several endpoints read one upstream answer: details, reviews and similar
all start from the product page (the seller's login id and the main picture
come from it), so the parsed page is kept once per product and each endpoint
takes its part. A translated answer is kept under its own row, so asking for
a second language costs the translation call only.
"""
from datetime import timedelta

# One row per product id: the parsed product page. Prices and stock move
# during the day; a product page costs an exit address of its own.
PRODUCT_CACHE = timedelta(hours=6)
# The description file changes when the seller edits the listing.
DESCRIPTION_CACHE = timedelta(hours=24)
# Result lists reorder through the day and their sponsored rows change on every call.
SEARCH_CACHE = timedelta(hours=3)
# The filter bar of a keyword: attributes and areas move with the catalog, slowly.
FILTERS_CACHE = timedelta(hours=24)
# Suggestions follow what buyers type: a day is fresh enough.
SUGGESTIONS_CACHE = timedelta(hours=24)
# The category tree: 12,263 categories that change a few times a year.
CATEGORIES_CACHE = timedelta(days=7)
# A category's list reorders like a search does.
CATEGORY_PRODUCTS_CACHE = timedelta(hours=3)
# The review summary gains a review now and then; the pages shift with it.
RATING_SUMMARY_CACHE = timedelta(hours=6)
REVIEWS_CACHE = timedelta(hours=6)
# An uploaded picture's id: the site kept one for under 8 days (an id of
# 2026-12-02 answered "params invalid" on 2026-12-10), so the next pages of
# one search reuse it for an hour and a refused id is uploaded again.
IMAGE_ID_CACHE = timedelta(hours=1)
IMAGE_SEARCH_CACHE = timedelta(hours=3)
SIMILAR_CACHE = timedelta(hours=3)
# A supplier's card and shop page: registration and contacts never move, the scores move weekly.
SUPPLIER_CACHE = timedelta(hours=24)
# The same record when one of its four parts was not answered: kept only
# long enough to spare the site a burst, so the missing part is asked for again.
SUPPLIER_PARTIAL_CACHE = timedelta(minutes=10)
# A shop's product list changes when the shop lists a product; its deal counts move daily.
SUPPLIER_PRODUCTS_CACHE = timedelta(hours=12)
# The supplier lists reorder slowly and their sponsored rows change on every
# call. A factory search's page 1 also holds the session id its later pages need.
SUPPLIER_SEARCH_CACHE = timedelta(hours=6)
# A translation of a text does not change.
TRANSLATION_CACHE = timedelta(days=30)
