from __future__ import annotations

import asyncio
import random
import re
import time
from typing import Optional
from urllib.parse import urlparse


# ─── Delays ──────────────────────────────────────────────────────────────────

async def random_delay(min_sec: float = 1.0, max_sec: float = 3.0) -> None:
    await asyncio.sleep(random.uniform(min_sec, max_sec))


async def human_type(page, selector: str, text: str) -> None:
    """Type text with human-like delays."""
    await page.click(selector)
    await asyncio.sleep(random.uniform(0.3, 0.7))
    for char in text:
        await page.keyboard.type(char)
        await asyncio.sleep(random.uniform(0.05, 0.15))


# ─── Text cleaning ───────────────────────────────────────────────────────────

def clean_text(text: Optional[str]) -> str:
    if not text:
        return ""
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def clean_phone(phone: Optional[str]) -> str:
    if not phone:
        return ""
    digits = re.sub(r'[^\d+]', '', phone)
    return phone.strip() if phone.strip() else ""


def extract_emails(text: str) -> list[str]:
    pattern = r'[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}'
    return list(set(re.findall(pattern, text)))


def is_social_media(url: str) -> bool:
    socials = {
        'vk.com', 'vkontakte.ru', 't.me', 'telegram.me',
        'instagram.com', 'facebook.com', 'fb.com',
        'ok.ru', 'odnoklassniki.ru', 'twitter.com', 'x.com',
        'youtube.com', 'tiktok.com', 'linkedin.com',
        'whatsapp.com', 'viber.com',
    }
    try:
        domain = urlparse(url).netloc.lstrip('www.')
        return any(domain == s or domain.endswith("." + s) for s in socials)
    except Exception:
        return False


def is_yandex_domain(url: str) -> bool:
    yandex_domains = {
        'yandex.ru', 'yandex.com', 'ya.ru', 'maps.yandex.ru',
        'yandex.kz', 'yandex.by', 'yandex.uz', 'yandex.com.tr',
    }
    try:
        domain = urlparse(url).netloc.lstrip('www.')
        return any(domain == d or domain.endswith('.' + d) for d in yandex_domains)
    except Exception:
        return False


def is_valid_website(url: str) -> bool:
    """Return True if the URL looks like a real external business website."""
    if not url or not url.startswith(('http://', 'https://')):
        return False
    if is_yandex_domain(url):
        return False
    if is_social_media(url):
        return False
    try:
        parsed = urlparse(url)
        return bool(parsed.netloc)
    except Exception:
        return False


# ─── Rate limiter ────────────────────────────────────────────────────────────

class RateLimiter:
    def __init__(self, requests_per_minute: int):
        self._interval = 60.0 / max(requests_per_minute, 1)
        self._last_call = 0.0

    async def acquire(self) -> None:
        now = time.monotonic()
        sleep_for = self._interval - (now - self._last_call)
        if sleep_for > 0:
            await asyncio.sleep(sleep_for)
        self._last_call = time.monotonic()


# ─── Format helpers ──────────────────────────────────────────────────────────

def format_duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    elif seconds < 3600:
        return f"{seconds // 60}m {seconds % 60}s"
    else:
        h = seconds // 3600
        m = (seconds % 3600) // 60
        return f"{h}h {m}m"


def format_eta(seconds: Optional[float]) -> str:
    if seconds is None:
        return "—"
    return format_duration(seconds)
