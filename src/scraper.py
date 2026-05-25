from __future__ import annotations

import asyncio
import re
from typing import AsyncGenerator, Optional
from urllib.parse import quote

from loguru import logger
from playwright.async_api import Page, TimeoutError as PlaywrightTimeout
from tenacity import (
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from src.browser import BrowserManager
from src.checkpoint import CheckpointManager
from src.config import Settings
from src.extractor import PageExtractor
from src.models import Organization, ParseMode
from src.progress import ProgressManager
from src.utils import RateLimiter, random_delay

# How many times the scroll must find zero new links before we stop
_NO_NEW_LINKS_PATIENCE = 5
# Maximum scroll iterations per search (safety cap)
_MAX_SCROLL_ITERS = 300


class CaptchaDetected(Exception):
    pass


def _build_search_url(city: str, query: Optional[str]) -> str:
    text = f"{query} {city}" if query else city
    return f"https://yandex.ru/maps/?text={quote(text)}&ll=37.617698,55.755864"


async def _is_captcha_page(page: Page) -> bool:
    try:
        # Yandex SmartCaptcha or classic captcha
        indicators = [
            "div[class*='captcha']",
            "div[class*='SmartCaptcha']",
            "form[action*='captcha']",
            "#captcha",
        ]
        for sel in indicators:
            el = await page.query_selector(sel)
            if el:
                return True
        title = await page.title()
        if "captcha" in title.lower() or "робот" in title.lower():
            return True
        return False
    except Exception:
        return False


async def _collect_org_urls(page: Page, max_results: Optional[int]) -> list[str]:
    """
    Scroll the search results list and collect all unique /org/ links.
    Returns deduplicated list of absolute URLs.
    """
    seen: set[str] = set()
    no_new_count = 0

    # Selectors for the scrollable results container
    container_selectors = [
        "[class*='search-list-view'] [class*='scroll__container']",
        "[class*='results'] [class*='scroll']",
        "div[class*='scroll__container']",
        "[class*='list-scroll']",
    ]

    async def _get_new_links() -> set[str]:
        raw: list[str] = await page.evaluate(
            r"""
            () => {
                const links = new Set();
                // Match only main org pages: /org/<slug>/<digits>/  (no sub-pages)
                const reMain = /\/org\/[^/]+\/(\d+)\/?$/;
                document.querySelectorAll('a[href]').forEach(a => {
                    const h = (a.href || '').split('?')[0].split('#')[0];
                    if (reMain.test(h)) {
                        // Normalise: ensure trailing slash
                        links.add(h.endsWith('/') ? h : h + '/');
                    }
                });
                return Array.from(links);
            }
            """
        )
        return set(raw)

    async def _scroll_container() -> None:
        for sel in container_selectors:
            try:
                el = await page.query_selector(sel)
                if el:
                    await page.evaluate(
                        "(el) => { el.scrollTop += 1200; }", el
                    )
                    return
            except Exception:
                continue
        # Fallback: scroll the window / sidebar area
        await page.evaluate(
            """
            () => {
                // Try to find the list container heuristically
                const candidates = document.querySelectorAll('div');
                let best = null;
                let bestH = 0;
                for (const c of candidates) {
                    const s = window.getComputedStyle(c);
                    if (
                        (s.overflowY === 'auto' || s.overflowY === 'scroll') &&
                        c.scrollHeight > c.clientHeight &&
                        c.scrollHeight > bestH
                    ) {
                        best = c;
                        bestH = c.scrollHeight;
                    }
                }
                if (best) best.scrollTop += 1200;
                else window.scrollBy(0, 800);
            }
            """
        )

    for iteration in range(_MAX_SCROLL_ITERS):
        current = await _get_new_links()
        new = current - seen
        seen.update(current)

        if max_results and len(seen) >= max_results:
            break

        if not new:
            no_new_count += 1
            if no_new_count >= _NO_NEW_LINKS_PATIENCE:
                logger.debug(f"No new links for {no_new_count} scrolls — stopping scroll")
                break
        else:
            no_new_count = 0
            logger.debug(f"Scroll {iteration}: {len(new)} new links, total={len(seen)}")

        await _scroll_container()
        await asyncio.sleep(1.5 + (0.5 * (no_new_count / 2)))

        # Check for "end of results" indicators
        end_reached = await page.evaluate(
            """
            () => {
                const texts = ['больше результатов нет', 'ничего не найдено', 'no results'];
                const body = document.body.innerText.toLowerCase();
                return texts.some(t => body.includes(t));
            }
            """
        )
        if end_reached:
            logger.debug("End-of-results indicator found")
            break

    urls = list(seen)
    if max_results:
        urls = urls[:max_results]
    return urls


class YandexMapsScraper:
    def __init__(self, settings: Settings, progress: ProgressManager) -> None:
        self.settings = settings
        self.progress = progress
        self._rate_limiter = RateLimiter(settings.requests_per_minute)
        self._shutdown = False

    async def run(
        self,
        city: str,
        query: Optional[str],
        mode: ParseMode,
        checkpoint: CheckpointManager,
        resume: bool = False,
    ) -> list[Organization]:
        """Full pipeline: collect URLs → extract details → filter → return."""
        results: list[Organization] = []
        all_urls: list[str] = []
        processed_urls: list[str] = []

        # Try to resume from checkpoint
        if resume and checkpoint.matches(city, query, mode.value):
            cp = checkpoint.load()
            if cp:
                all_urls = cp["all_urls"]
                processed_urls = cp["processed_urls"]
                results = [Organization(**r) for r in cp["results"]]
                logger.info(f"Resuming: {len(processed_urls)}/{len(all_urls)} already done")

        async with BrowserManager(self.settings) as bm:
            ctx, page = await bm.new_page()

            try:
                # ── Phase 1: collect search result URLs ──────────────────────
                if not all_urls:
                    self.progress.update_stage("Поиск организаций...")
                    all_urls = await self._search_with_retry(page, city, query)
                    if not all_urls:
                        logger.warning("No organization URLs found")
                        return []
                    self.progress.update_total(len(all_urls))
                    logger.info(f"Found {len(all_urls)} organization URLs")
                else:
                    self.progress.update_total(len(all_urls))
                    # Replay already-processed stats
                    for r in results:
                        self.progress.advance(r.name, r.has_website)

                # ── Phase 2: extract org details ─────────────────────────────
                extractor = PageExtractor(city)
                remaining = [u for u in all_urls if u not in processed_urls]

                for url in remaining:
                    if self._shutdown:
                        logger.info("Graceful shutdown requested")
                        break

                    org = await self._extract_with_retry(page, extractor, url, city)
                    processed_urls.append(url)

                    if org is None:
                        self.progress.advance("(ошибка)", False, is_error=True)
                    else:
                        if org.matches_mode(mode):
                            results.append(org)
                        self.progress.advance(org.name or url, org.has_website)

                    # Save checkpoint periodically
                    if len(processed_urls) % 10 == 0:
                        checkpoint.save(
                            city, query, mode.value, all_urls,
                            processed_urls,
                            [r.__dict__ for r in results],
                        )

            finally:
                await ctx.close()

        # Final checkpoint save
        checkpoint.save(
            city, query, mode.value, all_urls,
            processed_urls,
            [r.__dict__ for r in results],
        )
        return results

    async def _search_with_retry(
        self, page: Page, city: str, query: Optional[str]
    ) -> list[str]:
        url = _build_search_url(city, query)
        logger.info(f"Search URL: {url}")

        for attempt in range(1, self.settings.max_retries + 1):
            try:
                await page.goto(url, wait_until="domcontentloaded")
                await random_delay(2, 4)

                if await _is_captcha_page(page):
                    logger.warning("CAPTCHA detected — waiting 30s (solve manually if not headless)")
                    await asyncio.sleep(30)
                    if await _is_captcha_page(page):
                        raise CaptchaDetected("CAPTCHA not solved")

                # Wait for any org links to appear
                try:
                    await page.wait_for_selector(
                        "a[href*='/org/']", timeout=20_000
                    )
                except PlaywrightTimeout:
                    logger.warning(f"No org links appeared after waiting (attempt {attempt})")
                    if attempt < self.settings.max_retries:
                        await asyncio.sleep(self.settings.retry_delay)
                        continue
                    return []

                return await _collect_org_urls(page, self.settings.results_limit)

            except CaptchaDetected:
                raise
            except Exception as exc:
                logger.warning(f"Search attempt {attempt} failed: {exc}")
                if attempt < self.settings.max_retries:
                    await asyncio.sleep(self.settings.retry_delay * attempt)

        return []

    async def _extract_with_retry(
        self,
        page: Page,
        extractor: PageExtractor,
        url: str,
        city: str,
    ) -> Optional[Organization]:
        await self._rate_limiter.acquire()

        for attempt in range(1, self.settings.max_retries + 1):
            try:
                await page.goto(url, wait_until="domcontentloaded")
                await random_delay(self.settings.min_delay, self.settings.max_delay)

                if await _is_captcha_page(page):
                    logger.warning(f"CAPTCHA on {url}, waiting 30s")
                    await asyncio.sleep(30)
                    if await _is_captcha_page(page):
                        logger.error("CAPTCHA not solved, skipping")
                        return None

                # Wait for meaningful content
                try:
                    await page.wait_for_selector(
                        "h1, [class*='org-name'], [class*='orgcard-header']",
                        timeout=15_000,
                    )
                except PlaywrightTimeout:
                    logger.debug(f"Content timeout for {url}")

                org = await extractor.extract(page, url)
                if org and not org.name:
                    logger.debug(f"Empty name extracted from {url}")
                return org

            except PlaywrightTimeout:
                logger.warning(f"Timeout on {url} (attempt {attempt})")
            except Exception as exc:
                logger.warning(f"Extract error {url} (attempt {attempt}): {exc}")

            if attempt < self.settings.max_retries:
                await asyncio.sleep(self.settings.retry_delay * attempt)

        return None

    def request_shutdown(self) -> None:
        self._shutdown = True
