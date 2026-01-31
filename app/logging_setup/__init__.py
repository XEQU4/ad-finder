"""
Initializes the application's logging system.

Features:
- Automatically creates a `logs/` directory if it doesn't exist.
- Logs all messages (up to WARNING level) into `logs/app-YYYY-MM-DD.log`.
- Logs all ERROR and CRITICAL messages into `logs/error-YYYY-MM-DD.log`.
- Creates a new log file every day (daily rotation by date).
- Colored console output:
    - DEBUG — white
    - INFO — cyan
    - WARNING — yellow
    - ERROR — red
    - CRITICAL — bright red
- STDOUT receives messages up to WARNING, STDERR receives ERROR and above.
- All uncaught exceptions (`sys.excepthook`) are logged as ERRORs.
- Old log files older than 30 days are automatically deleted daily in the background.
- Uses `APScheduler` with a background scheduler.

Example of generated log files:
- logs/app-2025-06-20.log
- logs/error-2025-06-20.log

Note:
- The system is modular and extensible via `filters.py`, `formats.py`, `cleanup_old_logs.py`.
- Make sure to use the following in all modules:
      logger = logging.getLogger(__name__)
- And call the following in the main entry script:
      init_logging()
"""
from .my_setup import init_logging

__all__ = [
    'init_logging',
]
