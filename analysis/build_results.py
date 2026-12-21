"""Build the tables behind the README Results section.

    python analysis/build_results.py          # a few minutes on 118M rows
    python analysis/build_results.py --fresh  # ignore the cached working tables

Reads data/interim/*.parquet (and four Johns Hopkins raw files, see
`jh_other_schedules`) and writes small CSVs to reports/tables/. Charts are
drawn from those CSVs by analysis/make_charts.py, so the numbers in the
README, the tables and the figures all come from one place.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "tables"
FETCHED = "2026-09-16"  # last fetch date in data/sources.csv; file age is measured from here

# Twenty common outpatient procedures, each listed by at least 31 hospitals.
PROCEDURES = {
    "99283": "ER visit, level 3",
    "99284": "ER visit, level 4",
    "99285": "ER visit, level 5",
    "99213": "Clinic visit, established, level 3",
    "99214": "Clinic visit, established, level 4",
    "70450": "CT head, no contrast",
    "74177": "CT abdomen and pelvis, with contrast",
    "70551": "MRI brain, no contrast",
    "72148": "MRI lumbar spine, no contrast",
    "73721": "MRI leg joint, no contrast",
    "73030": "X-ray shoulder",
    "71046": "X-ray chest, 2 views",
    "76700": "Ultrasound abdomen",
    "93005": "ECG tracing",
    "80053": "Comprehensive metabolic panel",
    "80048": "Basic metabolic panel",
    "85025": "Complete blood count",
    "84443": "Thyroid test (TSH)",
    "81001": "Urinalysis",
    "36415": "Blood draw",
}

# Johns Hopkins files list one chargemaster item on several fee schedules and
# tell them apart only in additional_generic_notes, which the tidy table does
# not carry. Schedules named "... FEE SCHEDULE" (for example "SMH DEFAULT FEE
# SCHEDULE", the same $2,250 CT head in both the Johns Hopkins Hospital and
# Suburban files) are not the hospital's own HSCRC rate-centre price, so they
# are left out of the cross-hospital comparison.
JH_RAW = {
    "The Johns Hopkins Hospital": "520591656_the-johns-hopkins-hospital_standardcharges.csv",
    "Suburban Hospital": "520610545_suburban-hospital_standardcharges.csv",
    "Johns Hopkins Bayview Medical Center": "521341890_johns-hopkins-bayview-medical-center_standardcharges.csv",
    "Johns Hopkins Howard County Medical Center": "522093120_johns-hopkins-howard-county-medical-center_standardcharges.csv",
}

# One code often covers several chargemaster lines. These words mark a line
# that is a variant of the base service (both sides, a limited study, an hourly
# add-on, an ER visit bundled with observation hours), not the service itself.
# After dropping them, the hospital's price is the highest remaining line.
VARIANT = r"bilat|\bltd\b|limited|extended care|per \d* ?h(ou)?rs?\b|\d+ ?hrs|awaiting"

SYSTEM = """case
  when hospital_name ilike 'medstar%' then 'MedStar Health'
  when hospital_name ilike 'holy cross%' then 'Holy Cross Health'
  when hospital_name ilike '%hopkins%' or hospital_name ilike 'suburban%' then 'Johns Hopkins Medicine'
  when hospital_name ilike 'greater baltimore%' then 'GBMC'
  when hospital_name ilike 'adventist%' then 'Adventist HealthCare'
  when hospital_name ilike 'um %' or hospital_name ilike 'ummc%' or hospital_name ilike 'university of maryland%' then 'Univ. of Maryland Medical System'
  when hospital_name ilike 'luminis%' then 'Luminis Health'
  when hospital_name in ('Sinai Hospital of Baltimore','Northwest Hospital Center','Carroll Hospital Center','Grace Medical Center') then 'LifeBridge Health'
  when hospital_name ilike 'tidalhealth%' then 'TidalHealth'
  when hospital_name ilike 'frederick%' then 'Frederick Health'
  when hospital_name ilike 'mercy%' then 'Mercy'
  when hospital_name ilike 'meritus%' then 'Meritus'
  when hospital_name ilike 'atlantic general%' then 'Atlantic General'
