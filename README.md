# BankRate Lab

<!-- coolcode:guide -->
Compare Canadian policy, prime and bond rates or export daily exchange rates. Open Chile & Türkiye, choose Türkiye and select Largest gap to find when the average cost of central bank funding differed most from the one-week repo rate. Switch to Chile to compare policy targets with Canada on shared dates. Try Thai bank rates for daily lending and deposit ranges.
<!-- /coolcode:guide -->

[Open BankRate Lab](https://coolcode.ca/bankrates/) to compare Bank of Canada daily and weekly observations. Explore the overnight policy target, prime lending rate, Bank Rate, 2-, 5- and 10-year Government of Canada benchmark yields, and CAD exchange rates for USD, EUR, GBP and JPY. Each view has a date range, keyboard-accessible date inspector, tabular data, a shareable URL, and raw observation CSV export. The official policy calendar shows the next explicitly scheduled decision, and an observation-change table identifies movements in the target series.

The [Valet API example](https://coolcode.ca/bankrates/#valet-api) links to both the newest USD/CAD observation and the exact day shown in the saved edition. The first screen renders the latest captured values and observation dates at build time.

The rate controls read static same-origin JSON snapshots. The chart groups rates and exchange rates by units. Indexed FX rebases each series to its first available observation within the chosen date range. The CSV retains the original CAD exchange rates. Empty observations remain blank in exported data.

For the forecast behind a decision, [Policy Rate Scorecard](https://coolcode.ca/scorecard/) compares earlier public survey medians with the announced overnight target.

## Thailand

[Compare Thai and Canadian policy rates](https://coolcode.ca/bankrates/#thailand) on the Thai announcement date. A negative difference means Thailand's rate was lower. The gap is expressed in basis points, with 100 basis points per percentage point. Canada’s overnight target must have a published observation on that exact calendar date. No earlier value is carried forward. Policy announcements can precede effective dates.

Choose a reporting day for the commercial bank ranges. The [Bank of Thailand Interest Rates API](https://portal.api.bot.or.th/portal/catalogue-products/interest-rates-1) supplies the latest policy decision and up to 14 calendar days of commercial bank rates. The reporting window ends on the check date in Bangkok. The collector uses three requests per refresh.

* PolicyRate v3 gives the [policy rate](https://www.bot.or.th/en/our-roles/monetary-policy/mpc-publication/policy-interest-rate.html) and announcement date.
* LoanRate v2 gives the minimum lending, retail and overdraft reference rates. Each range spans the lowest and highest reported values for that measure on that day.
* DepositRate v2 gives rates for individual depositors. The 12-month range uses the lowest minimum and highest maximum among banks reporting both.

The default view counts positive rates only. Both deposit endpoints must be positive for a bank to qualify. Clear the filter to include all complete reports. A reported zero alone does not establish that a bank offers that rate. Each saved range starts with the full minimum, maximum and bank count. Where the minimum is zero or below, the fourth item gives the same three statistics for the positive subset, or null if none qualify. The policy comparison is independent of this filter.

Counts are specific to each measure. The build trims bank names to check for duplicate reports, discards the names after aggregation and excludes missing observations. Only dates, rate summaries, counts and fixed diagnostic labels are retained. Coverage can vary across days. The rates are annual percentages. A contract may differ from a posted rate. See the [official daily tables](https://www.bot.or.th/en/statistics/interest-rate.html) and [BOT API terms](https://portal.api.bot.or.th/terms).

The weekday Pages workflow uses the Interest Rates Plan token stored in this repository’s `BOT_RATES_TOKEN` Actions secret. The [Thai interest rate summary](https://coolcode.ca/bankrates/thailand.json) feeds this page. [FX Receipt](https://coolcode.ca/fxreceipt/baht/) maintains its own separate Exchange Rates subscription. Browser requests use published data only.

Run **Build and publish to GitHub Pages** on main to retry a failed check. The [check results](https://coolcode.ca/bankrates/api-health.json) show the credential name and the last successful check. Thai interest rate checks preserve the previous data separately for each unavailable series. The overall interest rate check passes only when all three series validate.

## Chile and Türkiye

[Compare the rate gaps](https://coolcode.ca/bankrates/#international) using the day selector or arrow keys on the chart slider. Each bar is one comparable day. Chile and Canada need observations on the same date. For Türkiye, match each funding observation with the one-week repo rate in effect that day. Select **Largest gap** for the most recent day with the largest absolute difference. For example, a funding cost of 39% and a policy rate of 36% give (39 − 36) × 100 = +300 basis points. [Inspect that pair on 22 December 2026](https://coolcode.ca/bankrates/?rates=turkiye&day=2026-12-22#international) while it remains in the rolling sample. A shared link reports when its day is no longer covered.

The weekday **Build and publish to GitHub Pages** workflow uses two additional GitHub Actions repository secrets. To retry, dispatch it on main. Do not submit credentials through a website form or place them in a file. The public [source checks](https://coolcode.ca/bankrates/api-health.json) retain only key names, dates and fixed status codes. A code push preserves a successful check. A manual or scheduled run queries each provider once.

* `BCCH_API_TOKEN` is the [Banco Central de Chile BDE token](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/acceso_api_en.html) for [daily monetary policy target F022.TPM.TIN.D001.NO.Z.D](https://si3.bcentral.cl/Search/Buscar/Index/?st=F022.TPM.TIN.D001.NO.Z.D). Banco Central de Chile owns the original information. CoolCode alone owns and is responsible for this adaptation. [BDE terms](https://si3.bcentral.cl/estadisticas/Principal1/Web_Services/terminos_condiciones_en.html).
* `TCMB_EVDS_API_KEY` is the [Central Bank of the Republic of Türkiye EVDS3](https://evds3.tcmb.gov.tr/) API key. TP.APIFON4 measures the weighted average cost of central bank funding. It can differ from the [one-week repo policy rate](https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB%2BEN/Main%2BMenu/Core%2BFunctions/Monetary%2BPolicy/Central%2BBank%2BInterest%2BRates/1%2BWeek%2BRepo), which comes from the public Lending column. English labels are CoolCode’s own. [EVDS terms](https://evds3.tcmb.gov.tr/igmevdsms-dis/documents/showDocument?docId=21) and [CBRT terms](https://www.tcmb.gov.tr/wps/wcm/connect/EN/TCMB%2BEN/Bottom%2BMenu/Other/Disclaimer) apply.

The [saved edition](https://coolcode.ca/bankrates/international.json) covers 365 days before each local check date through that date. It retains the first applicable Turkish policy setting and subsequent effective changes. Missing daily observations are omitted. **Previous change** steps back to the last different gap’s first day, falling back to the first day if no prior change is visible. Each source has its own status and last successful retrieval time. If a response loses a previously reported observation within the window, fails validation or becomes unavailable, the previous dated series is kept and the workflow flags failure after publication.

## Build

```sh
python3 scripts/build.py
python3 -m http.server 8080 --directory dist
```

The Python 3.11+ build uses only the standard library. It fetches [Valet](https://www.bankofcanada.ca/valet-api-how-to/) without a key, validates the expected series and units, and stages the deployment only after data is usable. Use `--input FILE` for a saved Valet JSON response obtained with the series and start date configured in `scripts/build.py`. All asset paths are relative for GitHub Pages. The site labels the snapshot build date and the date of each overview observation. Older saved Valet responses can still be built offline with the original nine series. The prime-rate page labels the missing observation in that case.

Data source: Bank of Canada. Original observations are reorganized and plotted in an independent browser tool. See the [Bank of Canada terms](https://www.bankofcanada.ca/terms/) and links to the respective series and methodology in the app.

## Regression checks

Pull requests that change code run logic tests and Chromium checks at this tool’s
Pages subpath, including a real control interaction and 320/390-pixel layouts.
Documentation-only pull requests skip this workflow. Publication waits for the
same checks. Test data stays in a separate job and is never packaged for Pages.

```sh
node --test tests/*.test.mjs
python3 tests/build_fixture.py
python3 -m pip install -r tests/browser-requirements.txt
python3 -m playwright install chromium
python3 tests/browser_smoke.py
```

<!-- schedule-reliability -->
## Schedule reliability

Public GitHub repositories can have scheduled workflows disabled after 60 days of inactivity. A separate weekly [schedule guard](.github/workflows/schedule-guard.yml) calls GitHub's enable-workflow API for an explicit list of refresh workflows and itself. It can restore workflows disabled for inactivity, preserves manually disabled workflows, and runs independently of collection failures.

This is an interim mitigation, not a scheduling guarantee: GitHub does not document active-workflow renewal as a permanent exemption, and scheduled runs can be delayed or dropped. The independent CoolCode watchdog supplements GitHub schedules and exposes collector failures separately from watchdog-service health. The guard does not collect data, create dummy commits, or change source/check timestamps; successful collection and published data freshness still need monitoring.
<!-- /schedule-reliability -->

## Policy calendar and payment scenarios

The online build reads the explicitly dated schedule tables on the Bank of Canada policy-rate page. `snapshot.json.calendar.checked_at` records the successful calendar retrieval separately. If no future date remains, the app says so rather than projecting an eight-meeting pattern. Dates may change. An offline `--input` build contains no captured calendar and links to the publisher.

The target-change table lists the first daily observation at a different rate, preserving its date rather than treating it as the press-release date. Unchanged meetings are not included. The Bank of Canada publishes [weekly prime lending rates](https://www.bankofcanada.ca/rates/banking-and-financial-statistics/posted-interest-rates-offered-by-chartered-banks/) with observations dated Wednesdays (Valet V80691311). Lenders set their individual prime rates. Follow Renewal Bench for monthly payment scenarios using **your own contractual rates**; no one-for-one relationship between policy changes and lender pricing is assumed.

## Expand or customize

`SERIES` and `START` in `scripts/build.py` control accepted Valet series and coverage. Add a labelled rates/FX series and validate its official units; the selectors derive options dynamically. The calendar parser is in `scripts/calendars.py`. Refresh with the existing weekday workflow or manual Run workflow. The schedule, watchdog target and metrics identity remain unchanged.

## Ready-to-use examples

- [Bank of Canada Policy Rate History](https://coolcode.ca/bankrates/policy-rate-history.html). See the target overnight rate and the dates it changed. The chart opens to twelve months of policy rates. Change the time range to see earlier decisions or export the daily observations.
- [Canadian 2-Year and 10-Year Government Bond Yields](https://coolcode.ca/bankrates/canada-bond-yields.html). Compare the two-year and ten-year benchmark yields on the same dates. The chart shows annual percentage yields. Use the table for individual observations and the export for longer comparisons.
- [Canadian Prime Rate and Bank of Canada Policy Rate History](https://coolcode.ca/bankrates/canadian-prime-rate-history.html). Compare weekly prime observations and daily policy targets from 2017 onward. The latest observations link to the Bank of Canada source for their individual dates.
