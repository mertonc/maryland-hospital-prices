# Maryland Hospital Prices

What Maryland hospitals publish in their price transparency files, how much the
price of the same procedure varies by payer, and which hospitals meet the 2026
CMS requirements.

**Status:** first results published December 2026. All 38 hospitals fetched and
parsed (118 million prices); three findings below; dbt models and a dashboard
are next.

## The question

Maryland is the only state with all-payer hospital rate setting (HSCRC). In
theory every payer pays the same rate for the same service at the same
hospital. The machine-readable files hospitals now have to publish let us check
whether that holds, and by how much it doesn't.

## The data

Every US hospital must publish a machine-readable file (MRF) of its standard
charges, and a pointer to it at `https://<domain>/cms-hpt.txt`. Twelve
Maryland health systems list 55 locations between them; 38 are Maryland
acute-care hospitals and in scope. See [`data/README.md`](data/README.md) for the
provenance file, what was excluded and why, and the quirks found on the first
pass.

Files run from tens of megabytes to gigabytes and come in two layouts (payer
in the column name, or payer in a column). Nothing here loads a whole file
into memory.

## Method

One row is one price:

> one hospital, one code, one code type, one setting, one billing class,
> one payer, one plan, one rate type.

| column | notes |
| --- | --- |
| `hospital_name`, `hospital_ein` | EIN from the CMS filename convention, null when the filename carries something else |
| `code`, `code_type` | CPT, HCPCS, MS-DRG, RC… a source row with several codes becomes several tidy rows |
| `setting`, `billing_class` | inpatient / outpatient; professional / facility |
| `payer_name`, `plan_name` | null for hospital-wide rates; payer names canonicalised |
| `rate_type` | `gross`, `discounted_cash`, `negotiated`, `estimated`, `min`, `max` |
| `rate_dollar`, `rate_percent` | kept separate; a percent-of-charges contract is not a dollar amount |
| `contracting_method` | fee schedule, case rate, per diem, percent of charges, capitation, other |
| `last_updated_on`, `source_file` | provenance on every row |

A blank rate means no contract with that payer, never zero.

`estimated` is the hospital's own dollar estimate of the allowed amount, which
CMS asks for when a contract is an algorithm or percentage. Frederick Health
reports its HSCRC all-payer rate *only* there, with `negotiated_dollar` blank,
so it is kept as its own rate type rather than folded into `negotiated`.

The grain holds per chargemaster item. One CPT code can appear on many items
(Shady Grove lists 15 items on 99213); `description` tells them apart, and
analysis aggregates by code.

```
data/seeds.csv ──discover──▶ data/sources.csv ──fetch──▶ data/raw/*.csv|zip
                                                               │
                                                             parse  (streaming)
                                                               ▼
                                                    data/interim/*.parquet
                                                               │
                                                            sample
                                                               ▼
                                                    data/sample/charges_sample.csv
```

## Results

Based on 118,021,104 prices from all 38 hospitals, files fetched 15 to 16
September 2026. Every number below is rebuilt by `analysis/build_results.py`
into [`reports/tables/`](reports/tables/).

### 1. Payer-specific prices stay within 12% of list price in 99.96% of cases

![Payer price as a share of list price, by health system](reports/figures/payer_vs_list.png)

Nineteen hospitals publish payer-specific prices for hospital services, 70.8
million of them. **99.96% fall between 88% and 100% of the same hospital's own
list price** for the same item, and 61% are exactly the list price.

The differences that do exist are small and regular:

| System | What the file shows |
| --- | --- |
| MedStar (7 hospitals) | Every payer at exactly 100% of list. Each file carries about 6.1 million payer rows that all repeat the list price. |
| Johns Hopkins (4) | Two values only: 92.3% for Medicare, Medicaid and their managed plans, 100% for everyone else. |
| Holy Cross (2) | 74% of prices at 98%, 9% at 99%, the rest between 88% and 94%. |
| Six single-line hospitals | One "All Payers" price equal to the list price. |

92.3% is list price less 7.7%, which matches the discount Maryland's rate
regulator (HSCRC) sets for public payers. The 98% tier looks like a
prompt-payment discount of 2%. The 0.04% outside the band is 26,874 rows at one
Holy Cross hospital.

The rule covers hospital fees only. Doctor fees are not rate-regulated, and it
shows: at GBMC, 95% of payer prices for professional fees fall below 88% of
list, most of them near half.

### 2. List prices for the same procedure vary two to five times between hospitals

![List price by hospital for 20 common procedures](reports/figures/price_spread.png)

A payer pays the same as every other payer inside one hospital, but each
hospital has its own state-approved rates. For 20 common outpatient procedures:

