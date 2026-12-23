"""Check the built app at its actual Pages subpath using deterministic data."""
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import csv, json, os, shutil, tempfile, threading
from datetime import date, datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
SLUG='bankrates'
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass


def thai_checks(page, url):
    now = datetime.now(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M:%SZ')
    policy = {'rate':1.25, 'date':'2020-01-01'}
    loans = [{'date':'2020-01-01','mlr':[6.35,8,6]}, {'date':'2020-01-02','mlr':[6.25,8,7]}]
    deposits = [{'date':'2020-01-02','term':[0,1.25,4,[0.5,1,3]]}]
    sample = {k:dict(data=v,checkedAt=now) for k,v in [('policy',policy),('loans',loans),('deposits',deposits)]}
    doc = dict(checkedAt=now,products=dict.fromkeys(sample,'ok'),status='ok',sample=sample)
    page.route('**/thailand.json', lambda route:route.fulfill(json=doc))
    try:
        page.goto(url+'#thailand')
        expect(page.locator('#thai-day')).to_have_value('2020-01-02')
        assert page.url.endswith('#thailand')
        expect(page.locator('#thai-policy')).to_contain_text('+25 bp')
        expect(page.locator('#thai-ranges')).to_contain_text('0.50% – 1.00%')
        expect(page.locator('#thai-ranges')).to_contain_text('3 banks')
        page.uncheck('#thai-positive')
        expect(page.locator('#thai-ranges')).to_contain_text('0.00% – 1.25%')
        expect(page.locator('#thai-ranges')).to_contain_text('4 banks')
        expect(page.locator('#thai-policy')).to_contain_text('+25 bp')
        page.check('#thai-positive')
        for width in (320,390,1280):
            page.set_viewport_size({'width':width,'height':880})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.select_option('#thai-day','2020-01-01')
        expect(page.locator('#thai-ranges')).to_contain_text('6.35% – 8.00%')
        expect(page.locator('#thai-ranges')).not_to_contain_text('0.50%')
        doc['products']['loans'] = doc['status'] = 'rejected'
        sample['loans']['checkedAt'] = '2020-01-02T12:00:00Z'
        page.reload()
        expect(page.locator('#thai-status.alert')).to_contain_text('Access rejected')
        expect(page.locator('#thai-status')).to_contain_text('2020-01-02 12:00 UTC')
        expect(page.locator('#thai-ranges')).to_contain_text('6.25%')
        sample['deposits']['data'][0]['term']=[3,1,1]
        page.reload()
        expect(page.locator('#thai-status')).to_contain_text('Could not verify')
        expect(page.locator('#thai-banks')).to_be_hidden()
        expect(page.locator('#plot')).to_be_visible()
    finally:
        page.unroute('**/thailand.json')

def world_checks(page, url):
    now=datetime.now(ZoneInfo('UTC')).strftime('%Y-%m-%dT%H:%M:%SZ')
    def row(rates):
        return dict(status='ok',checkedAt=now,lastSuccessAt=now,observations=rates)
    doc=dict(chile=row([['2020-01-01',3],['2020-01-02',2]]),
             turkiye=row([['2020-01-01',39],['2020-01-02',37],['2020-01-03',37]]),
             repo=row([['2019-12-10',36],['2020-01-03',37]]))
    page.route('**/international.json', lambda route:route.fulfill(json=doc))
    try:
        page.goto(url+'?rates=turkiye&day=2020-01-02#international')
        expect(page.locator('#world-gap')).to_have_text('+100 bp')
        page.locator('#world-widest').click()
        expect(page.locator('#world-gap')).to_have_text('+300 bp')
        assert 'day=2020-01-01' in page.url
        page.locator('#world-index').press('ArrowRight')
        expect(page.locator('#world-day')).to_have_value('2020-01-02')
        page.locator('#world-latest').click()
        expect(page.locator('#world-gap')).to_have_text('0 bp')
        page.reload()
        expect(page.locator('#world-day')).to_have_value('2020-01-03')
        expect(page.locator('#world-days')).to_contain_text('2 of 3 comparable days')
        page.locator('#world-change').click()
        expect(page.locator('#world-day')).to_have_value('2020-01-02')
        for width in (320,390,1280):
            page.set_viewport_size({'width':width,'height':880})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.select_option('#world-mode','chile')
        expect(page.locator('#world-gap')).to_have_text('+99.9 bp')
        page.select_option('#world-day','2020-01-01')
        expect(page.locator('#world-gap')).to_have_text('+200 bp')
        expect(page.locator('#world-b')).to_have_attribute('href','https://www.bankofcanada.ca/valet/observations/V39079/json?start_date=2020-01-01&end_date=2020-01-01')
        doc['chile'].update(status='rejected',lastSuccessAt='2020-01-02T12:00:00Z')
        page.reload()
        expect(page.locator('#world-status.alert')).to_contain_text('Access rejected')
        expect(page.locator('#world-gap')).to_have_text('+200 bp')
        doc['chile']['observations'][0][1]=None
        page.reload()
        expect(page.locator('#world-panel')).to_be_hidden()
        expect(page.locator('#world-status')).to_contain_text('Could not verify')
        page.select_option('#world-mode','turkiye')
        expect(page.locator('#world-panel')).to_be_visible()
    finally:
        page.unroute('**/international.json')


def main():
    with tempfile.TemporaryDirectory() as temporary:
        shutil.copytree(ROOT/'dist',Path(temporary)/SLUG)
        assets=Path(temporary)/'assets';assets.mkdir();(assets/'tool-metrics.js').write_text('')
        server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=temporary))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                raw=json.loads((ROOT/'dist'/'snapshot.json').read_text())
                latest=next((day,value) for day,value in reversed(list(zip(raw['dates'],raw['tracks']['FXUSDCAD']['data']))) if value is not None)
                static=browser.new_page(viewport={'width':390,'height':844},java_script_enabled=False)
                static.goto(f'http://127.0.0.1:{server.server_port}/{SLUG}/')
                day, rate = latest
                expect(static.locator('#hero-fx')).to_have_text(f'{rate:.4f}')
                expect(static.locator('#hero-fx-date')).to_contain_text(day)
                expect(static.locator('#valet-api strong')).to_have_text(f'{rate:.4f} CAD')
                expect(static.get_by_role('link',name=day,exact=True)).to_have_attribute('href', f'https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json?start_date={day}&end_date={day}')
                expect(static.locator('#valet-api a[href$="FXUSDCAD/json?recent=1"]')).to_have_count(1)
                static.close()
                page=browser.new_page(viewport={'width':1280,'height':900})
                errors=[];failed=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.on('console',lambda message:errors.append(message.text) if message.type=='error' else None)
                page.on('response',lambda response:failed.append(response.url) if response.status>=400 and response.url.startswith('http://127.0.0.1:') else None)
                pass
                response=page.goto(f'http://127.0.0.1:{server.server_port}/{SLUG}/')
                assert response.ok
                expect(page.locator('h1')).to_be_visible()
                expect(page.locator('#controls')).to_be_visible()
                expect(page.locator('.spark path')).to_have_count(3)
                before = [page.input_value('#'+k) for k in ['primary','comparison','from','through']]
                page.locator('#swap').click()
                assert [page.input_value('#'+k) for k in ['primary','comparison','from','through']] == [before[1],before[0],*before[2:]]
                page.locator('#swap').click()
                assert page.input_value('#primary')==before[0]
                today=datetime.now(ZoneInfo('America/Toronto')).date().isoformat()
                future=sorted(e['date'] for e in raw.get('calendar', {}).get('events', []) if e['date'] >= today)
                expect(page.locator('#policy-next')).to_have_text(future[0]+' · Bank of Canada' if future else 'No future date in the captured calendar')
                assert page.locator('#policy-changes tr').count() > 0
                expect(page.locator('#chart-title')).not_to_be_empty()
                page.locator('#inspect').fill('0')
                expect(page.locator('#selection')).not_to_be_empty()
                for width,height in [(1280,900),(390,844),(320,700)]:
                    page.set_viewport_size({'width':width,'height':height})
                    assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'), f'horizontal overflow at {width}px'
                assert not errors,errors
                assert not failed,failed
                page.goto(f'http://127.0.0.1:{server.server_port}/{SLUG}/canada-bond-yields.html')
                page.wait_for_function("document.querySelector('#primary').value === 'BD.CDN.2YR.DQ.YLD' && document.querySelector('#comparison').value === 'BD.CDN.10YR.DQ.YLD'")
                assert page.locator('link[rel="canonical"]').get_attribute('href') == 'https://coolcode.ca/bankrates/canada-bond-yields.html'
                page.goto(f'http://127.0.0.1:{server.server_port}/{SLUG}/canadian-prime-rate-history.html')
                expect(page.locator('#primary')).to_have_value('V39079')
                expect(page.locator('#comparison')).to_have_value('V80691311')
                expect(page.locator('#chart-title')).to_contain_text('Prime lending rate')
                expect(page.locator('link[rel="canonical"]')).to_have_attribute('href', 'https://coolcode.ca/bankrates/canadian-prime-rate-history.html')
                expect(page.locator('ul[aria-label="Latest observations"] a[href*="V80691311"]')).to_have_count(1)
                with page.expect_download() as download:
                    page.locator('#export').click()
                with Path(download.value.path()).open(newline="") as downloaded:
                    reader = csv.reader(downloaded)
                    assert next(reader)[1:] == ["V39079 (Percent)", "V80691311 (Percent)"]
                    values = [(date.fromisoformat(day), prime) for day, policy, prime in reader if policy]
                assert any(prime for _, prime in values) and any(not prime for _, prime in values)
                assert all(bool(prime) == (day.weekday() == 2) for day, prime in values)
                assert not errors, errors
                assert not failed, failed
                thai_checks(page, f'http://127.0.0.1:{server.server_port}/{SLUG}/')
                world_checks(page, f'http://127.0.0.1:{server.server_port}/{SLUG}/')
                assert not errors and not failed, (errors,failed)
                browser.close()
            print(SLUG+': subpath, interaction, JavaScript errors and mobile overflow checks passed')
        finally:server.shutdown();server.server_close()
if __name__=='__main__':main()
