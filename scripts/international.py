"""One bounded check per source. Never log response content, request URLs or keys."""
from datetime import date, datetime, timedelta, timezone
import gzip
from html import unescape
import io
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, build_opener
from zoneinfo import ZoneInfo

from thailand import ERRORS, Failure, NoRedirect, ensure, utc

STORE = Path(__file__).resolve().parents[1] / 'web/international.json'
KEYS = {'chile': 'BCCH_API_TOKEN', 'turkiye': 'TCMB_EVDS_API_KEY'}
SOURCES = (*KEYS, 'repo')
CL = 'F022.TPM.TIN.D001.NO.Z.D'
TR = 'TP.APIFON4'
REPO = ('https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB%2BEN/Main%2BMenu/'
        'Core%2BFunctions/Monetary%2BPolicy/Central%2BBank%2BInterest%2BRates/1%2BWeek%2BRepo')
LIMIT = 750_000
SPAN = timedelta(days=365)


def request(source, token, start, end):
    headers = {'Accept': 'application/json', 'Accept-Encoding': 'identity',
               'User-Agent': 'CoolCode BankRate Lab (+https://coolcode.ca/bankrates/)'}
    if source == 'chile':
        url = 'https://si3.bcentral.cl/SieteRestWS/SieteRestWS.ashx?' + urlencode({
            'token': token, 'function': 'GetSeries', 'timeseries': CL,
            'firstdate': start.isoformat(), 'lastdate': end.isoformat()})
    elif source == 'turkiye':
        headers['key'] = token
        url = ('https://evds3.tcmb.gov.tr/igmevdsms-dis/series=' + TR
               + f'&startDate={start:%d-%m-%Y}&endDate={end:%d-%m-%Y}&type=json')
    else:
        ensure(source == 'repo' and not token)
        headers['Accept'] = 'text/html'
        url = REPO
    req = Request(url, headers=headers)
    try:
        with build_opener(NoRedirect()).open(req, timeout=25) as reply:
            if reply.status != 200:
                raise Failure('upstream')
            raw = reply.read(LIMIT + 1)
    except HTTPError as error:
        code = error.code
        error.close()
        if code == 429:
            raise Failure('quota') from None
        if source in KEYS and code in (401, 403):
            raise Failure('rejected') from None
        raise Failure('upstream') from None
    except OSError:
        raise Failure('upstream') from None
    if not raw:
        raise Failure('upstream')
    ensure(len(raw) <= LIMIT)
    if raw.startswith(b'\x1f\x8b'):
        with gzip.GzipFile(fileobj=io.BytesIO(raw)) as archive:
            raw = archive.read(LIMIT + 1)
        ensure(0 < len(raw) <= LIMIT)
    if source == 'repo':
        return raw.decode('utf-8')
    message = raw[:2000].lower()
    if re.search(rb'quota|rate limit|too many requests|limite de consultas', message):
        raise Failure('quota')
    if re.search(rb'unauthori[sz]ed|invalid (api ?key|token)|forbidden|token (invalid|expir)', message):
        raise Failure('rejected')
    if raw.lstrip().startswith(b'<'):
        raise Failure('upstream')
    try:
        return json.loads(raw)
    except UnicodeDecodeError:
        # Chile also serves Latin-script series labels. Values, IDs, keys,
        # dates and the status codes used below must still match exactly.
        if source != 'chile' or not raw.lstrip().startswith(b'{'):
            raise
        return json.loads(raw.decode('latin-1'))


def rate(text):
    value = str(text).strip().replace(',', '.')
    ensure(re.fullmatch(r'-?\d{1,3}(?:\.\d{1,10})?', value))
    number = float(value)
    ensure(-10 <= number <= 250)
    return number