end"""


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    # Working tables are cached next to the parquet (gitignored) so a re-run
    # after a small change takes seconds.
    cache = Path(os.environ.get("MDHP_CACHE", ROOT / "data" / "interim" / "_analysis.duckdb"))
    if "--fresh" in sys.argv and cache.exists():
        cache.unlink()
    con = duckdb.connect(cache.as_posix())
    con.execute("set memory_limit='3GB'; set preserve_insertion_order=false")
    con.execute(f"create or replace view raw_charges as select * from '{(ROOT / 'data/interim').as_posix()}/*.parquet'")
    con.execute(f"""create table if not exists hospitals as
        select hospital_name, {SYSTEM} as system
        from (select distinct hospital_name from raw_charges)""")
    con.execute("create or replace view charges as select c.*, h.system from raw_charges c join hospitals h using (hospital_name)")

    def save(name: str, sql: str) -> None:
        con.execute(f"copy ({sql}) to '{(OUT / name).as_posix()}' (header, delimiter ',')")
        print(f"wrote reports/tables/{name}")

    # ------------------------------------------------------------------ 1
    # Payer price as a percent of the same item's gross (list) charge.
    # Uses the published percentage where there is one, otherwise
    # negotiated dollars / gross dollars for the same chargemaster item.
    key = "hash(hospital_name, code, code_type, coalesce(description,''), coalesce(setting,''), coalesce(billing_class,''))"
    con.execute(f"""
        create table if not exists ratio as
        with g as (
            select {key} k, min(rate_dollar) gmin, max(rate_dollar) gmax
            from raw_charges where rate_type = 'gross'
              and hospital_name in (select distinct hospital_name from raw_charges where rate_type = 'negotiated')
            group by 1),
        n as (
            select {key} k, hospital_name, payer_name, billing_class, rate_dollar, rate_percent
            from raw_charges where rate_type = 'negotiated')
        select n.* exclude (k),
               coalesce(round(rate_percent, 1),
                        case when g.gmin = g.gmax and g.gmin > 0
                             then round(100 * n.rate_dollar / g.gmin, 1) end) as pct_of_list
        from n left join g using (k)""")
    con.execute("create or replace view ratio_s as select r.*, h.system from ratio r join hospitals h using (hospital_name)")
    band = """case when pct_of_list is null then 'e. not comparable'
                   when pct_of_list between 99.95 and 100.05 then 'a. 100% of list'
                   when pct_of_list >= 97.95 and pct_of_list < 99.95 then 'b. 98 to 99.9%'
                   when pct_of_list >= 88 and pct_of_list < 97.95 then 'c. 88 to 97.9%'
                   else 'd. outside 88 to 100%' end"""
    save("payer_vs_list_by_system.csv", f"""
        select system,
               case when coalesce(billing_class,'') = 'professional' then 'professional' else 'hospital' end as fee_type,
               {band} as band, count(*) as prices, count(distinct hospital_name) as hospitals
        from ratio_s group by all order by 1, 2, 3""")
    save("payer_vs_list_headline.csv", """
        select count(*) as hospital_payer_prices,
               count(distinct hospital_name) as hospitals,
               sum((pct_of_list between 88 and 100.05)::int) as within_88_to_100,
               round(100.0 * sum((pct_of_list between 88 and 100.05)::int) / count(*), 2) as pct_within,
               sum((pct_of_list between 99.95 and 100.05)::int) as exactly_list
        from ratio
        where pct_of_list is not null and coalesce(billing_class,'') <> 'professional'""")
    save("payer_vs_list_top_values.csv", """
        select system, pct_of_list, count(*) as prices,
               round(100.0 * count(*) / sum(count(*)) over (partition by system), 1) as share_of_system
        from ratio_s where pct_of_list is not null and coalesce(billing_class,'') <> 'professional'
        group by 1, 2
        qualify row_number() over (partition by system order by count(*) desc) <= 5
        order by 1, 3 desc""")

    # ------------------------------------------------------------------ 2
    # One list price per hospital per procedure.
    con.execute("create or replace temp table jh_other_schedules (hospital_name varchar, code varchar, rate_dollar double)")
    for hosp, fname in JH_RAW.items():
        path = ROOT / "data" / "raw" / fname
        if not path.exists():
            print(f"!! {fname} missing; {hosp} keeps every listed price")
            continue
        con.execute(f"""
            insert into jh_other_schedules
            with raw as (
                select "code|3" as code, try_cast("standard_charge|gross" as double) as gross,
                       coalesce(additional_generic_notes, '') ilike '%FEE SCHEDULE%' as other
                from read_csv('{path.as_posix()}', skip = 2, header = true, all_varchar = true)
                where "code|3|type" in ('HCPCS', 'CPT'))
            select ?, code, gross from raw group by code, gross having bool_and(other)""", [hosp])

    codes = ", ".join(f"'{c}'" for c in PROCEDURES)
    con.execute(f"""
        create temp table hosp_price as
        with items as (
            select distinct hospital_name, system, code, description, rate_dollar
            from charges
            where rate_type = 'gross' and code in ({codes}) and code_type in ('CPT', 'HCPCS')
              and coalesce(billing_class, '') <> 'professional' and rate_dollar > 0
              and not regexp_matches(coalesce(description, ''), '{VARIANT}', 'i'))
        select i.hospital_name, i.system, i.code,
               max(i.rate_dollar) as list_price,
               min(i.rate_dollar) as lowest_listed,
               count(distinct i.rate_dollar) as distinct_prices
        from items i
        anti join jh_other_schedules x
          on x.hospital_name = i.hospital_name and x.code = i.code and x.rate_dollar = i.rate_dollar
        group by 1, 2, 3""")
    labels = " ".join(f"when '{c}' then '{d}'" for c, d in PROCEDURES.items())
    save("price_by_hospital_procedure.csv", f"""
        select code, case code {labels} end as procedure, hospital_name, system,
               list_price, lowest_listed, distinct_prices
        from hosp_price order by code, list_price""")
    save("price_spread_by_procedure.csv", f"""
        select code, case code {labels} end as procedure, count(*) as hospitals,
               round(min(list_price), 2) as lowest,
               round(quantile_cont(list_price, 0.10), 2) as p10,
               round(median(list_price), 2) as median,
               round(quantile_cont(list_price, 0.90), 2) as p90,
               round(max(list_price), 2) as highest,
               round(quantile_cont(list_price, 0.90) / quantile_cont(list_price, 0.10), 1) as p90_over_p10,
               round(max(list_price) / min(list_price), 1) as max_over_min,
               arg_min(hospital_name, list_price) as cheapest_hospital,
               arg_max(hospital_name, list_price) as priciest_hospital
        from hosp_price group by 1, 2 order by p90_over_p10 desc""")

    # ------------------------------------------------------------------ 3
    # How each hospital discloses, how old the file is, how it was reached.
    src = (ROOT / "data" / "sources.csv").as_posix()
    save("disclosure_by_hospital.csv", f"""
        with h as (
            select hospital_name, any_value(system) as system, count(*) as rows_published,
                   -- hospital (facility) fees only: GBMC names 20 payers, but only for doctor fees
                   count(distinct payer_name) filter (coalesce(billing_class,'') <> 'professional') as payers_named,
                   sum((rate_type = 'negotiated' and coalesce(billing_class,'') <> 'professional')::int) as payer_prices,
                   sum((rate_type = 'estimated')::int) as estimated_prices,
                   sum((code_type in ('CPT','HCPCS'))::int) as rows_with_cpt_hcpcs,
                   any_value(last_updated_on) as lu
            from charges group by 1),
        v as (
            select hospital_name, count(distinct pct_of_list) as distinct_pcts
            from ratio where coalesce(billing_class,'') <> 'professional' group by 1),
        blocked as (
            select system, bool_or(notes ilike '%403 to scripts; downloaded%') as file_blocked,
                   bool_or(notes ilike '%cms-hpt.txt read in a browser%') as index_blocked
            from read_csv_auto('{src}') where include group by 1)
        select h.hospital_name, h.system,
               case when h.payer_prices = 0 and h.estimated_prices = 0 then '4. No payer prices (columns blank)'
                    when h.payers_named <= 2 then '3. One "All Payers" line'
                    when coalesce(v.distinct_pcts, 0) <= 1 then '2. Payers named, all at list price'
                    else '1. Payer prices that differ' end as disclosure,
               h.payers_named, h.payer_prices, h.rows_published,
               coalesce(try_strptime(h.lu, '%m/%d/%Y'), try_strptime(h.lu, '%Y-%m-%d'))::date as last_updated,
               date_diff('day', coalesce(try_strptime(h.lu, '%m/%d/%Y'), try_strptime(h.lu, '%Y-%m-%d'))::date,
                         date '{FETCHED}') as age_days_at_fetch,
               h.rows_with_cpt_hcpcs = 0 as internal_codes_only
        from h left join v using (hospital_name) order by 3, 2, 1""")
    save("access_by_system.csv", f"""
        select system, count(*) as hospitals,
               sum((notes ilike '%403 to scripts; downloaded%')::int) as price_file_blocked_to_scripts,
               sum((notes ilike '%cms-hpt.txt read in a browser%')::int) as index_file_blocked_to_scripts
        from read_csv_auto('{src}') where include group by 1 order by 1""")


if __name__ == "__main__":
    main()
