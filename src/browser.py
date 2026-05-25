from __future__ import annotations

import random
from typing import Optional

from loguru import logger
from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    async_playwright,
)

from src.config import Settings

# Realistic desktop user agents (2024-era browsers)
USER_AGENTS: list[str] = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:124.0) Gecko/20100101 Firefox/124.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:125.0) Gecko/20100101 Firefox/125.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]

VIEWPORTS = [
    {"width": 1920, "height": 1080},
    {"width": 1680, "height": 1050},
    {"width": 1440, "height": 900},
    {"width": 1366, "height": 768},
    {"width": 1536, "height": 864},
]

# JS to remove webdriver fingerprints
STEALTH_SCRIPT = """
() => {
    // Remove webdriver property
    Object.defineProperty(navigator, 'webdriver', {
        get: () => undefined,
        configurable: true,
    });

    // Fake plugins
    Object.defineProperty(navigator, 'plugins', {
        get: () => {
            const arr = [1, 2, 3, 4, 5];
            arr.__proto__ = PluginArray.prototype;
            return arr;
        },
    });

    // Fake languages
    Object.defineProperty(navigator, 'languages', {
        get: () => ['ru-RU', 'ru', 'en-US', 'en'],
    });

    // Chrome object
    if (!window.chrome) {
        Object.defineProperty(window, 'chrome', {
            value: {runtime: {}, loadTimes: () => {}, csi: () => {}, app: {}},
            configurable: true,
        });
    }

    // Permissions override
    const originalQuery = window.navigator.permissions?.query;
    if (originalQuery) {
        window.navigator.permissions.query = (parameters) =>
            parameters.name === 'notifications'
                ? Promise.resolve({state: Notification.permission})
                : originalQuery(parameters);
    }

    // Remove automation-related props
    delete window.__playwright;
    delete window.__pwInitScripts;
}
"""


class BrowserManager:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None

    async def __aenter__(self) -> "BrowserManager":
        await self.start()
        return self

    async def __aexit__(self, *_) -> None:
        await self.stop()

    async def start(self) -> None:
        self._playwright = await async_playwright().start()
        launch_opts: dict = {
            "headless": self.settings.headless,
            "args": [
                "--disable-blink-features=AutomationControlled",
                "--disable-dev-shm-usage",
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-infobars",
                "--window-position=0,0",
                "--ignore-certificate-errors",
                "--ignore-certificate-errors-spki-list",
                "--disable-extensions",
                "--disable-gpu",
                "--disable-web-security",
                "--allow-running-insecure-content",
            ],
        }
        if self.settings.browser_type == "firefox":
            launch_opts.pop("args", None)  # Firefox doesn't use the same args
            launch_opts["firefox_user_prefs"] = {
                "dom.webdriver.enabled": False,
                "useAutomationExtension": False,
            }

        browser_launcher = getattr(self._playwright, self.settings.browser_type)
        self._browser = await browser_launcher.launch(**launch_opts)
        logger.debug(f"Browser started: {self.settings.browser_type}, headless={self.settings.headless}")

    async def stop(self) -> None:
        if self._browser:
            await self._browser.close()
        if self._playwright:
            await self._playwright.stop()
        logger.debug("Browser stopped")

    async def new_context(self) -> BrowserContext:
        ua = random.choice(USER_AGENTS)
        viewport = random.choice(VIEWPORTS)

        context_opts: dict = {
            "user_agent": ua,
            "viewport": viewport,
            "locale": "ru-RU",
            "timezone_id": "Europe/Moscow",
            "accept_downloads": False,
            "ignore_https_errors": True,
            "java_script_enabled": True,
            "extra_http_headers": {
                "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
                "DNT": "1",
            },
        }

        if self.settings.proxy:
            context_opts["proxy"] = {"server": self.settings.proxy}

        context = await self._browser.new_context(**context_opts)
        await context.add_init_script(STEALTH_SCRIPT)
        logger.debug(f"Context created: UA={ua[:60]}…, viewport={viewport}")
        return context

    async def new_page(self, context: Optional[BrowserContext] = None) -> tuple[BrowserContext, Page]:
        ctx = context or await self.new_context()
        page = await ctx.new_page()
        page.set_default_timeout(self.settings.page_timeout)
        page.set_default_navigation_timeout(self.settings.nav_timeout)
        return ctx, page
