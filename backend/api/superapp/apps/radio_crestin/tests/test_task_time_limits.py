"""Celery (5.7+) refuses to send a task whose soft time limit is above its hard one: the beat logs
"Couldn't apply scheduled task" and the task never runs. A task inherits the soft limit of the settings
(CELERY_TASK_SOFT_TIME_LIMIT) unless it sets its own, so one with a shorter time_limit must set both."""
from django.test import TestCase

from superapp.apps.tasks.celery_entrypoint import celery_app


class TaskTimeLimitTests(TestCase):  # importing every task module may query the database
    def test_every_task_can_be_sent(self):
        celery_app.loader.import_default_modules()
        refused = sorted(
            (name, task.soft_time_limit, task.time_limit)
            for name, task in celery_app.tasks.items()
            if task.soft_time_limit and task.time_limit and task.soft_time_limit > task.time_limit
        )
        self.assertEqual(refused, [])
        self.assertIn('radio_crestin_scraping.scrape_all_stations_metadata', celery_app.tasks)
