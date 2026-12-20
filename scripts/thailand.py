"""Validated, aggregate Bank of Thailand observations. No response bodies in logs."""
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

KEY = 'BOT_RATES_TOKEN'
STORE = Path(__file__).resolve().parents[1] / 'web/thailand.json'
BANGKOK = timezone(timedelta(hours=7))
PRODUCTS = {
    'policy': 'PolicyRate/v3/policy_rate/',
    'loans': 'LoanRate/v2/loan_rate/',
    'deposits': 'DepositRate/v2/deposit_rate/',
}
LOANS = ('mlr', 'mrr', 'mor')
LIMIT = 1_500_000
ERRORS = ('missing', 'rejected', 'quota', 'upstream', 'invalid')


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


class Failure(Exception):
    pass


def ensure(condition):
    if not condition:
        raise ValueError('Invalid rate observation')


def request(product, token, start, end):
    url = 'https://gateway.api.bot.or.th/' + PRODUCTS[product]
    if product != 'policy':
        url += '?' + urlencode({'start_period': start, 'end_period': end})
    req = Request(url, headers={'Authorization': token, 'Accept': 'application/json',
                                 'User-Agent': 'CoolCode BankRate Lab (+https://coolcode.ca/bankrates/)'})
    try:
        with build_opener(NoRedirect()).open(req, timeout=20) as reply:
            ensure(reply.status == 200)
            payload = reply.read(LIMIT + 1)
    except HTTPError as error:
        code = error.code
        error.close()
        if code in (401, 403):
            raise Failure('rejected') from None
        if code == 429:
            raise Failure('quota') from None
        raise Failure('upstream' if code >= 500 else 'invalid') from None
    except OSError:
        raise Failure('upstream') from None
    ensure(len(payload) <= LIMIT)
    if payload.lstrip().startswith(b'<'):
        raise Failure('upstream')
    body = json.loads(payload)
    if 'result' not in body:
        # Some gateways respond with a JSON error envelope and HTTP 200.
        message = payload[:2000].lower()
        if re.search(rb'quota|rate limit|throttl', message):
            raise Failure('quota')
        if re.search(rb'unauthori[sz]ed|invalid (api key|token)|access denied|forbidden', message):
            raise Failure('rejected')
    return body['result']


def rate(value):
    if value is None or str(value).strip() in ('', '-', 'N/A'):
        return None
    ensure(re.fullmatch(r'-?\d{1,2}(?:\.\d{1,6})?', str(value).strip()))
    v = float(value)
    ensure(-5 <= v <= 50)
    return v


# DepositRate v2. Use only the published twelve-month bounds. Other
# maturities (or a generic min/max field) are not interchangeable.
DEPOSIT_FIELDS = ('fix_12_mths_min', 'fix_12_mths_max')


def bank_range(pairs):
    """Keep every complete report, plus a separate subset if filtering matters."""
    def bounds(rows):
        return [min(lo for lo, _ in rows), max(hi for _, hi in rows), len(rows)]
    full = bounds(pairs)
    if full[0] <= 0:
        positive = [(lo, hi) for lo, hi in pairs if lo > 0]
        full.append(bounds(positive) if positive else None)
    return full


def needs_subset(doc):
    # Recollect once when upgrading an old snapshot. Aggregates alone cannot
    # tell us the smallest positive value or how many banks supplied one.
    return any(len(row[k]) == 3 and row[k][0] <= 0
               for name in ('loans', 'deposits')
               for row in (doc['sample'][name] or {}).get('data', [])
               for k in row.keys() - {'date'})


def summarize(product, result, start, end):
    if product == 'policy':
        announced = date.fromisoformat(result['announcement_date'].replace('/', '-'))
        value = rate(result['data'])
        ensure(value is not None and end - timedelta(days=150) <= announced <= end)
        return {'date': announced.isoformat(), 'rate': value}
    rows = result['data']['data_detail']
    ensure(isinstance(rows, list) and 1 <= len(rows) <= 2000)
    fields = LOANS if product == 'loans' else DEPOSIT_FIELDS
    by_day = {}
    for row in rows:
        day = date.fromisoformat(row['period'])
        ensure(start <= day <= end)
        names = [(row.get(k) or '').strip() for k in ('bank_name_eng', 'bank_name_th')]
        bank = next((v for v in names if v), '')
        ensure(0 < len(bank) <= 200)
        values = tuple(rate(row[k]) for k in fields)
        banks = by_day.setdefault(day, {})
        ensure(banks.setdefault(bank, values) == values)
    latest = max(by_day)
    ensure((end - latest).days <= 8)
    series = []
    for day, banks in sorted(by_day.items()):
        entry = {'date': day.isoformat()}
        if product == 'loans':
            for i, key in enumerate(fields):
                values = [r[i] for r in banks.values() if r[i] is not None]
                if values:
                    entry[key] = bank_range([(v, v) for v in values])
        else:
            complete = [(lo, hi) for lo, hi in banks.values() if lo is not None and hi is not None]
            ensure(all(lo <= hi for lo, hi in complete))
            if complete:
                entry['term'] = bank_range(complete)
        if len(entry) > 1:
            series.append(entry)
    required = LOANS if product == 'loans' else ('term',)
    ensure(series and series[-1]['date'] == latest.isoformat())
    ensure(all(series[-1].get(k, [0, 0, 0])[2] >= 3 for k in required))
    return series


