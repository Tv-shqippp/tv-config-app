import unittest
from sc_monitor import latest, sync
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import chdir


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

    def test_pinned_notice_and_subdomain(self):
        host = "poi.streaming-community.report"
        html = post(104, f'<a href="https://{host}/">streaming-community</a>')
        notice = post(105, "streaming-community").replace("data-post", 'class="service_message" data-post')
        self.assertEqual(latest(html + notice), (104, host))
        with self.assertRaises(ValueError):
            latest(notice)

    def test_bad_subdomain(self):
        for prefix in ("-bad.", "a..", "user@", "a/b.", "a:80.", "a" * 64 + "."):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                latest(post(106, prefix + "streaming-community.test"))


class SyncTest(unittest.TestCase):
    def test_auto_sync(self):
        with TemporaryDirectory() as tmp, chdir(tmp):
            Path(".github").mkdir()
            remote, legacy = Path("remote.json"), Path("sc_domain.txt")
            host = "poi.streaming-community.test"
            new = f"https://{host}/"
            for old, primary in [("old", "old"), (new, "old"), ("old", new)]:
                obj = {"version": 1, "domains": {"streamingCommunity": primary,
                       "filma24": "https://other.test/"}, "theme": "default"}
                remote.write_text(json.dumps(obj))
                legacy.write_text(old)
                self.assertTrue(sync(104, host))
                obj["domains"]["streamingCommunity"] = new
                self.assertEqual(json.loads(remote.read_bytes()), obj)
                self.assertEqual(legacy.read_text().strip(), new)
                self.assertFalse(sync(104, host))
            with self.assertRaises(ValueError):
                sync(103, "streaming-community.old")
            self.assertEqual(legacy.read_text().strip(), new)
            self.assertEqual(json.loads(remote.read_bytes()), obj)
            for broken in ("{", json.dumps({"version": 1, "large": "a" * 33000})):
                remote.write_text(broken)
                with self.assertRaises(ValueError):
                    sync(106, "streaming-community.next")
                self.assertEqual(legacy.read_text().strip(), new)
                self.assertEqual(remote.read_text(), broken)
                self.assertEqual(Path(".github/sc-last-post.txt").read_text().strip(), "104")
