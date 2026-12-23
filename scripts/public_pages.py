"""Build working, directly linkable views of the tool from its page template."""
from html import escape
import json
import re

from urllib.parse import parse_qs, urlencode

from search_metadata import add_search_metadata


def latest_value(data, key):
    series = data["tracks"][key]["data"]
    index = next(i for i in range(len(series) - 1, -1, -1) if series[i] is not None)
    return data["dates"][index], series[index]


def valet_example(observed, rate):
    base = "https://www.bankofcanada.ca/valet/observations/FXUSDCAD/json"
    dated = base + "?" + urlencode({"start_date": observed, "end_date": observed})
    return f'''<section class="policy-context api-example" id="valet-api" aria-labelledby="api-title">
      <h2 id="api-title">Get USD/CAD from the Bank of Canada API</h2>
      <p>Open this GET request in a browser or use it in a script. <code>FXUSDCAD</code> gives Canadian dollars per US dollar. <code>recent=1</code> requests the newest published observation.</p>
      <p><a href="{base}?recent=1"><code>{base}?recent=1</code></a></p>
      <p>In the saved observation for <a href="{escape(dated, quote=True)}">{observed}</a>, one US dollar averaged <strong>{rate:.4f} CAD</strong>. In the JSON response, <code>observations[0].d</code> is the date and <code>observations[0].FXUSDCAD.v</code> holds the rate as a string.</p>
      <p>For interest rates, replace <code>FXUSDCAD</code> with <a href="https://www.bankofcanada.ca/valet/observations/V39079/json?recent=1"><code>V39079</code> for the overnight target</a>. That series is measured in percent. Use <code>start_date</code> and <code>end_date</code> for a date range.</p>
      <p><a href="https://www.bankofcanada.ca/valet-api-how-to/">Official Valet API guide</a> · <a href="https://coolcode.ca/fxreceipt/">Compare a card charge with the Bank’s daily exchange rate</a></p>
    </section>'''


def public_records(data, case):
    params = parse_qs(case["value"])
    keys = params["series"] + params.get("compare", [])
    rows = []
    for key in keys:
        if key == "V80691311" and key not in data["tracks"]:
            rows.append('<li>Prime lending rate unavailable in this saved edition.</li>')
            continue
        series = data["tracks"][key]
        observed, value = latest_value(data, key)
        query = urlencode({"start_date": observed, "end_date": observed})
        source = f"https://www.bankofcanada.ca/valet/observations/{key}/json?{query}"
        rows.append(f'<li>{escape(series["label"])} · <a href="{escape(source, quote=True)}">'
                    f'{value:.2f}% on {escape(observed)}</a></li>')
    return '<ul aria-label="Latest observations">' + "".join(rows) + '</ul>'


def publish_pages(stage, page, tool, data):
    # Offline builds can have no saved check yet. Never substitute sample rates.
    from thailand import KEY, health
    import international
    thai = stage / "thailand.json"
    if thai.exists():
        checks = health(json.loads(thai.read_bytes()))
    else:
        thai.write_text('{"status":"pending"}\n')
        checks = [dict(key=KEY, status="pending", checkedAt=None, lastSuccessAt=None)]
    world = stage / "international.json"
    if world.exists():
        checks.extend(international.health(json.loads(world.read_bytes())))
    else:
        world.write_text('{"status":"pending"}\n')
        checks.extend(dict(key=k, status="pending", checkedAt=None, lastSuccessAt=None)
                      for k in international.KEYS.values())
    (stage / "api-health.json").write_text(json.dumps(checks) + "\n")
    cases = json.loads((stage / "use-cases.json").read_text(encoding="utf-8"))
    for name, key in (("policy", "V39079"), ("bond", "BD.CDN.5YR.DQ.YLD"), ("fx", "FXUSDCAD")):
        observed, value = latest_value(data, key)
        formatted = f"{value:.4f}" if name == "fx" else f"{value:.2f}%"
        page = page.replace(f"<!-- {name}-value -->", formatted)
        page = page.replace(f"<!-- {name}-date -->", " · " + observed)
    page = page.replace("<!-- snapshot-date -->", "Snapshot built " + data["built"][:10] + " UTC")
    for case in cases:
        filename = case["slug"] + ".html"
        preset = {**tool, "title": case["title"], "url": tool["url"] + filename,
                  "description": case["description"]}
        title = escape(case["title"])
        summary = escape(case["description"])
        result = re.sub(r"<title>.*?</title>", lambda _: "<title>" + title + " · CoolCode</title>", page, count=1)
        result = re.sub(r"(<h1\b[^>]*>).*?</h1>", lambda m: m[1] + title + "</h1>", result, count=1, flags=re.S)
        result = re.sub(r'<meta name="description" content="[^"]*">', lambda _: '<meta name="description" content="' + summary + '">', result, count=1)
        result = re.sub(r"<body(?=[ >])", lambda _: '<body data-' + case["setting"] + '="' + escape(case["value"]) + '"', result, count=1)
        result = result.replace("<!-- case-context -->", '<p class="case-context">' + summary + ' <a href="./">Open the full tool</a></p>' + public_records(data, case))
        (stage / filename).write_text(add_search_metadata(result, preset), encoding="utf-8")
    page = page.replace("<!-- root-api-example -->", valet_example(*latest_value(data, "FXUSDCAD")))
    (stage / "index.html").write_text(add_search_metadata(page, tool), encoding="utf-8")
