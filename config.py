"""Configuration for the 1688 Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT                        port the API listens on (default 8000)
    ONE_SIX_EIGHT_EIGHT_PROXY   a rotating datacenter proxy URL, e.g. http://user:pass@host:port.
                                1688 opens only two product pages to one address, then shows a check
                                page, and turns some addresses away: a proxy that gives every
                                connection a new address keeps every endpoint answering
                                (default: none, requests go out from your own connection)
    CACHE                       0 fetches anew on every call (default 1: an answer is kept in memory for
                                a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

ONE_SIX_EIGHT_EIGHT_PROXY = os.environ.get("ONE_SIX_EIGHT_EIGHT_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
ONE_SIX_EIGHT_EIGHT_COMPANY_PAUSE_S = 1.0
ONE_SIX_EIGHT_EIGHT_COMPANY_PROFILE_REST_S = 360
ONE_SIX_EIGHT_EIGHT_COMPANY_TRIES = 5
ONE_SIX_EIGHT_EIGHT_EXIT = ONE_SIX_EIGHT_EIGHT_PROXY      # the exit every session leaves through: your proxy, or direct
ONE_SIX_EIGHT_EIGHT_FALLBACK_EXIT = None
ONE_SIX_EIGHT_EIGHT_LEGAL_REPRESENTATIVE = True
ONE_SIX_EIGHT_EIGHT_PAGES_PER_EXIT = 1
ONE_SIX_EIGHT_EIGHT_REVIEW_PAUSE_S = 1.0
ONE_SIX_EIGHT_EIGHT_REVIEW_TRIES = 4
ONE_SIX_EIGHT_EIGHT_SUPPLIER_SALES_NUMBERS = True
ONE_SIX_EIGHT_EIGHT_TOKEN_MAX_AGE_S = 2 * 3600
ONE_SIX_EIGHT_EIGHT_TRANSLATE_BATCH = 300
ONE_SIX_EIGHT_EIGHT_VISITOR_REFRESH_INTERVAL_S = 60
ONE_SIX_EIGHT_EIGHT_VISITOR_TRIES = 12
RETRY_BACKOFF = 2
