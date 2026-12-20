from datetime import datetime, timedelta, timezone
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import baht


NOW = datetime(2026, 12, 19, 19, tzinfo=timezone.utc)
END = NOW.astimezone(baht.ZONE).date()


def source(token='', start=None, end=END):
    rows = [{'currency_id': code, 'period': (end - timedelta(days=n)).isoformat(),
             'buying_transfer': '24.3120000', 'selling': '24.5210000', 'irrelevant': token}
            for n in range(1, 16) for code in baht.CURRENCIES]
    rows.append({'currency_id': 'JPY', 'period': end.isoformat()})
    rows.append({'currency_id': 'CAD', 'period': '', 'buying_transfer': '', 'selling': ''})
    return {'result': {'data': {'data_detail': rows}}}


class BahtTests(unittest.TestCase):
    def test_retains_dated_values_without_provider_extras(self):
        receipt = baht.collect(NOW, 'demo-token', None, source)
        self.assertEqual(receipt['status'], 'ok')
        self.assertEqual(receipt['sample']['through'], '2026-12-19')
        rows = receipt['sample']['observations']
        self.assertEqual(len(rows), 15 * len(baht.CURRENCIES))
        self.assertEqual(rows[0]['buy'], '24.3120000')
        self.assertNotIn('demo-token', json.dumps(receipt))
        with tempfile.TemporaryDirectory() as tmp:
            stage = Path(tmp)
            def health():
                return baht.build_health(stage)
            self.assertEqual(health()['status'], 'pending')
            (stage / 'baht.json').write_text(json.dumps(receipt))
            self.assertEqual(health()['lastSuccessAt'], receipt['checkedAt'])
            receipt['sample']['observations'][0]['extra'] = 'unexpected'
            (stage / 'baht.json').write_text(json.dumps(receipt))
            with self.assertRaises(baht.Failure):
                health()

    def test_rejects_invalid_prices_dates_counts_and_conflicting_rows(self):
        for edit in [lambda r: r.append(r[0]), lambda r: r.clear(),
                     lambda r: r[0].update(selling='22'), lambda r: r[0].update(buying_transfer='0'),
                     lambda r: r[0].update(selling='Infinity'),lambda r: r[0].update(period='2026-12-21'),
                     lambda r: r[0].update(period='2026-11-01'),lambda r: r.pop(0)]:
            data = source()
            edit(data['result']['data']['data_detail'])
            report = baht.collect(NOW, 'demo-token', None, lambda *args:data)
            self.assertEqual(report['status'], 'invalid')
            self.assertIsNone(report['sample'])

    def test_quiet_error_paths_keep_previous_sample_and_never_expose_messages(self):
        good = baht.collect(NOW, 'demo-token', None, source)
        for key, state in [('', 'missing'), ('demo-token','invalid'), ('demo-token','rejected'),
                           ('demo-token','upstream'), ('demo-token','quota')]:
            def fetch(*args):
                if state == 'invalid':
                    raise RuntimeError(key)
                raise baht.Failure(state)
            result = baht.collect(NOW + timedelta(days=1), key, good, fetch)
            self.assertEqual(result['status'], state)
            self.assertEqual(result['lastSuccessAt'], good['checkedAt'])
            self.assertEqual(result['sample'], good['sample'])
            self.assertNotIn('demo-token', json.dumps(result))
        older = baht.collect(NOW+timedelta(days=1), 'demo-token', good,
                             lambda *args:source(end=END-timedelta(days=1)))
        self.assertEqual(older['status'], 'invalid')
        self.assertEqual(older['sample'], good['sample'])

    def test_header_only_and_fixed_error_classes(self):
        for status, message, expected in [(401, b'forbidden', 'rejected'),(403,b'quota exhausted','quota'),
                                           (429,b'','quota'),(503,b'','upstream'),(400,b'','invalid')]:
            with patch('baht.build_opener') as opener:
                remote = opener.return_value.open
                remote.side_effect = HTTPError(baht.ENDPOINT,status,'demo-token',{},BytesIO(message))
                self.assertEqual(baht.collect(NOW,'demo-token',None)['status'],expected)
                req = remote.call_args.args[0]
                self.assertEqual(req.get_header('Authorization'),'demo-token')
                self.assertNotIn('demo-token',req.full_url)
                self.assertIn('end_period=2026-12-20',req.full_url)
                self.assertIn('start_period=2026-11-21',req.full_url)
                self.assertIsNone(baht.NoRedirect().redirect_request(req))