def utc(value):
    ensure(isinstance(value, str) and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value))
    return datetime.fromisoformat(value)


def validate(doc):
    ensure(set(doc) == {'checkedAt', 'status', 'lastSuccessAt', 'sample', 'products'})
    checked = utc(doc['checkedAt'])
    products = doc['products']
    ensure(set(products) == set(PRODUCTS))
    ensure(doc['status'] == next((s for s in ERRORS if s in products.values()), 'ok'))
    success = doc['lastSuccessAt']
    ensure(success is None or utc(success) <= checked)
    ensure((doc['status'] == 'ok') == (success == doc['checkedAt']))
    sample = doc['sample']
    ensure(set(sample) == {'checkedAt', *PRODUCTS} and sample['checkedAt'] == success)
    for name, status in products.items():
        ensure(status in (*ERRORS, 'ok'))
        record = sample[name]
        if record is None:
            ensure(status != 'ok' and success is None)
            continue
        ensure(set(record) == {'checkedAt', 'data'})
        capture = utc(record['checkedAt'])
        ensure(capture <= checked and (capture == checked) == (status == 'ok'))
        end = capture.astimezone(BANGKOK).date()
        data = record['data']
        if name == 'policy':
            ensure(set(data) == {'date','rate'} and type(data['rate']) in (float, int))
            ensure(summarize('policy', dict(announcement_date=data['date'], data=data['rate']), end, end) == data)
            continue
        ensure(isinstance(data, list) and 1 <= len(data) <= 14)
        last = end - timedelta(days=14)
        allowed = LOANS if name == 'loans' else ('term',)
        for row in data:
            day = date.fromisoformat(row['date'])
            ensure(last < day <= end and day.isoformat() == row['date'] and len(row) >= 2)
            last = day
            for key in row.keys() - {'date'}:
                span = row[key]
                ensure(isinstance(span, list) and len(span) in (3, 4))
                lo, hi, n = span[:3]
                ensure(key in allowed and type(n) is int and 0 < n <= 2000)
                ensure(all(type(x) in (int, float) and rate(x) == x for x in (lo, hi)) and lo <= hi)
                if len(span) == 4:
                    ensure(lo <= 0)
                    if span[3] is None:
                        ensure(key == 'term' or hi <= 0)
                    else:
                        ensure(isinstance(span[3], list) and len(span[3]) == 3)
                        low, high, count = span[3]
                        ensure(type(count) is int and 0 < count < n)
                        ensure(all(type(x) in (int, float) for x in (low, high)) and 0 < low <= high <= hi)
                        ensure(key == 'term' or high == hi)
        ensure((end - last).days <= 8)
        ensure(all(data[-1].get(k, [0, 0, 0])[2] >= 3 for k in allowed))
    return checked


def collect(token, now, previous=None, get=request):
    checked = now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    end = now.astimezone(BANGKOK).date()
    start = end - timedelta(days=13)
    if previous:
        ensure(validate(previous) < utc(checked))
    sample = {name: (previous or {}).get('sample', {}).get(name) for name in PRODUCTS}
    products = {}
    for name in PRODUCTS:
        try:
            if not token:
                raise Failure('missing')
            data = summarize(name, get(name, token, start, end), start, end)
            prior = sample[name]
            if prior:
                def latest(d):
                    return d['date'] if name == 'policy' else d[-1]['date']
                ensure(latest(data) >= latest(prior['data']))
            ensure(token not in json.dumps(data))
            sample[name] = dict(data=data, checkedAt=checked)
            products[name] = 'ok'
        except Failure as e:
            products[name] = str(e) if str(e) in ERRORS else 'invalid'
        except Exception:
            # Never log response content, exception messages or authentication headers.
            products[name] = 'invalid'
    status = next((s for s in ERRORS if s in products.values()), 'ok')
    success = checked if status == 'ok' else (previous or {}).get('lastSuccessAt')
    doc = dict(checkedAt=checked, status=status, lastSuccessAt=success,
               sample=dict(checkedAt=success, **sample), products=products)
    validate(doc)
    return doc


def health(doc):
    validate(doc)
    return [dict(key=KEY, status=doc['status'], checkedAt=doc['checkedAt'], lastSuccessAt=doc['lastSuccessAt'])]


def main():
    previous = json.loads(STORE.read_bytes()) if STORE.exists() else None
    if (previous and previous['status'] != 'invalid' and os.environ.get('GITHUB_EVENT_NAME') == 'push'
            and not (previous['status'] == 'ok' and needs_subset(previous))):
        doc = previous
    else:
        doc = collect(os.environ.get(KEY, '').strip(), datetime.now(timezone.utc), previous)
        STORE.write_text(json.dumps(doc, separators=(',', ':')) + '\n')
    validate(doc)
    print('Bank of Thailand checks', doc['products'])
    if doc['status'] != 'ok':
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
                print('failed=true', file=f)
        else:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
