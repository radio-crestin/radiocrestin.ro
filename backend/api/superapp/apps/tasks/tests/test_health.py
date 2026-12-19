from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from .. import health


def _app(broker_url="redis://redis:6379", eager=False, connect_error=None, replies=None, ping_error=None):
    connection = mock.Mock()
    if connect_error is not None:
        connection.ensure_connection.side_effect = connect_error
    app = mock.Mock()
    app.conf = SimpleNamespace(broker_url=broker_url, task_always_eager=eager)
    app.connection_for_write.return_value = connection
    if ping_error is not None:
        app.control.ping.side_effect = ping_error
    else:
        app.control.ping.return_value = replies or []
    return app, connection


class HealthCheckTests(SimpleTestCase):
    def setUp(self):
        if health.check is None:
            self.skipTest("the health app (superapp.apps.health) isn't installed")

    def test_registered_broker_critical_workers_not(self):
        from superapp.apps.health.registry import named

        self.assertTrue(named("celery-broker").critical)
        self.assertFalse(named("celery-workers").critical)

    def test_broker_answers(self):
        app, connection = _app()
        self.assertEqual(health.broker_finding(app).status, "ok")
        app.connection_for_write.assert_called_once_with(connect_timeout=health.CONNECT_TIMEOUT)
        connection.release.assert_called_once()

    def test_broker_down_says_nothing_about_where(self):
        app, connection = _app(connect_error=ConnectionError("redis://:secret@redis:6379 refused"))
        with self.assertLogs(health.logger, "WARNING"):
            finding = health.broker_finding(app)
        self.assertEqual(finding.status, "fail")
        self.assertNotIn("secret", f"{finding.message} {finding.fix}")
        connection.release.assert_called_once()

    def test_no_broker_configured_or_eager(self):
        self.assertEqual(health.broker_finding(_app(broker_url=None)[0]).status, "fail")
        self.assertEqual(health.broker_finding(_app(eager=True)[0]).status, "skipped")
        self.assertEqual(health.workers_finding(_app(eager=True)[0]).status, "skipped")

    def test_a_worker_answers_at_once(self):
        app, connection = _app(replies=[{"celery@worker": {"ok": "pong"}}])
        self.assertEqual(health.workers_finding(app).status, "ok")
        app.control.ping.assert_called_once_with(timeout=health.PING_TIMEOUT, limit=1, connection=connection)
        connection.release.assert_called_once()

    def test_no_worker(self):
        app, connection = _app(replies=[])
        finding = health.workers_finding(app)
        self.assertEqual(finding.status, "fail")
        self.assertIn("worker", finding.fix)
        connection.release.assert_called_once()

    def test_workers_when_the_broker_is_down(self):
        app, _connection = _app(connect_error=ConnectionError("refused"))
        with self.assertLogs(health.logger, "WARNING"):
            self.assertEqual(health.workers_finding(app).status, "fail")
        app.control.ping.assert_not_called()
