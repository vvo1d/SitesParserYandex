from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from loguru import logger


class CheckpointManager:
    """Save and restore parsing progress so runs can be resumed."""

    def __init__(self, filepath: str = "output/checkpoint.json"):
        self.filepath = Path(filepath)
        self.filepath.parent.mkdir(parents=True, exist_ok=True)

    def save(
        self,
        city: str,
        query: Optional[str],
        mode: str,
        all_urls: list[str],
        processed_urls: list[str],
        results: list[dict],
    ) -> None:
        data = {
            "city": city,
            "query": query,
            "mode": mode,
            "all_urls": all_urls,
            "processed_urls": processed_urls,
            "results": results,
        }
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.debug(f"Checkpoint saved: {len(processed_urls)}/{len(all_urls)} processed")
        except Exception as exc:
            logger.warning(f"Failed to save checkpoint: {exc}")

    def load(self) -> Optional[dict]:
        if not self.filepath.exists():
            return None
        try:
            with open(self.filepath, "r", encoding="utf-8") as f:
                data = json.load(f)
            logger.info(
                f"Checkpoint loaded: {len(data.get('processed_urls', []))}"
                f"/{len(data.get('all_urls', []))} previously processed"
            )
            return data
        except Exception as exc:
            logger.warning(f"Failed to load checkpoint: {exc}")
            return None

    def clear(self) -> None:
        try:
            if self.filepath.exists():
                self.filepath.unlink()
        except Exception as exc:
            logger.warning(f"Failed to clear checkpoint: {exc}")

    def matches(self, city: str, query: Optional[str], mode: str) -> bool:
        """Check if a saved checkpoint belongs to the same search parameters."""
        data = self.load()
        if not data:
            return False
        return (
            data.get("city") == city
            and data.get("query") == query
            and data.get("mode") == mode
        )
