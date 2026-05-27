import os
from dotenv import load_dotenv

load_dotenv()

from app import create_app, celery  # noqa: E402

app = create_app(os.getenv("FLASK_ENV", "default"))


# ── Celery entry point ─────────────────────────────────────────────────────────
# Run with: celery -A run.celery worker --loglevel=info
# Beat scheduler: celery -A run.celery beat --loglevel=info
from celery.schedules import crontab

celery.conf.beat_schedule = {
    # Auto-mark absent employees every day at 11 PM
    "auto-mark-absent-daily": {
        "task":     "app.tasks.auto_mark_absent",
        "schedule": crontab(hour=23, minute=0),
    },
}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=os.getenv("DEBUG", "False") == "True")
