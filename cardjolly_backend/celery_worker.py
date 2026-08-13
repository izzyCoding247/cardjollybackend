from app import create_app
from app.extensions import celery

app = create_app()
app.app_context().push()

# Register monthly ranking maintenance beat schedule
from app.tasks.ranking_tasks import CELERY_BEAT_SCHEDULE
celery.conf.beat_schedule = CELERY_BEAT_SCHEDULE
celery.conf.timezone = "UTC"
