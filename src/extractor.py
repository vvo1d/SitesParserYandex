from __future__ import annotations

import re
from typing import Optional
from urllib.parse import unquote

from loguru import logger
from playwright.async_api import Page

from src.models import Organization
from src.utils import clean_text, extract_emails, is_social_media, is_valid_website


# ─── Helpers ─────────────────────────────────────────────────────────────────

async def _text(page: Page, *selectors: str) -> str:
    """Return inner text of the first matching selector."""
    for sel in selectors:
        try:
            el = await page.query_selector(sel)
            if el:
                t = await el.inner_text()
                t = clean_text(t)
                if t:
                    return t
        except Exception:
            continue
    return ""


async def _attr(page: Page, selector: str, attribute: str) -> str:
    try:
        el = await page.query_selector(selector)
        if el:
            v = await el.get_attribute(attribute)
            return v.strip() if v else ""
    except Exception:
        pass
    return ""


async def _all_text(page: Page, selector: str) -> list[str]:
    try:
        els = await page.query_selector_all(selector)
        results = []
        for el in els:
            t = clean_text(await el.inner_text())
            if t:
                results.append(t)
        return results
    except Exception:
        return []


async def _all_attr(page: Page, selector: str, attribute: str) -> list[str]:
    try:
        els = await page.query_selector_all(selector)
        results = []
        for el in els:
            v = await el.get_attribute(attribute)
            if v and v.strip():
                results.append(v.strip())
        return results
    except Exception:
        return []


# ─── Field extractors ────────────────────────────────────────────────────────

async def _extract_name(page: Page) -> str:
    return await _text(
        page,
        "h1.orgpage-header-view__title",
        ".orgcard-header__name",
        "h1",
    )


async def _extract_address(page: Page) -> str:
    return await _text(
        page,
        "a.business-contacts-view__address-link",
        ".business-contacts-view__address",
        ".orgpage-address-view",
        "[itemprop='address']",
        "address",
    )


async def _extract_phone(page: Page) -> str:
    # First try visible phone number divs (phone shown without clicking)
    phone = await _text(
        page,
        ".orgpage-phones-view__phone-number",
        ".card-phones-view__number",
        ".card-phones-view__phone-number",
    )
    if phone:
        # Strip "Показать телефон" suffix if present
        phone = phone.split("Показать")[0].strip()
        return phone

    # Try tel: links
    hrefs = await _all_attr(page, "a[href^='tel:']", "href")
    if hrefs:
        return hrefs[0].replace("tel:", "").strip()

    return ""


async def _extract_website(page: Page) -> tuple[str, bool]:
    """Returns (url, has_website)."""
    href = await _attr(page, "a.business-urls-view__link", "href")
    if href and is_valid_website(href):
        return href, True

    # Broader search: all external links that look like websites
    hrefs = await _all_attr(page, "a[href^='http']", "href")
    for h in hrefs:
        if is_valid_website(h) and not is_social_media(h):
            return h, True

    return "", False


async def _extract_rating(page: Page) -> tuple[Optional[float], int]:
    """Returns (rating, reviews_count)."""
    rating: Optional[float] = None
    reviews = 0

    # Rating text
    raw_rating = await _text(
        page,
        ".business-rating-badge-view__rating-text",
        ".business-rating-badge-view__rating",
        ".orgpage-header-view__rating",
    )
    if raw_rating:
        # Extract first number like "5,0" or "4.7"
        m = re.search(r'[\d]+[.,][\d]+|[\d]+', raw_rating)
        if m:
            try:
                rating = float(m.group().replace(",", "."))
            except ValueError:
                pass

    # Reviews count — often in wrapper like "536 оценок" or "536 отзывов"
    rating_block = await _text(
        page,
        ".orgpage-header-view__wrapper-rating",
        ".business-header-rating-view",
    )
    if rating_block:
        # Find number before "оценок" or "отзывов"
        m = re.search(r'(\d[\d\s]*)\s*(?:оценок|отзывов|оценки|оценка)', rating_block)
        if m:
            try:
                reviews = int(re.sub(r'\s', '', m.group(1)))
            except ValueError:
                pass

    if reviews == 0:
        raw_reviews = await _text(
            page,
            ".business-rating-badge-view__reviews-count",
            ".orgpage-rating-view__count",
        )
        if raw_reviews:
            nums = re.findall(r'\d+', raw_reviews)
            if nums:
                try:
                    reviews = int(nums[0])
                except ValueError:
                    pass

    return rating, reviews


async def _extract_hours(page: Page) -> str:
    return await _text(
        page,
        ".business-working-status-view",
        ".orgpage-header-view__working-status",
        ".business-card-working-status-view__text",
        ".business-hours-view__today",
    )


async def _extract_category(page: Page) -> str:
    cats = await _all_text(page, ".orgpage-categories-info-view__link")
    if cats:
        return ", ".join(cats)
    cats = await _all_text(page, ".orgpage-categories-info-view__item")
    if cats:
        return ", ".join(cats)
    # Fallback: last breadcrumb item
    breadcrumbs = await _all_text(page, ".breadcrumbs-view__breadcrumb")
    if breadcrumbs and len(breadcrumbs) >= 3:
        return breadcrumbs[-1]
    return ""


async def _extract_description(page: Page) -> str:
    return await _text(
        page,
        ".business-card-description-view__body",
        ".business-description-view",
        ".orgpage-info-view",
        ".orgpage-description-view",
        "[itemprop='description']",
    )


async def _extract_social_media(page: Page) -> tuple[str, list[str]]:
    """Returns (email, social_links)."""
    email = ""
    socials: list[str] = []

    hrefs = await _all_attr(page, "a[href]", "href")
    for href in hrefs:
        if href.startswith("mailto:"):
            if not email:
                email = href.replace("mailto:", "").split("?")[0].strip()
        elif is_social_media(href):
            if href not in socials:
                socials.append(href)

    if not email:
        try:
            body_text = await page.evaluate("document.body.innerText || ''")
            found = extract_emails(body_text)
            if found:
                email = found[0]
        except Exception:
            pass

    return email, socials[:8]


async def _extract_coordinates(page: Page) -> tuple[Optional[float], Optional[float]]:
    """Extract lat/lon from page URL."""
    try:
        url = unquote(page.url)
        # ll=longitude,latitude pattern (Yandex uses lon,lat order)
        m = re.search(r'll=([-\d.]+),([-\d.]+)', url)
        if m:
            lon, lat = float(m.group(1)), float(m.group(2))
            return lat, lon
    except Exception:
        pass
    return None, None


# ─── Main extractor ──────────────────────────────────────────────────────────

class PageExtractor:
    def __init__(self, city: str) -> None:
        self.city = city

    async def extract(self, page: Page, url: str) -> Optional[Organization]:
        try:
            org = Organization(city=self.city, yandex_url=url)

            org.name = await _extract_name(page)
            org.address = await _extract_address(page)
            org.phone = await _extract_phone(page)
            org.website, org.has_website = await _extract_website(page)
            org.rating, org.reviews_count = await _extract_rating(page)
            org.working_hours = await _extract_hours(page)
            org.category = await _extract_category(page)
            org.description = await _extract_description(page)
            org.email, socials = await _extract_social_media(page)
            org.social_media = "; ".join(socials)
            org.latitude, org.longitude = await _extract_coordinates(page)

            return org

        except Exception as exc:
            logger.warning(f"Extraction error for {url}: {exc}")
            return None
