import copy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import thailand as th

NOW = datetime(2026, 1, 6, 20, 0, tzinfo=timezone.utc)


def fake(product, token, start, end):
    if product == 'policy':
        return dict(data='1.25', announcement_date='2025/12/17', news_text_th='Ignore me')
    banks = []
    for j in [1, 0]:
        for i in range(4):
            banks.append(dict(bank_name_eng='Bank '+str(i), period=(end - timedelta(days=j)).isoformat(),
                              mlr=5+i, mor=5+i, mrr=6+i if i else '', fix_12_mths_min=0.5+j+i,
                              fix_12_mths_max=0.75+j+i, private_field=token))
    return dict(data=dict(data_detail=banks))


class ThailandTests(unittest.TestCase):
    def setUp(self):
        self.doc = th.collect('test-token', NOW, get=fake)

    def test_filter_whole_reports_and_keep_original_ranges(self):
        def mixed(*args):
            doc = fake(*args)
            if args[0] != 'policy':
                for row in doc['data']['data_detail']:
                    row['mor'] = 0
                    if row['bank_name_eng'] == 'Bank 0':
                        row.update(mlr=0, fix_12_mths_min=0, fix_12_mths_max=7)
            return doc
        doc = th.collect('test-token', NOW, get=mixed)
        self.assertEqual(doc['status'], 'ok')
        loans = doc['sample']['loans']['data'][-1]
        self.assertEqual(loans['mlr'], [0,8,4,[6,8,3]])
        self.assertEqual(loans['mor'], [0,0,4,None])
        term = doc['sample']['deposits']['data'][-1]['term']
        self.assertEqual(term, [0,7,4,[1.5,3.75,3]])
        self.assertFalse(th.needs_subset(doc))
        for bad in ([0,7,3], [1,7,4], [1,8,2], [2,1,1]):
            term[3] = bad
            with self.assertRaises(ValueError):
                th.validate(doc)
        term.pop()
        th.validate(doc)
        self.assertTrue(th.needs_subset(doc))

    def test_summary_only_and_local_day(self):
        d = self.doc
        self.assertEqual(d['status'], 'ok')
        self.assertEqual(d['sample']['policy']['data'], {'rate':1.25, 'date':'2025-12-17'})
        self.assertEqual(d['sample']['deposits']['data'][-1], {'date':'2026-01-07','term':[0.5,3.75,4]})
        self.assertEqual(d['sample']['loans']['data'][-1]['mrr'], [7,9,3])
        self.assertEqual(th.health(d)[0]['key'], 'BOT_RATES_TOKEN')
        for text in ['private_field','test-token','Ignore me','Bank 0']:
            self.assertNotIn(text, json.dumps(d))

    def test_failures_retain_previous_sample_and_success(self):
        def denied(*args):
            raise th.Failure('rejected')
        for key, state in [('test-token','rejected'),('','missing')]:
            d = th.collect(key,NOW+timedelta(days=1),self.doc,denied)
            self.assertEqual(d['status'],state)
            self.assertEqual(d['sample'], self.doc['sample'])
            self.assertEqual(d['lastSuccessAt'], self.doc['checkedAt'])
            self.assertNotEqual(d['lastSuccessAt'], d['checkedAt'])
        self.assertIsNone(th.collect('',NOW,get=denied)['lastSuccessAt'])

    def test_unavailable_products_are_separate(self):
        def partial(name, *args):
            if name == 'deposits':
                raise RuntimeError('query including test-token')
            return fake(name,*args)
        d = th.collect('test-token',NOW+timedelta(days=1),self.doc,partial)
        self.assertEqual(d['status'],'invalid')
        self.assertEqual(d['products']['loans'],'ok')
        self.assertEqual(d['products']['deposits'],'invalid')
        self.assertEqual(d['sample']['deposits'],self.doc['sample']['deposits'])
        self.assertNotIn('test-token',json.dumps(d))

    def test_malformed_numeric_and_duplicate_bank(self):
        for change in [dict(mlr='NaN'),dict(mor='-100'),dict(bank_name_eng='Bank 1'),
                       dict(period='2120-05-01'),dict(fix_12_mths_max='-4')]:
            def malformed(*args):
                raw = fake(*args)
                if args[0] != 'policy':
                    raw['data']['data_detail'][-1].update(change)
                return raw
            self.assertEqual(th.collect('test-token',NOW,get=malformed)['status'],'invalid')

    def test_deposits_do_not_fall_back_to_another_maturity(self):
        def wrong_period(*args):
            result = fake(*args)
            if args[0] == 'deposits':
                for row in result['data']['data_detail']:
                    row['fix_24_mths_max'] = row.pop('fix_12_mths_max')
            return result
        doc = th.collect('test-token', NOW+timedelta(days=1), self.doc, wrong_period)
        self.assertEqual(doc['products'], {'policy':'ok','loans':'ok','deposits':'invalid'})
        self.assertEqual(doc['sample']['deposits'], self.doc['sample']['deposits'])

    def test_validation_and_no_time_rollback(self):
        for data in [dict(status='rejected'),dict(extra='field'),dict(lastSuccessAt=None)]:
            with self.assertRaises(ValueError):
                th.validate(dict(self.doc,**data))
        with self.assertRaises(ValueError):
            th.collect('test-token',NOW,self.doc,fake)
        d = copy.deepcopy(self.doc)
        d['sample']['loans']['data'][0]['extra'] = [1,2,3]
        with self.assertRaises(ValueError):
            th.validate(d)

    def test_access_classification_and_header_only(self):
        for code, state in [(401,'rejected'),(403,'rejected'),(429,'quota'),(503,'upstream'),(302,'invalid')]:
            with patch.object(th, 'build_opener') as opener:
                opener.return_value.open.side_effect = HTTPError('https://example.org/',code,'ignored',{},None)
                with self.assertRaisesRegex(th.Failure,state):
                    th.request('loans','test-token','2026-01-03','2026-01-05')
                req = opener.return_value.open.call_args.args[0]
                self.assertNotIn('test-token',req.full_url)
                self.assertEqual(req.get_header('Authorization'),'test-token')
                self.assertIn('start_period=2026-01-03',req.full_url)
