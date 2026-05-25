from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


class ParseMode(str, Enum):
    ALL = "all"
    WITH_SITE = "with_site"
    NO_SITE = "no_site"


@dataclass
class Organization:
    name: str = ""
    address: str = ""
    phone: str = ""
    website: str = ""
    has_website: bool = False
    category: str = ""
    rating: Optional[float] = None
    reviews_count: int = 0
    working_hours: str = ""
    description: str = ""
    email: str = ""
    social_media: str = ""
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    yandex_url: str = ""
    city: str = ""
    parsed_at: str = field(default_factory=lambda: datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def matches_mode(self, mode: ParseMode) -> bool:
        if mode == ParseMode.ALL:
            return True
        if mode == ParseMode.WITH_SITE:
            return self.has_website
        if mode == ParseMode.NO_SITE:
            return not self.has_website
        return True

    def to_dict(self) -> dict:
        return {
            "Название": self.name,
            "Адрес": self.address,
            "Телефон": self.phone,
            "Сайт": self.website,
            "Есть сайт": "Да" if self.has_website else "Нет",
            "Категория": self.category,
            "Рейтинг": self.rating,
            "Кол-во отзывов": self.reviews_count,
            "Часы работы": self.working_hours,
            "Описание": self.description,
            "Email": self.email,
            "Соцсети": self.social_media,
            "Широта": self.latitude,
            "Долгота": self.longitude,
            "Ссылка Яндекс Карты": self.yandex_url,
            "Город": self.city,
            "Время парсинга": self.parsed_at,
        }


@dataclass
class ParseStats:
    total_found: int = 0
    processed: int = 0
    with_site: int = 0
    without_site: int = 0
    errors: int = 0
    current_page: int = 0
    start_time: float = field(default_factory=lambda: __import__("time").time())

    @property
    def elapsed_seconds(self) -> float:
        import time
        return time.time() - self.start_time

    @property
    def requests_per_min(self) -> float:
        elapsed = self.elapsed_seconds
        if elapsed < 1:
            return 0.0
        return round(self.processed / elapsed * 60, 1)

    @property
    def eta_seconds(self) -> Optional[float]:
        if self.processed == 0 or self.total_found == 0:
            return None
        remaining = self.total_found - self.processed
        rate = self.processed / self.elapsed_seconds
        if rate == 0:
            return None
        return remaining / rate
