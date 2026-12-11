# 🚀 1688 Scraper

1688 Scraper is a **free and open-source** scraper that gets you **unlimited** detailed 1688 data for free.

## ✨ What Can I Get?

- 🛒 **2,000 products per search, in 14 languages** — price tiers, every variant with its exact stock, sold count, weights, shipping and the supplier behind it
- 🏭 **1M+ suppliers & factories** — registration, address & map point, staff, factory area, certificates, exact 90-day sales and the contact card
- 📸 **700 look-alikes per photo** — search by any picture, or find the same product from other factories
- 🗂️ **All 12,263 categories & every review** — the full category tree, plus reviews with photos, stars and the variant bought

## 🛒 Example: A Full 1688 Product

```json
{
  "id": "657263996656",
  "title": "Double ring heart 2021 new minimalist necklace women's clavicle chain unique design trendy instagram style jewelry gift",
  "link": "https://detail.1688.com/offer/657263996656.html",
  "category_id": "1037275",
  "price": 0.55,
  "currency": "CNY",
  "min_order_quantity": 1,
  "sold_count": 211633,
  "stock": 1166815,
  "images": ["https://cbu01.alicdn.com/img/ibank/O1CN019GviBC20nVBpQyohL_!!2204814786894-0-cib.jpg"],
  "attributes": [{ "name": "Material", "value": "Alloy" }, { "name": "Origin", "value": "Yiwu" }],
  "skus": [
    { "id": "4748946893787", "options": ["M1337 [double heart necklace gold]"], "price": 0.55, "stock": 527353 },
    { "id": "4748946893788", "options": ["M1338 [double heart necklace silver]"], "price": 0.55, "stock": 639462 }
  ],
  "package": { "weight_g": 200 },
  "shipping": { "ships_from": "Jinhua city, zhejiang province", "delivery_text": "Commitment to ship within 48 hours", "ships_within_days": 2, "fee": 1.8 },
  "services": [{ "name": "7-day no-questions-asked return policy" }, { "name": "Late delivery will be compensated" }],
  "is_dropshipping": true,
  "supplier": {
    "member_id": "b2b-220481478689415d6d",
    "name": "义乌市顺彩饰品有限公司",
    "kind": "factory",
    "service_score": 4.5,
    "repeat_buyer_rate_3m": 63.75,
    "is_source_factory": true
  },
  "language": "en"
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free 1688 Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/1688-scraper
cd 1688-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

1688 opens only two product pages to one address, then shows a check page, and it turns some addresses away. Set `ONE_SIX_EIGHT_EIGHT_PROXY=http://user:pass@host:port` to a rotating datacenter proxy and every endpoint keeps answering.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/products/details?product=657263996656"
```

```json
{
  "id": "657263996656",
  "title": "双环心形2021新简约项链女锁骨链女小众设计感网红ins风饰品礼物",
  "link": "https://detail.1688.com/offer/657263996656.html",
  "price": 0.55,
  "currency": "CNY",
  "unit": "条",
  "min_order_quantity": 1,
  "sold_count": 211658,
  "sold_text": "已售 10万+ 条",
  "stock": 1166790,
  "skus": [
    { "id": "4748946893787", "options": ["M1337【双心项链金色】"], "price": 0.55, "stock": 527352 },
    { "id": "4748946893788", "options": ["M1338【双心项链银色】"], "price": 0.55, "stock": 639438 }
  ],
  "shipping": { "ships_from": "浙江省金华市", "delivery_text": "承诺48小时发货", "ships_within_days": 2, "fee": 1.8 },
  "supplier": { "member_id": "b2b-220481478689415d6d", "name": "义乌市顺彩饰品有限公司", "kind": "factory", "service_score": 4.5, "repeat_buyer_rate_3m": 63.75 },
  "language": "zh"
}
```

Add `&language=en` and every text comes back in English: 13 languages are one parameter away.

All 12 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

12 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Product Details | `/products/details` | The whole product in one call: price tiers, stock per variant, supplier |
| Search Suggestions | `/products/suggestions` | What 1688's own search box suggests for any word |
| Search Products / by Image | `/products/search`, `/products/search-by-image` | 2,000 products per keyword, or 700 look-alikes per photo |
| Product Reviews / Similar Products | `/products/reviews`, `/products/similar` | Every review with photos, and the same product from other factories |
| Search Suppliers | `/suppliers/search` | Factories and traders with 90-day sales, ratings and top products |
| Supplier Details / Products | `/suppliers/details`, `/suppliers/products` | A full company profile and every product it sells |
| Categories / Category Products | `/categories/list`, `/categories/products` | All 12,263 categories and the products of each |
| Product Filters | `/products/filters` | Attribute tokens, provinces, cities and price bands for any search |

## 🔍 Exploring Parameters

The same API is published on RapidAPI, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Subscribe to the free plan](https://rapidapi.com/OmkarCloud/api/best-1688-scraper-free-1000-calls/pricing) — 1,000 calls/month, no credit card.
2. [Try the endpoints in the playground](https://rapidapi.com/OmkarCloud/api/best-1688-scraper-free-1000-calls/playground) — every param is pre-filled, so you see real data in one click.
3. Copy the generated code and replace `https://best-1688-scraper-free-1000-calls.p.rapidapi.com` with `http://localhost:8000`. It will now run against your local API.

```python
import requests

# generated by the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/products/details",
    params={"product": "657263996656"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about 1688 Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/1688-scraper-github-whatsapp)

[![Ask Us by Email about 1688 Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%201688%20Scraper%20API&body=I%20need%20help%20using%20the%201688%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/1688-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/1688-scraper)