| Procedure | Lowest | Median | Highest | 90th vs 10th percentile hospital |
| --- | ---: | ---: | ---: | ---: |
| ECG tracing (93005) | $24 | $57 | $241 | 5.0x |
| MRI brain (70551) | $252 | $556 | $1,764 | 3.2x |
| CT head (70450) | $53 | $103 | $278 | 2.6x |
| Clinic visit, level 3 (99213) | $119 | $217 | $380 | 2.5x |
| ER visit, level 4 (99284) | $401 | $555 | $1,004 | 1.6x |
| Comprehensive metabolic panel (80053) | $25 | $39 | $124 | 1.6x |

Imaging varies most, lab work and ER visits least. Two hospitals in the same
system that share a tax ID, UM Shore at Cambridge and at Easton, list a CT of
the head at $53 and $278. All 20 procedures are in
[`price_spread_by_procedure.csv`](reports/tables/price_spread_by_procedure.csv).

These are list prices for the hospital's fee and leave out the doctor's
separate bill. Where a hospital lists several lines under one code, variants
(both sides, limited study, hourly add-ons) are dropped and the highest
remaining line is used. The headline compares the 90th and 10th percentile
hospital so that one odd line cannot set it.

### 3. Four ways hospitals are publishing one regulation

![How 38 hospitals report payer prices](reports/figures/disclosure.png)

| How payer prices are reported | Hospitals | Systems |
| --- | ---: | --- |
| Prices that differ by payer | 6 | Johns Hopkins, Holy Cross |
| Every payer named, all at list price | 7 | MedStar |
| A single "All Payers" price | 7 | Adventist, GBMC, Frederick, TidalHealth, Atlantic General |
| Payer columns left blank | 18 | University of Maryland, LifeBridge, Luminis, Mercy, Meritus |

The same answer ("everyone pays the regulated rate") takes 20 million rows at
Holy Cross Silver Spring and 15 thousand at Meritus. Four other things a
regulator or a price-comparison tool would trip over:

- **Stale file.** Frederick Health's file was dated 17 March 2025, 548 days old
  when fetched. CMS requires an update at least once a year. Every other file
  was under 260 days old.
- **Blocked to automated access.** Ten price files (Johns Hopkins 4, LifeBridge
  4, Adventist 2) returned 403 to a script and had to be downloaded in a
  browser. All ten University of Maryland hospitals block scripts from the
  `cms-hpt.txt` index that is meant to make the files findable.
- **Not comparable by procedure.** The four LifeBridge hospitals list only
  internal chargemaster codes, no CPT or HCPCS, so none of their 505,064 rows
  can be lined up against another hospital.
- **Mixed fee schedules.** The Johns Hopkins Hospital and Suburban files list a
  CT of the head twice: at the hospital's own rate ($149 and $66) and at $2,250. The second line belongs to
  a different fee schedule, named only in a free-text note.

## Limitations

- Hospitals deviate from the CMS template. Columns the parser cannot interpret
  are reported, not dropped, but "reported" still means a human has to look.
- Payer normalisation is rule-based and conservative. The unmatched tail is
  printed after every run and the rules grow from it.
- Two pairs of hospitals share an EIN, so `hospital_name` is the key.
- UMMS blocks scripted discovery; its 17 rows were captured from a browser.
- List prices are what the file says, not what a patient pays. Nothing here
  uses claims.
- "Same procedure" means same CPT or HCPCS code. Choosing one line per
  hospital per code is a rule (`VARIANT` in `analysis/build_results.py`), and a
  different rule would move individual dots, though not the percentile ranges.
- The cross-hospital comparison covers 34 hospitals; the four LifeBridge
  hospitals cannot be included.
- The parser does not yet keep `additional_generic_notes`, so the Johns Hopkins
  fee-schedule filter reads the raw files directly.
- A snapshot from September 2026. Hospitals replace these files without notice.

## How to run

```bash
python -m venv .venv && source .venv/Scripts/activate   # Git Bash on Windows
pip install -e ".[dev]"
pytest                                                    # 37 tests

python -m md_hospital_prices fetch          # 38 files; resumable; hours on home wifi
python -m md_hospital_prices profile        # row counts per file via DuckDB
python -m md_hospital_prices inspect data/raw/<one file>
python -m md_hospital_prices parse
python -m md_hospital_prices sample
```

Rebuild the results (`pip install -e ".[analysis]"` first):

```bash
python analysis/build_results.py            # tables -> reports/tables/
python analysis/make_charts.py              # figures -> reports/figures/
```

Then query without loading:

```sql
SELECT hospital_name, payer_name, median(rate_dollar) AS med, count(*) AS n
FROM 'data/interim/*.parquet'
WHERE code = '99213' AND rate_type = 'negotiated'
GROUP BY 1, 2 ORDER BY 1, n DESC;
```
