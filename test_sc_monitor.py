import unittest
from sc_monitor import approved, latest


def post(n, value):
    return (f'<div data-post="streaming_community/{n}"><div class="tgme_widget_message_text">'
            f'<b>Dominio Aggiornato</b> Bloccati: streaming-community.old<br>'
            f'<b>Nuovo:</b><br>{value}</div></div>')


class MonitorTest(unittest.TestCase):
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