def chile_diagnostic(data):
    """Fixed labels only. The source can echo personal information on errors."""
    if not isinstance(data, dict):
        return 'wrong-envelope'
    if data.get('Codigo') not in (0, '0'):
        if 'Codigo' not in data:
            return 'missing-code'
        if re.search('fecha|date', str(data.get('Descripcion')), re.I):
            return 'date-range'
        if re.search('serie|series', str(data.get('Descripcion')), re.I):
            return 'series-refused'
        return 'provider-error'
    series = data.get('Series')
    if not isinstance(series, dict):
        return 'missing-series'
    if series.get('seriesId') != CL:
        return 'wrong-series' if series.get('seriesId') else 'missing-id'
    rows = series.get('Obs')
    if not isinstance(rows, list):
        return 'missing-rows'
    if not all(isinstance(r, dict) and {'value','statusCode','indexDateString'} <= r.keys() for r in rows):
        return 'row-shape'
    if any(r['statusCode'] not in ('OK', 'ND') for r in rows):
        return 'unknown-blank' if all(r['value'] in ('','NaN',None) for r in rows if r['statusCode'] not in ('OK','ND')) else 'unknown-status'
    if any(r['statusCode'] == 'ND' and r['value'] not in ('','NaN',None) for r in rows):
        return 'nonempty-missing'
    try:
        for r in rows:
            datetime.strptime(r['indexDateString'], '%d-%m-%Y')
    except (ValueError, TypeError):
        return 'date-format'
    try:
        for r in rows:
            if r['value'] not in ('','NaN',None):
                rate(r['value'])
    except (ValueError, TypeError):
        return 'number-format'
    if len(rows) != len({r['indexDateString'] for r in rows}):
        return 'duplicate-dates'
    return 'rows-present'


def daily(source, data, start, end):
    if source == 'chile':
        if data.get('Codigo') not in (0, '0'):
            if re.search(r'token|clave|credencial|usuario|password|access|authoriz', str(data.get('Descripcion')), re.I):
                raise Failure('rejected')
            raise Failure('invalid')
        ensure(data['Series']['seriesId'] == CL)
        rows, day_key, value_key = data['Series']['Obs'], 'indexDateString', 'value'
    else:
        ensure(source == 'turkiye')
        rows, day_key, value_key = data['items'], 'Tarih', TR.replace('.', '_')
        if 'totalCount' in data:
            ensure(int(data['totalCount']) == len(rows))
    ensure(isinstance(rows, list) and 0 < len(rows) <= (end - start).days + 1)
    seen, values = set(), []
    for row in rows:
        day = datetime.strptime(row[day_key], '%d-%m-%Y').date()
        ensure(start <= day <= end and day not in seen)
        seen.add(day)
        value = row[value_key]
        if source == 'chile':
            if row['statusCode'] in ('ND','NA','N/D'):
                ensure(value in (None, 'NaN', ''))
                continue
            ensure(row['statusCode'] == 'OK')
            if value in ('','NaN',None):
                continue
        elif value in (None, ''):
            continue
        values.append([day.isoformat(), rate(value)])
    return sorted(values)


def repo_changes(html, start, end):
    """Use only dated Lending entries in the official CBRT one-week table."""
    ensure(re.search(r'<title>\s*TCMB - 1 Week Repo\s*</title>', html, re.I))
    tables = re.findall(r'<table\b[^>]*id="midTable"[^>]*>(.*?)</table>', html, re.S | re.I)
    ensure(len(tables) == 1)
    rows = [[unescape(re.sub('<[^>]*>', '', c)).strip()
             for c in re.findall(r'<t[dh]\b[^>]*>(.*?)</t[dh]>', row, re.I | re.S)]
            for row in re.findall(r'<tr\b[^>]*>(.*?)</tr>', tables[0], re.I | re.S)]
    ensure(rows[0] == ['DATE', 'Borrowing', 'Lending'])
    result = []
    for cells in rows[1:]:
        if not any(cells):
            continue
        day, borrowing, lending = cells
        when = datetime.strptime(day, '%d.%m.%Y').date()
        ensure(borrowing == '-' and (not result or result[-1][0] < when.isoformat()))
        if when > end:
            continue
        if when <= start:
            result.clear()
        result.append([when.isoformat(), rate(lending)])
    return result


def window(source, stamp):
    end = utc(stamp).astimezone(ZoneInfo('America/Santiago' if source == 'chile' else 'Europe/Istanbul')).date()
    return end - SPAN, end


