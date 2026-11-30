"""Management command running the asynchronous HerbLens Observer Worker (`run_observer_worker`)."""

from __future__ import annotations

import time
from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from agent_runtime.observer import DEFAULT_OBSERVER_STALE_SECONDS, ObserverWorker


class Command(BaseCommand):
    help = "Run the independent HerbLens Observer Worker to maintain per-session ChatContext."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--once",
            action="store_true",
            help="Recover stale jobs, drain currently eligible pending ObserverJobs once, and exit.",
        )
        parser.add_argument(
            "--max-jobs",
            type=int,
            default=50,
            help="Maximum number of jobs to process per pass (default: 50).",
        )
        parser.add_argument(
            "--poll-interval",
            type=float,
            default=2.0,
            help="Seconds to sleep between idle polls when running continuously (default: 2.0).",
        )
        parser.add_argument(
            "--stale-seconds",
            type=int,
            default=DEFAULT_OBSERVER_STALE_SECONDS,
            help=f"Timeout in seconds before recovering stuck running jobs (default: {DEFAULT_OBSERVER_STALE_SECONDS}).",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        once: bool = bool(options["once"])
        max_jobs: int = max(1, int(options["max_jobs"]))
        poll_interval: float = max(0.2, float(options["poll_interval"]))
        stale_seconds: int = max(5, int(options["stale_seconds"]))

        worker = ObserverWorker(stale_seconds=stale_seconds)

        if once:
            stats = worker.run_once_sync(max_jobs=max_jobs)
            self.stdout.write(
                f"ObserverWorker pass complete: recovered={stats['recovered']} "
                f"processed={stats['processed']} succeeded={stats['succeeded']} "
                f"no_op={stats['no_op']} retried_or_failed={stats['retried_or_failed']}"
            )
            return

        self.stdout.write("Starting continuous HerbLens ObserverWorker (Ctrl+C to stop)...")
        try:
            while True:
                stats = worker.run_once_sync(max_jobs=max_jobs)
                if stats["processed"] == 0 and stats["recovered"] == 0:
                    time.sleep(poll_interval)
        except KeyboardInterrupt:
            self.stdout.write("ObserverWorker stopped.")
