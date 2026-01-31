import sys
import logging
import os

from colorama import init
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from app.logging_setup.cleanup_old_logs import cleanup_old_logs_by_filename
from app.logging_setup.formats import ColorFormatter, file_fmt, date_fmt, DatedTimedRotatingFileHandler
from app.logging_setup.filters import filter_maker, max_level_filter, handle_exception


def init_logging():
    # Automatically reset the color
    init(autoreset=True)

    os.makedirs("logs", exist_ok=True)

    color_formatter = ColorFormatter(fmt=file_fmt, datefmt=date_fmt)
    file_formatter = logging.Formatter(fmt=file_fmt, datefmt=date_fmt)

    # Console handlers
    stdout_handler = logging.StreamHandler()
    stdout_handler.setLevel(logging.DEBUG)
    stdout_handler.setFormatter(color_formatter)
    stdout_handler.addFilter(filter_maker("WARNING"))

    stderr_handler = logging.StreamHandler()
    stderr_handler.setLevel(logging.ERROR)
    stderr_handler.setFormatter(color_formatter)

    # File handlers with date rotation
    rotating_file = DatedTimedRotatingFileHandler(
        filename="logs/app.log",
        when="midnight",
        interval=1,
        backupCount=7,
        encoding="utf-8",
        utc=True,
    )
    rotating_file.setLevel(logging.DEBUG)
    rotating_file.setFormatter(file_formatter)
    rotating_file.addFilter(max_level_filter("WARNING"))

    rotating_error = DatedTimedRotatingFileHandler(
        filename="logs/error.log",
        when="midnight",
        interval=1,
        backupCount=14,
        encoding="utf-8",
        utc=True,
    )
    rotating_error.setLevel(logging.ERROR)
    rotating_error.setFormatter(file_formatter)

    # Setting up the root logger
    logging.basicConfig(level=logging.DEBUG, handlers=[
        stdout_handler,
        stderr_handler,
        rotating_file,
        rotating_error
    ])

    # Activating global error interception
    sys.excepthook = handle_exception

    scheduler = BackgroundScheduler()
    scheduler.start()

    scheduler.add_job(
        cleanup_old_logs_by_filename,
        IntervalTrigger(days=1),
        id="cleanup_old_logs",
        replace_existing=True,
    )
