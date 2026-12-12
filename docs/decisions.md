2026-12-09  Blank volume on a trading day = no trade (vol_used = 0). Confirmed by user.
2026-12-09  Positive volume is in shares. Volume multiplier label not applied. Basis: value/volume check against company snapshot; same stock carries multipliers of 1,000 and 1,000,000 on adjacent days.
2026-12-09  Trading calendar = stock-file days with positive volume, Mon–Fri. All-Share index used as cross-check from 2012.
2026-12-09  Index gap on 18 Oct 2013 (59 stock symbols trade, index has no row). Calendar kept; stock file treated as complete for that date.
2026-12-09  19 May 2025 kept as trading day. Only 3 symbols traded; verify against NGX records.
2026-12-09  Pre-2012 calendar derived from stock file only. Unverified against an index.
2026-12-09  Missing rows within listing span: vol_used NULL, not zero. Treatment in filters open.
2026-12-09  Known issue: blank-row count jumps from 31 Jul 2024. Flagged post_blank_break. Check against source before freezing zero-volume filter.
2026-12-10  Shares Outstanding in the stock file is a constant (one value per symbol across 2000-2025). Treated as a 2025 snapshot, not history. Market cap and turnover built from it are invalid before the snapshot date.
2026-12-10  UCAP: bonus 2-for-1 (ex 1 Aug 2024) not reflected in shares. Shares remain 18bn in file; post-bonus count is 54bn. Any UCAP turnover across the bonus needs a separate share series.
2026-12-10  Size factor excluded from the benchmark unless historical share counts are    collected from NGX notices. Benchmark uses price-based characteristics (momentum, liquidity) only.
2026-12-10  Turnover filters use volume divided by share counts from corporate-action notices, or are dropped.
2026-12-11  Stock-file universe is survivor-only. NGX delisted list contains 100+
            names within 2000-2025, none in the file. Return and liquidity results
            are biased, most strongly for illiquid firms delisted by NSE (2008-2016).
2026-12-11  ASI used as the market benchmark (exchange-maintained, not survivor-biased).
            Equal-weight file universe is NOT used as a benchmark.
2026-12-11  Company snapshot date is before 28 Jul 2025 (MRS delisted then, yet on the
            list). "Current listing" = listed on snapshot date. Snapshot date unknown.
2026-12-11  2012 entrants: 68 first seen in 2012; 37 of 42 dated entrants listed before
            2012. Vendor history start, not an onboarding wave.
2026-12-11  NB and CILEASING: investing.com files used to extend past the 5,000-row cap
            if overlap test passes (see 06).

2026-12-11  Evaluation sample starts Jan 2015. Lowest month-end count from 2015 is 21
            (2016, 2019), so the pre-registered minimum of 20 is met in every month.
            2013 and 2014 are excluded: minimum 7 and 17. Burn-in (no_feat) explains
            most of their gap, not the history rule.
2026-12-11  Evaluation ends at April 2025 month-end. May 2025 has no forward return.
2026-12-11  ADTV threshold sensitivity is required: 2016 and 2019 have a margin of one
            name. Report results at N5m (primary) and at N2.5m and N10m (sensitivity).         
2026-12-11  Market leg enters the evaluation (alpha, beta), not the prediction.
            Cross-sectional models rank on characteristics only.
2026-12-11  Sparse benchmark: monthly momentum quintile long-short on mom_12_1,
            equal weight, in-universe names, minimum 20 names per month.
2026-12-11  Reported results are GROSS of costs until the NGX cost schedule is built.
            Net-of-cost results are a blocking requirement before any claim is made.
2026-12-11  Target sample: Jan 2015 to Feb 2025 month-ends, Nov 2017 and Nov 2018 excluded.
2026-12-11  January 2015 index return (-14.70%) verified against the daily file; NGX
            monthly report still to check.               
2026-12-11  Trading costs: dated schedule, built from NGX market structure pages (Wayback
            captures), SEC circulars, Finance Acts/FIRS notices, and dealing-member
            contract notes. Brokerage: range 0.75-1.35% (low/central/high). Schedule
            changed within the sample (2018: NSE 0.5%, CSCS 0.36%, VAT 5%; current: NSE
            0.3%, CSCS 0.3%, VAT 7.5%).
2026-12-11  Reported results remain gross until cost_schedule.csv is built and applied.
2026-12-11  January 2015 index return (-14.70%) confirmed by an external fact sheet
            (ASI 29,562, 31 Dec 2014 level 34,657.15). Record the sheet's title and date.
2026-12-11  2013 year-end implied by the 2014 change (-16.14%): about 41,330. To confirm
            against the raw file.
2026-12-11  Market-wide turnover check: NGX reports Jan 2015 turnover of N189.72bn and
            Dec 2014 of about N258bn (implied). Panel comparison in 10b before any
            liquidity result is reported.
