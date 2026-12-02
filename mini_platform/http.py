from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx


class RejectCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request) -> bool:
        return False


def provider_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=httpx.Timeout(45, connect=8),
        follow_redirects=False,
        trust_env=False,
        cookies=CookieJar(policy=RejectCookies()),
    )
