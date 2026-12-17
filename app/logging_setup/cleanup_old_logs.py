import logging

from datetime import datetime, timedelta, timezone
from pathlib import Path

log = logging.getLogger(__name__)


def cleanup_old_logs_by_filename(logs_dir="logs", days=30):
    logs_path = Path(logs_dir)
    cutoff_date = datetime.now(timezone.utc) - timedelta(days=days)
    deleted_files = 0

    for file in logs_path.glob("*.log"):
        try:
            parts = file.name.split("-")
            # Current files (app.log, error.log) have no date
            if len(parts) < 4:
                continue

            date_str = "-".join(parts[1:])[:-4]
            file_date = datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)

            if file_date < cutoff_date:
                file.unlink()
                deleted_files += 1
                log.info(f"🗑️ The log was deleted: {file.name}")

        except Exception as e:
            log.warning(f"⚠️ File problem {file.name}: {e}")

    if deleted_files == 0:
        log.info("ℹ️ There are no old logs to delete.")
    else:
        log.info(f"✅ Deleted {deleted_files} logs older than {days} days.")
