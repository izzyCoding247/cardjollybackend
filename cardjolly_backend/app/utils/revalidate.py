import os
import requests


def revalidate_nextjs():
    """
    Signals Next.js to drop its cached metadata fetch immediately.

    Called after any admin write that changes fields used in generateMetadata()
    (favicon_url, og_image_url, site_name, meta_title, meta_description, etc.).

    Fire-and-forget — errors are swallowed so the admin response is never
    blocked or failed because of a revalidation signal issue.

    Requires two environment variables:
      NEXTJS_REVALIDATE_URL     — base URL of the Next.js app (e.g. https://cardjolly.com)
      NEXTJS_REVALIDATE_SECRET  — shared secret checked by the Next.js route handler
    """
    url = os.getenv("NEXTJS_REVALIDATE_URL", "").rstrip("/")
    secret = os.getenv("NEXTJS_REVALIDATE_SECRET", "")
    if not url or not secret:
        return
    try:
        requests.post(
            f"{url}/api/revalidate",
            headers={"x-revalidate-secret": secret},
            timeout=3,
        )
    except Exception:
        pass
