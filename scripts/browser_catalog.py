"""Read the public catalogue in a fresh browser on the scheduled runner."""
import shutil
import time
from urllib.error import HTTPError
from urllib.parse import urlsplit

from playwright.sync_api import Error, sync_playwright


class CatalogBrowser:
    def __init__(self, fallback):
        self.fallback = fallback
        self.last = 0

    def __enter__(self):
        self.engine = sync_playwright().start()
        self.browser = self.engine.chromium.launch(
            executable_path=shutil.which("google-chrome"), headless=True, chromium_sandbox=True)
        self.page = self.browser.new_page(service_workers="block")
        # No media downloads or third-party frames are needed to read the public HTML.
        self.page.route("**/*", self.route)
        return self

    @staticmethod
    def route(route):
        req = route.request
        parts = urlsplit(req.url)
        if req.resource_type == "document" and parts.scheme == "https" and parts.hostname in (
                "kinogo.online", "www.kinogo.online"):
            route.continue_()
        else:
            route.abort()

    def __call__(self, url):
        if urlsplit(url).hostname not in ("kinogo.online", "www.kinogo.online"):
            return self.fallback(url, tries=1)
        time.sleep(max(0, self.last + 1 - time.monotonic()))
        self.last = time.monotonic()
        try:
            response = self.page.goto(url, wait_until="domcontentloaded", timeout=15000)
            if not response:
                raise RuntimeError("Нет ответа")
            if not response.ok:
                raise HTTPError(url, response.status, response.status_text, {}, None)
            return self.page.content()
        except Error as exc:
            raise RuntimeError("Страница каталога недоступна") from exc

    def __exit__(self, *exc):
        self.browser.close()
        self.engine.stop()
