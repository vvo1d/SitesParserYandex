#!/usr/bin/env python3
"""
Yandex Maps Organization Parser
Usage:
    python main.py --city "Москва"
    python main.py --city "Москва" --query "стоматологии"
    python main.py --city "Москва" --query "автосервисы" --mode no_site
    python main.py --city "Санкт-Петербург" --query "салоны красоты" --limit 200 --resume
"""
from __future__ import annotations

import asyncio
import signal
import sys
from pathlib import Path
from typing import Optional

import click
from loguru import logger
from rich.console import Console

from src.checkpoint import CheckpointManager
from src.config import get_settings
from src.exporter import ExcelExporter
from src.models import ParseMode
from src.progress import ProgressManager
from src.scraper import YandexMapsScraper

console = Console()

# ─── Logging setup ───────────────────────────────────────────────────────────

def setup_logging(log_level: str, log_file: str) -> None:
    logger.remove()
    logger.add(
        sys.stderr,
        level=log_level,
        format="<green>{time:HH:mm:ss}</green> | <level>{level:<8}</level> | {message}",
        colorize=True,
    )
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    logger.add(
        log_file,
        level="DEBUG",
        rotation="10 MB",
        retention="7 days",
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss} | {level:<8} | {name}:{function}:{line} — {message}",
    )


# ─── CLI ─────────────────────────────────────────────────────────────────────

@click.command(context_settings={"help_option_names": ["-h", "--help"]})
@click.option("--city", "-c", required=True, help="Город для поиска (напр. 'Москва')")
@click.option("--query", "-q", default=None, help="Поисковый запрос / категория (опционально)")
@click.option(
    "--mode", "-m",
    type=click.Choice(["all", "with_site", "no_site"], case_sensitive=False),
    default="all",
    show_default=True,
    help="Фильтр: all | with_site | no_site",
)
@click.option("--limit", "-l", default=0, help="Максимальное кол-во организаций (0 = без ограничений)")
@click.option("--proxy", default=None, help="Прокси: http://user:pass@host:port")
@click.option("--no-headless", is_flag=True, default=False, help="Запустить браузер в видимом режиме")
@click.option("--resume", is_flag=True, default=False, help="Продолжить прерванный парсинг")
@click.option("--clear-checkpoint", is_flag=True, default=False, help="Очистить чекпоинт и начать заново")
@click.option("--output-dir", default="output", show_default=True, help="Папка для результатов")
@click.version_option("1.0.0", prog_name="yandex-maps-parser")
def main(
    city: str,
    query: Optional[str],
    mode: str,
    limit: int,
    proxy: Optional[str],
    no_headless: bool,
    resume: bool,
    clear_checkpoint: bool,
    output_dir: str,
) -> None:
    """
    \b
    Yandex Maps Parser — сбор организаций с Яндекс Карт.

    Примеры:
      python main.py --city "Москва"
      python main.py --city "Москва" --query "стоматологии" --mode no_site
      python main.py --city "СПб" --query "автосервисы" --limit 500 --no-headless
    """
    settings = get_settings()

    # CLI overrides
    if no_headless:
        settings.headless = False
    if proxy:
        settings.proxy = proxy
    if limit > 0:
        settings.max_results = limit
    settings.output_dir = output_dir

    setup_logging(settings.log_level, settings.log_file)

    console.rule("[bold blue]Yandex Maps Parser v1.0.0")
    console.print(f"  Город:   [cyan]{city}[/cyan]")
    console.print(f"  Запрос:  [cyan]{query or '(без фильтра)'}[/cyan]")
    console.print(f"  Режим:   [cyan]{mode}[/cyan]")
    console.print(f"  Лимит:   [cyan]{limit or 'без ограничений'}[/cyan]")
    console.print(f"  Прокси:  [cyan]{proxy or 'нет'}[/cyan]")
    console.print()

    checkpoint = CheckpointManager(f"{output_dir}/checkpoint.json")

    if clear_checkpoint:
        checkpoint.clear()
        console.print("[yellow]Чекпоинт очищен[/yellow]")

    parse_mode = ParseMode(mode)
    progress = ProgressManager()
    scraper = YandexMapsScraper(settings, progress)

    # Graceful shutdown on Ctrl+C
    loop = asyncio.new_event_loop()

    def _shutdown_handler(*_) -> None:
        console.print("\n[yellow]Получен сигнал остановки. Завершаем...[/yellow]")
        scraper.request_shutdown()

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)

    progress.start()

    try:
        organizations = loop.run_until_complete(
            scraper.run(city, query, parse_mode, checkpoint, resume=resume)
        )
    except KeyboardInterrupt:
        organizations = []
    finally:
        progress.stop()
        loop.close()

    if not organizations:
        console.print("[red]Организации не найдены.[/red]")
        sys.exit(0)

    # Export to Excel
    console.print(f"\n[bold]Сохраняю {len(organizations)} организаций в Excel...[/bold]")
    exporter = ExcelExporter(output_dir)
    filepath = exporter.export(organizations, city, query)
    console.print(f"[bold green]✓ Файл сохранён: {filepath}[/bold green]")

    # Clear checkpoint on successful completion
    checkpoint.clear()


if __name__ == "__main__":
    main()