def validate(source, row):
    ensure(set(row) == {'status', 'checkedAt', 'lastSuccessAt', 'observations'})
    ensure(row['status'] in (*ERRORS, 'ok'))
    success = row['lastSuccessAt']
    checked = utc(row['checkedAt'])
    ensure((row['status'] == 'ok') == (success == row['checkedAt']))
    observations = row['observations']
    if not success:
        ensure(success is None and observations == [])
        return
    ensure(utc(success) <= checked)
    start, end = window(source, success)
    ensure(isinstance(observations, list) and 1 <= len(observations) <= SPAN.days + 1)
    previous = None
    for index, (day, value) in enumerate(observations):
        d = date.fromisoformat(day)
        ensure(d.isoformat() == day and d <= end and (not previous or previous < d))
        ensure(type(value) in (float, int) and rate(value) == value)
        if source == 'repo' and index == 0:
            ensure(d <= start)
        else:
            ensure(d >= start)
        previous = d
    if source != 'repo':
        ensure(len(observations) >= 180)
        dates = [start] + [date.fromisoformat(d) for d, _ in observations] + [end]
        ensure(all((b - a).days <= 14 for a, b in zip(dates, dates[1:])))
        if (end - dates[-2]).days > 9:
            raise Failure('upstream')


def collect(source, token, now, previous=None, fetch=request):
    stamp = now.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    if previous:
        validate(source, previous)
        ensure(previous['checkedAt'] < stamp)
    stage = 'request'
    try:
        if source in KEYS and not token:
            raise Failure('missing')
        start, end = window(source, stamp)
        data = fetch(source, token, start, end)
        stage = 'decode'
        if source == 'chile':
            stage = chile_diagnostic(data)
        rows = repo_changes(data, start, end) if source == 'repo' else daily(source, data, start, end)
        stage = 'coverage' if len(rows) >= 180 else 'limited-history'
        result = dict(status='ok', checkedAt=stamp, lastSuccessAt=stamp, observations=rows)
        validate(source, result)
        stage = 'history'
        if token:
            ensure(token not in json.dumps(result))
        if previous and previous['observations']:
            ensure(rows[-1][0] >= previous['observations'][-1][0])
            prior = {day for day, _ in previous['observations'] if day >= start.isoformat()}
            ensure(prior <= {day for day, _ in rows})
        return result
    except Failure as error:
        status = str(error) if str(error) in ERRORS else 'invalid'
    except Exception as exc:
        if stage == 'request':
            if isinstance(exc, json.JSONDecodeError):
                stage = 'malformed-json' if exc.doc.lstrip().startswith('{') else 'non-json'
            elif isinstance(exc, UnicodeError):
                stage = 'encoding'
            elif isinstance(exc, ValueError):
                stage = 'request-format'
            elif isinstance(exc, OSError):
                stage = 'transport'
            else:
                stage = 'request-exception'
        status = 'invalid'
    if status == 'invalid':
        print('Rate validation stage', stage)
    return dict(status=status, checkedAt=stamp, lastSuccessAt=(previous or {}).get('lastSuccessAt'),
                observations=(previous or {}).get('observations', []))


def health(doc):
    ensure(set(doc) == set(SOURCES))
    for name in SOURCES:
        validate(name, doc[name])
    return [dict(key=key, **{k: doc[name][k] for k in ('status', 'checkedAt', 'lastSuccessAt')})
            for name, key in KEYS.items()]


def main():
    previous = json.loads(STORE.read_bytes()) if STORE.exists() else {}
    if previous:
        health(previous)
    doc = {}
    for name in SOURCES:
        prior = previous.get(name)
        if prior and prior['status'] == 'ok' and os.getenv('GITHUB_EVENT_NAME') == 'push':
            doc[name] = prior
        else:
            token = os.getenv(KEYS[name], '').strip() if name in KEYS else ''
            doc[name] = collect(name, token, datetime.now(timezone.utc), prior)
    health(doc)
    STORE.write_text(json.dumps(doc, separators=(',', ':')) + '\n')
    for name, record in doc.items():
        print(name, record['status'], record['checkedAt'], len(record['observations']))
    if any(record['status'] != 'ok' for record in doc.values()):
        if not os.getenv('GITHUB_OUTPUT'):
            raise SystemExit(1)
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            print('failed=true', file=f)


if __name__ == '__main__':
    main()
