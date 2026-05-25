from __future__ import annotations

from typing import Optional

from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TaskID,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.table import Table
from rich.text import Text

from src.models import ParseStats

console = Console()


class ProgressManager:
    def __init__(self) -> None:
        self.stats = ParseStats()

        self.progress = Progress(
            SpinnerColumn(),
            TextColumn("[bold blue]{task.description}"),
            BarColumn(bar_width=40),
            MofNCompleteColumn(),
            TextColumn("[cyan]{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            TextColumn("ETA:"),
            TimeRemainingColumn(),
            console=console,
            expand=True,
        )

        self._main_task: Optional[TaskID] = None
        self._stage_task: Optional[TaskID] = None
        self._live: Optional[Live] = None

    def _build_stats_table(self) -> Table:
        table = Table.grid(expand=True, padding=(0, 2))
        table.add_column(style="bold", min_width=22)
        table.add_column(style="cyan")
        table.add_column(style="bold", min_width=22)
        table.add_column(style="cyan")

        from src.utils import format_duration, format_eta

        table.add_row(
            "Обработано:",
            str(self.stats.processed),
            "Найдено всего:",
            str(self.stats.total_found),
        )
        table.add_row(
            "[green]С сайтом:[/green]",
            str(self.stats.with_site),
            "[red]Без сайта:[/red]",
            str(self.stats.without_site),
        )
        table.add_row(
            "Ошибки:",
            str(self.stats.errors),
            "Текущая страница:",
            str(self.stats.current_page),
        )
        table.add_row(
            "Запросов/мин:",
            str(self.stats.requests_per_min),
            "Прошло:",
            format_duration(self.stats.elapsed_seconds),
        )
        table.add_row(
            "ETA:",
            format_eta(self.stats.eta_seconds),
            "",
            "",
        )
        return table

    def _build_layout(self) -> Layout:
        layout = Layout()
        layout.split_column(
            Layout(name="progress", size=5),
            Layout(name="stats", size=10),
        )

        layout["progress"].update(
            Panel(self.progress, title="[bold yellow]Прогресс", border_style="yellow")
        )
        layout["stats"].update(
            Panel(
                self._build_stats_table(),
                title="[bold cyan]Статистика",
                border_style="cyan",
            )
        )
        return layout

    def start(self, total: int = 0) -> None:
        self.stats.total_found = total
        self._main_task = self.progress.add_task(
            "Парсинг организаций", total=total if total else None
        )
        self._stage_task = self.progress.add_task("Инициализация...", total=None)
        self._live = Live(
            self._build_layout(),
            console=console,
            refresh_per_second=4,
            screen=False,
        )
        self._live.start()

    def stop(self) -> None:
        if self._live:
            self._live.stop()
        self._print_summary()

    def update_stage(self, description: str) -> None:
        if self._stage_task is not None:
            self.progress.update(self._stage_task, description=description)
        self._refresh()

    def update_total(self, total: int) -> None:
        self.stats.total_found = total
        if self._main_task is not None:
            self.progress.update(self._main_task, total=total)
        self._refresh()

    def advance(self, org_name: str, has_website: bool, is_error: bool = False) -> None:
        self.stats.processed += 1
        if is_error:
            self.stats.errors += 1
        elif has_website:
            self.stats.with_site += 1
        else:
            self.stats.without_site += 1

        if self._main_task is not None:
            self.progress.advance(self._main_task)

        short = org_name[:50] + "…" if len(org_name) > 50 else org_name
        status = "[green]✓[/green]" if has_website else "[dim]○[/dim]"
        if is_error:
            status = "[red]✗[/red]"
        if self._stage_task is not None:
            self.progress.update(self._stage_task, description=f"{status} {short}")
        self._refresh()

    def set_page(self, page: int) -> None:
        self.stats.current_page = page
        self._refresh()

    def _refresh(self) -> None:
        if self._live and self._live.is_started:
            self._live.update(self._build_layout())

    def _print_summary(self) -> None:
        from src.utils import format_duration

        console.print()
        console.rule("[bold green]Парсинг завершён")
        table = Table(show_header=False, box=None, padding=(0, 2))
        table.add_column(style="bold")
        table.add_column(style="cyan")
        table.add_row("Всего обработано:", str(self.stats.processed))
        table.add_row("[green]С сайтом:[/green]", str(self.stats.with_site))
        table.add_row("[red]Без сайта:[/red]", str(self.stats.without_site))
        table.add_row("Ошибок:", str(self.stats.errors))
        table.add_row("Время работы:", format_duration(self.stats.elapsed_seconds))
        table.add_row("Средняя скорость:", f"{self.stats.requests_per_min} орг/мин")
        console.print(table)
        console.rule()
