import io
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import international as i

NOW = datetime(2026, 12, 23, 12, tzinfo=timezone.utc)
DATA = [NOW.date() - timedelta(days=j) for j in range(366)]


def daily(source, _, start, end):
    if source == 'chile':
        return {'Codigo': 0, 'Series': {'seriesId': i.CL, 'Obs': [
            dict(indexDateString=f'{d:%d-%m-%Y}', value='4.5' if d.weekday() < 5 else 'NaN',
                 statusCode='OK' if d.weekday() < 5 else 'ND') for d in DATA]}}
    return {'totalCount': '366', 'items': [dict(Tarih=f'{d:%d-%m-%Y}',
            TP_APIFON4='39.02' if d.weekday() < 5 else None) for d in DATA]}


def table(rows):
    return '<title>TCMB - 1 Week Repo</title><table id="midTable">' + ''.join(
        '<tr><td>' + '</td><td>'.join(row) + '</td></tr>' for row in [
            ['DATE','Borrowing','Lending'], *rows]) + '</table>'


class International(unittest.TestCase):
    def test_diagnostics_use_fixed_labels_only(self):
        self.assertEqual(i.chile_diagnostic({'Codigo':1,'Descripcion':'private'}),'provider-error')
        doc = daily('chile',None,None,None)
        doc['Codigo'] = '0'
        self.assertEqual(i.chile_diagnostic(doc),'rows-present')
        doc['Series']['Obs'][0]['statusCode']='unrecognized'
        self.assertEqual(i.chile_diagnostic(doc),'unknown-status')
        self.assertEqual(i.collect('chile','mock-key',NOW,fetch=lambda *_:doc)['status'],'invalid')

    def test_source_identity_dates_and_missing_observations(self):
        for source in i.KEYS:
            row = i.collect(source, 'mock-key', NOW, fetch=daily)
            self.assertEqual(row['status'], 'ok')
            self.assertEqual(row['observations'][-1], ['2026-12-23', 4.5 if source=='chile' else 39.02])
            self.assertTrue(all(datetime.fromisoformat(d).weekday()<5 for d,_ in row['observations']))
            for fault in ['duplicate','invalid','partial','missing','changed-id']:
                doc = daily(source,None,None,None)
                rows = doc['Series']['Obs'] if source=='chile' else doc['items']
                if fault=='duplicate':
                    rows[-1] = rows[0]
                elif fault=='invalid':
                    rows[0]['value' if source=='chile' else 'TP_APIFON4'] = 'not a number'
                elif fault=='partial':
                    del rows[100:180]
                elif fault=='missing':
                    rows[0].update(value='NaN',statusCode='ND',TP_APIFON4=None)
                elif source=='chile':
                    doc['Series']['seriesId'] = 'different'
                else:
                    rows[0].pop('TP_APIFON4')
                failed = i.collect(source,'mock-key',NOW+timedelta(seconds=1),row,lambda *_:doc)
                self.assertEqual(failed['status'], 'invalid', (source, fault))
                self.assertEqual(failed['observations'],row['observations'])
                self.assertEqual(failed['lastSuccessAt'],row['lastSuccessAt'])
                self.assertNotEqual(failed['checkedAt'],row['checkedAt'])

    def test_public_policy_changes_include_one_baseline(self):
        rows = [['01.07.2023','-','24.00'], ['01.10.2025','-', '38,00'], ['23.01.2026','-','37.00']]
        result = i.collect('repo','',NOW,fetch=lambda *_:table(rows))
        self.assertEqual(result['observations'],[['2025-10-01',38.0],['2026-01-23',37.0]])
        invalid = i.collect('repo','',NOW,fetch=lambda *_:table(rows[2:]))
        self.assertEqual(invalid['status'],'invalid')
        doc = dict(repo=result, chile=i.collect('chile','mock',NOW,fetch=daily),
                   turkiye=i.collect('turkiye','',NOW))
        self.assertEqual([c['status'] for c in i.health(doc)],['ok','missing'])
        doc['chile']['unsafe'] = True
        with self.assertRaises(ValueError):
            i.health(doc)

    def test_errors_are_sanitized_and_classified(self):
        for source in i.KEYS:
            for code, expected in [(301,'upstream'), (401,'rejected'), (403,'rejected'),
                                  (429,'quota'), (503,'upstream')]:
                with patch.object(i,'build_opener') as opener:
                    opener.return_value.open.side_effect = HTTPError('private',code,'private',{},io.BytesIO())
                    row = i.collect(source, 'mock-key', NOW)
                    self.assertEqual(row['status'], expected)
                    self.assertNotIn('private',json.dumps(row))
                    self.assertNotIn('mock-key',json.dumps(row))
            with patch.object(i,'build_opener') as opener:
                response = opener.return_value.open.return_value.__enter__.return_value
                response.status=200
                response.read.return_value=json.dumps(daily(source,None,None,None)).encode()
                self.assertEqual(i.collect(source,'mock-key',NOW)['status'],'ok')
                req = opener.return_value.open.call_args.args[0]
                self.assertEqual('mock-key' in req.full_url,source=='chile')
                self.assertEqual(req.get_header('Key')=='mock-key',source=='turkiye')
                response.read.return_value=b'{"Codigo":-1,"Descripcion":"invalid token"}'
                self.assertEqual(i.collect(source,'mock-key',NOW)['status'],'rejected')
                response.read.return_value=b'x'*(i.LIMIT+1)
                self.assertEqual(i.collect(source,'mock-key',NOW)['status'],'invalid')

    def test_legacy_label_encoding_and_compression_do_not_relax_validation(self):
        with patch.object(i,'build_opener') as opener:
            response = opener.return_value.open.return_value.__enter__.return_value
            response.status=200
            data=daily('chile',None,None,None)
            data['Series']['descripEsp']='Tasa de política monetaria'
            raw=json.dumps(data,ensure_ascii=False).encode('latin-1')
            for payload in (raw,i.gzip.compress(raw)):
                response.read.return_value=payload
                self.assertEqual(i.collect('chile','mock-key',NOW)['status'],'ok')
            response.read.return_value=i.gzip.compress(b'x'*(i.LIMIT+1))
            self.assertEqual(i.collect('chile','mock-key',NOW)['status'],'invalid')
            response.read.return_value=b''
            self.assertEqual(i.collect('chile','mock-key',NOW)['status'],'upstream')
