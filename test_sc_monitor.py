import unittest
from sc_monitor import approved, latest


def post(n, value):
    return (f'<div data-post="streaming_community/{n}"><div class="tgme_widget_message_text">'
            f'<b>Dominio Aggiornato</b> Bloccati: streaming-community.old<br>'
            f'<b>Nuovo:</b><br>{value}</div></div>')


class MonitorTest(unittest.TestCase):
    def test_retry_timeout(self):
        from unittest.mock import patch, MagicMock
        import sc_monitor as monitor
        response = MagicMock()
        response.__enter__.return_value.url = "https://t.me/s/streaming_community"
        response.__enter__.return_value.read.return_value = post(103, "streaming-community.test").encode()
        with patch.object(monitor, "urlopen", side_effect=[TimeoutError(), response]), \
                patch.object(monitor.time, "sleep") as sleep:
            self.assertEqual(monitor.announcement(), (103, "streaming-community.test"))
            sleep.assert_called_once()

    def test_short_link_label(self):
        link = '<a href="https://streaming-community.test/">streaming-community</a>'
        html = post(103, link).replace("streaming-community.old",
            '<a href="https://streaming-community.old/">streaming-community.old</a>')
        self.assertEqual(latest(html), (103, "streaming-community.test"))
        for bad in (link + link, link.replace(".test/", ".test/path"),
                    link.replace(".test/", ".test.evil/"), link.replace("https:", "http:"),
                    link.replace("community</a>", "community.old</a>"),
                    link.replace("community.test/", "community.test@evil.example/")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                latest(post(103, bad))

    def test_latest(self):
        html = post(10, '<a>streaming-community.test</a>') + post(9, 'streaming-community.old')
        self.assertEqual(latest(html), (10, 'streaming-community.test'))

    def test_fail_closed(self):
        for value in ('', 'other.test', 'streaming-community.test/path',
                      'streaming-community.test Nuovo: streaming-community.old'):
            with self.assertRaises(ValueError):
                latest(post(9, 'streaming-community.old') + post(10, value))

    def test_confirmation(self):
        main = 'refs/heads/main'
        host = 'streaming-community.test'
        self.assertFalse(approved('schedule', main, '', 10, host))
        self.assertTrue(approved('workflow_dispatch', main, '10 ' + host, 10, host))
        for event, ref, value in [('schedule', main, '10 ' + host),
                                  ('workflow_dispatch', main, '9 ' + host),
                                  ('workflow_dispatch', 'dev', '10 ' + host)]:
            with self.assertRaises(ValueError):
                approved(event, ref, value, 10, host)

class SyncTest(unittest.TestCase):
    def test_sync(self):
        import json
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        import sc_monitor as monitor

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            remote, legacy = root / "remote.json", root / "sc_domain.txt"
            env = dict(GITHUB_EVENT_NAME="schedule", GITHUB_REF="refs/heads/main",
                       GITHUB_REPOSITORY="test/test", GITHUB_STEP_SUMMARY=str(root / "summary"),
                       CONFIRM="")
            with patch.dict(os.environ, env), patch.object(monitor, "REMOTE", remote), \
                    patch.object(monitor, "CONFIG", legacy), patch.object(monitor, "urlopen") as fetch, \
                    patch.object(monitor, "gh", return_value="[]") as gh:
                response = fetch.return_value.__enter__.return_value
                response.url = "https://t.me/s/streaming_community"
                response.read.return_value = post(10, "streaming-community.test").encode()
                new = "https://streaming-community.test/"
                for primary, old in [("", new), (new, "https://old.test/"), ("", "https://old.test/")]:
                    obj = {"version": 1, "domains": {"filma24": "https://other.test/",
                                                     "streamingCommunity": primary},
                           "announcement": {"message": "Caff\u00e8"}, "theme": "default"}
                    remote.write_text(json.dumps(obj), encoding="utf-8")
                    legacy.write_text(old)
                    os.environ.update(env)
                    gh.reset_mock()
                    monitor.main()
                    self.assertEqual(gh.call_count, 2)
                    self.assertEqual(json.loads(remote.read_bytes()), obj)
                    self.assertEqual(legacy.read_text(), old)
                    os.environ.update(GITHUB_EVENT_NAME="workflow_dispatch", CONFIRM="10 streaming-community.test")
                    monitor.main()
                    obj["domains"]["streamingCommunity"] = new
                    self.assertEqual(json.loads(remote.read_bytes()), obj)
                    self.assertEqual(legacy.read_text().strip(), new)
                    gh.reset_mock()
                    os.environ.update(env)
                    monitor.main()
                    gh.assert_not_called()
                remote.write_text("{")
                os.environ.update(GITHUB_EVENT_NAME="workflow_dispatch", CONFIRM="10 streaming-community.test")
                legacy.write_text("unchanged")
                with self.assertRaises(ValueError):
                    monitor.main()
                self.assertEqual(legacy.read_text(), "unchanged")
