"""Publish a dated, allowlisted subset of the Thai central bank's counter rates."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, HTTPRedirectHandler, build_opener
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
KEY = 'BOT_FX_TOKEN'
ENDPOINT = 'https://gateway.api.bot.or.th/Stat-ExchangeRate/v2/DAILY_AVG_EXG_RATE/'
# Only currencies quoted per single unit. JPY and IDR have a different basis.
CURRENCIES = ('CAD', 'USD', 'EUR', 'GBP', 'AUD', 'SGD')
ZONE = ZoneInfo('Asia/Bangkok')
CLOCK = '%Y-%m-%dT%H:%M:%SZ'
STATES = ('missing', 'rejected', 'quota', 'upstream', 'invalid', 'ok')
LIMIT = 2_000_000


class Failure(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def require(ok):
    if not ok:
        raise Failure('invalid')


def read_source(token, start, end):
    params = urlencode({'start_period': start.isoformat(), 'end_period': end.isoformat()})
    request = Request(ENDPOINT + '?' + params, headers={
        'Authorization': token, 'Accept': 'application/json',
        'User-Agent': 'CoolCode-FXReceipt/1 (+https://coolcode.ca/fxreceipt/baht/)'})
    try:
        with build_opener(NoRedirect()).open(request, timeout=25) as response:
            require(response.status == 200)
            raw = response.read(LIMIT + 1)
    except HTTPError as error:
        try:
            body = error.read(4096).lower()
        except Exception:
            body = b''
        finally:
            error.close()
        if error.code == 429 or any(w in body for w in (b'quota', b'rate limit', b'too many requests')):
            raise Failure('quota') from None
        if error.code in (401, 403):
            raise Failure('rejected') from None
        raise Failure('upstream' if error.code >= 500 or error.code == 408 else 'invalid') from None
    except (OSError, TimeoutError):
        raise Failure('upstream') from None
    require(len(raw) <= LIMIT)
    return json.loads(raw)


def rate(value):
    text = str(value)
    require(re.fullmatch(r'[0-9]{1,3}(?:\.[0-9]{1,8})?', text))
    require(Decimal('1') <= Decimal(text) < Decimal('200'))
    return text


def check_rows(rows, end):
    require(isinstance(rows, list) and 0 < len(rows) <= 30 * len(CURRENCIES))
    days = {c: set() for c in CURRENCIES}
    for r in rows:
        require(set(r) == {'date', 'currency', 'buy', 'sell'})
        period = date.fromisoformat(r['date'])
        require(period.isoformat() == r['date'] and 0 <= (end - period).days < 30)
        require(r['currency'] in days and period not in days[r['currency']])
        days[r['currency']].add(period)
        require(all(rate(r[k]) == r[k] for k in ('buy', 'sell')))
        require(Decimal(r['buy']) <= Decimal(r['sell']) <= Decimal(r['buy']) * Decimal('1.2'))
    # Detect truncated periods and disappearing currencies. Never fill gaps.
    for values in days.values():
        require(len(values) >= 8 and (end - max(values)).days <= 7)
    require(len(set(map(max, days.values()))) == 1)
    return max(days['CAD']).isoformat()


def normalize(doc, end):
    raw = doc['result']['data']['data_detail']
    require(isinstance(raw, list) and len(raw) <= 5000)
    rows = []
    for item in raw:
        if item['currency_id'] not in CURRENCIES:
            continue
        if not item['period'] and not item.get('buying_transfer') and not item.get('selling'):
            continue
        rows.append(dict(date=item['period'], currency=item['currency_id'],
                         buy=rate(item['buying_transfer']), sell=rate(item['selling'])))
    through = check_rows(rows, end)
    rows.sort(key=lambda row: (row['date'], row['currency']))
    return dict(through=through, observations=rows)


def verify(report):
    require(set(report) == {'status', 'checkedAt', 'lastSuccessAt', 'sample'})
    checked = datetime.strptime(report['checkedAt'], CLOCK)
    status, last, sample = report['status'], report['lastSuccessAt'], report['sample']
    require(status in STATES and (status == 'ok') == (last == report['checkedAt']))
    if sample is None:
        require(last is None and status != 'ok')
    else:
        accepted = datetime.strptime(last, CLOCK)
        require(accepted <= checked and set(sample) == {'through', 'observations'})
        end = accepted.replace(tzinfo=timezone.utc).astimezone(ZONE).date()
        require(check_rows(sample['observations'], end) == sample['through'])


def collect(now, token, previous, fetch=read_source):
    checked = now.astimezone(timezone.utc).strftime(CLOCK)
    end = now.astimezone(ZONE).date()
    if previous:
        verify(previous)
        require(previous['checkedAt'] < checked)
    sample = previous and previous['sample']
    last = previous and previous['lastSuccessAt']
    try:
        if not token.strip():
            raise Failure('missing')
        candidate = normalize(fetch(token.strip(), end - timedelta(days=29), end), end)
        require(not sample or candidate['through'] >= sample['through'])
        require(token.strip() not in json.dumps(candidate))
        sample, last, status = candidate, checked, 'ok'
    except Failure as failure:
        status = str(failure) if str(failure) in STATES[:-1] else 'invalid'
    except Exception:
        # Network and parser exception text may contain the original request.
        status = 'invalid'
    report = dict(status=status, checkedAt=checked, lastSuccessAt=last, sample=sample)
    verify(report)
    return report


def build_health(stage):
    path = stage / 'baht.json'
    if path.exists():
        report = json.loads(path.read_bytes())
        verify(report)
    else:
        report = dict(status='pending', checkedAt=None, lastSuccessAt=None, sample=None)
        path.write_text(json.dumps(report) + '\n')
    receipt = {k: report[k] for k in ('status', 'checkedAt', 'lastSuccessAt')}
    return dict(key=KEY, **receipt)


if __name__ == '__main__':
    path = ROOT / 'web/baht.json'
    old = json.loads(path.read_bytes()) if path.exists() else None
    if old and os.environ.get('GITHUB_EVENT_NAME') == 'push':
        verify(old)
        result = old
    else:
        result = collect(datetime.now(timezone.utc), os.environ.get(KEY, ''), old)
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps(result, separators=(',', ':')) + '\n')
        temp.replace(path)
    print('Bank of Thailand check', result['status'])
    if result['status'] != 'ok':
        if not os.getenv('GITHUB_OUTPUT'):
            raise SystemExit(1)
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            print('failed=true', file=output)
