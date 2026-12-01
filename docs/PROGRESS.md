# ClearTab progress log

Each phase appends a summary of at most 15 lines.

## Phase 0 - Repository and project memory (2026-10-12)
- Monorepo created: pipeline/, db/, api/, web/ (Vite + React + TS), docs/, research/{registry,h1,h2,h3,accuracy_check}, data/raw (gitignored), data/processed.
- README, LICENSE (MIT; the proposal names no license), CONTRIBUTING, issue and PR templates, CI (ruff + pytest, eslint + tsc, migrations on a Postgres 16 service).
- docker-compose.yml with Postgres 16 and pg_trgm. Migrations 0001-0002: hospitals, source_files, procedures (full-text + trigram indexes), payers, payer_aliases, prices. Applied twice cleanly.
- hospital_registry.csv was not supplied; it was exported unchanged from the audit XLSX (46 rows: 8 Tucson, 38 Phoenix, 15 Banner). Loaded into hospitals: 39 with a direct file URL, 3 blocked by robots.txt, 4 with no URL.
- Local checks: ruff clean, pytest 2/2, eslint clean, tsc clean.
- Failed: gh CLI not installed and Docker daemon not running on this machine. Postgres ran as a user instance instead.
- Human: create the GitHub repository, protect main and open the milestone issues (done 2026-10-13).

## Phase 1 - Finish the registry (2026-10-12)
- Re-checked 7 unresolved rows from this machine (cms-hpt.txt, then price page): 3 resolved, 4 still need a human.
- Resolved: HonorHealth Tempe (file on price page, still missing from cms-hpt.txt); East Valley (audit URL now 404, new 2026-08 file on price page; cms-hpt.txt still lists an Oklahoma hospital); CORE (new 2026-09 CSVs replace the 2019 XLSX; cms-hpt.txt returns HTTP 404).
- Still blocked: TMC (robots.txt Disallow: /), City of Hope Phoenix (HTTP 403 to our downloader), AZOSH (site not reachable, TLS failure), Northwest x3 (robots.txt /Uploads/*). All 6 hospitals listed in MANUAL_DOWNLOADS.md.
- HEAD freshness for 39 reachable files: none older than 12 months by Last-Modified (oldest Banner UMC South 2026-03-04). HonorHealth HEAD reports 20 bytes (to verify on download); Mayo file is 21.5 GB, above the 2 GB design limit.
- research/registry/compliance_findings.md: 16 findings with URL and date.
- Incident: the first robots.txt checker (urllib.robotparser) ignored `*` wildcards, so one HEAD request (no body) went to each of the 3 Northwest file URLs. Replaced with an RFC 9309 matcher (pipeline/robots.py, 7 tests); not repeated.
- Proposal citation error found: "without barriers" is 45 CFR 180.50(d)(3), the .txt file is (d)(6), not (b)(3) and (d).
- Human: do the 6 manual downloads; read terms of use for the 8 hospitals still "Not checked".

## Phase 2 - H1 parse test (2026-10-12)
- H1 rule copied into research/h1/REPORT.md before downloading. 15 hospitals attempted (11 system labels); 13 files downloaded once each (sha256 and size in data/processed/downloads.csv).
- Replacements logged: Northwest x2 (robots.txt) -> Exceptional, East Valley; Valleywise (portal dropped 2 GETs) -> CORE. Mayo (21.5 GB) still resuming at about 1 MB/s.
- Formats: 6 CMS JSON, 6 CMS CSV tall, 0 wide, 1 non-standard (CORE). All 12 template files are v3.0.0 and pass the CMS validator (CLI 1.10.8) with 0 errors (data/processed/h1_validator.csv).
- Streaming parser pipeline/parsers/cms.py (JSON via ijson, CSV tall and wide) -> one long table per hospital (data/raw/normalized/*.parquet). 13 pytest tests, fixtures cut from real files.
- H1 verdict: PROCEED. 11 of 15 attempted hospitals yield usable coded rows (>= 100 priced CPT/HCPCS/MS-DRG codes) across 7 systems; 9 of the 11 are non-Banner.
- 2026 elements: org NPI, attester, attestation present in 12/12; allowed-amount elements present wherever applicable; 0 of 12 files omit an applicable element. Most percent/algorithm records lack a median, but all of those report count 0. The "substantial share omit" half of H1 is not supported.
- 4 of 12 template files have no negotiated rates at all (Carondelet x2, East Valley, Exceptional). Exceptional labels CPT codes as "CDM" (not relabelled).
- Completeness score: equal weights 20 x 5, formula in REPORT.md; 11 hospitals >= 90. Limitation: the Table 10 components do not reward negotiated rates (Carondelet 98.7, Exceptional 80.0). PM and Dr. Li to decide.
- Outputs: h1_file_profile.csv, h1_required_elements.csv, payer_strings.csv (raw payer/plan with row counts).
- Human: manual downloads (MANUAL_DOWNLOADS.md, now 7 incl. Valleywise); decide on the score limitation; rerun `python -m pipeline.h1_profile 030103` when Mayo finishes.

## Phase 3 - Launch procedure list (2026-10-12)
- Source list: 70 CMS shoppable services (84 FR 65524 Table 3, from federalregister.gov) + all codes in the 11 usable H1 files (data/processed/code_frequency.csv, 20,666 codes).
- CPT and HCPCS counted as one system (HonorHealth labels CPT codes "HCPCS"); labels kept as published.
- Rules written in pipeline/select_procedures.py; 50 picked: imaging 15, laboratory 15, endoscopy 8, outpatient surgery 12. 42 are CMS shoppable codes, 8 most-published.
- 47 of 50 are published by >= 8 of 11 hospitals; 3 endoscopies by 7 (no other endoscopy reaches 8).
- Plain names, 2-4 synonyms and one-line descriptions written for all 50 (data/processed/procedure_text.csv); loaded into procedures (is_launch = true); full-text + trigram search works ("knee mri" -> 73721).
- Per hospital: 50/50 at HonorHealth x2, St. Joseph's Phoenix, Abrazo Central; 47-49 at Chandler, Banner x2, East Valley; 30 Carondelet x2; 22 AZ Spine and Joint; 0 Exceptional (codes labelled CDM).
- Excluded and why: listed in research/procedures/README.md (E&M, OB delivery, inpatient DRGs, cancer surgery, pediatric, < 8 hospitals).
- Human: a clinician or Dr. Li should read the 50 plain names; reading level not measured with a tool.

## Phase 4 - Normalization and payer matching, H2 groundwork (2026-10-12)
- F4 targets and the H2 rule copied into research/h2/REPORT.md first. Canonical list: 11 insurers + "other"; AHCCCS plans from the AHCCCS Population by Contractor report (Sep 2026).
- Payer dictionary (data/processed/payer_aliases.csv): 227 raw strings (target 150), deterministic rules only; 217 high, 10 medium confidence; all provisional.
- Row coverage by canonical insurers: 75.2% overall (target 60%); per hospital 58.9% (Banner UMC Tucson, below target) to 100%.
- Outlier rules: 74,323 rows dropped above gross, 15,561 under $1; 1,116,757 negotiated rows have no gross to check (flagged, kept). Log: data/processed/f4_flag_log.csv.
- Provisional H2: median highest-to-lowest ratio 2.81 (50 procedures, Phoenix only, 7 hospitals); same-insurer sensitivity 3.33. Cash below median negotiated: 12 of 50 procedures (24%). Tucson cannot be measured (1 hospital with negotiated rates).
- IRR: 200 strings sampled (seed 20261012), rater files, labeling guide and irr_score.py ready; not filled, no agreement estimated.
- Human: two raters (suggest Timur and Artyom) label 200 rows independently, about 1-1.5 hours each, then run irr_score.py and resolve disagreements together (about 30 minutes). Spot-check the top surgical ratios in the source files.

## Phase 5 - ETL loads hospitals end to end (2026-10-12)
- One command: `make etl` / `python -m pipeline.run` (registry -> download -> validator -> parse -> F4 -> prices -> completeness). Docs: docs/etl_report.md.
- Loaded 14 hospitals from 9 systems (target 5 from 3): 33,991 price rows for the 50 launch procedures, 14 source_files; 12 published, 2 not published (Exceptional, CORE).
- Re-runs skip unchanged files: conditional GET (HTTP 304) for 13 files; Valleywise (no Last-Modified/ETag) by size, logged. Validator and parse cached by sha256. Run times: 514 s (first), 62 s (all cached).
- Downloader now makes one request per file per run (F3); Phase 2 used HEAD + GET.
- Correction to Phases 2-4: Valleywise downloaded on the 3rd attempt. H1 now 12 of 15 usable (8 systems); launch list re-selected under the same rules (77065, 66984 replace 72114, 10060; 44 CMS + 6, all >= 8 hospitals); dictionary 327 strings, coverage 72.6% (Valleywise 68.2%, Banner UMC Tucson 58.9% below 60%); provisional H2 median ratio 2.81 (40/50 >= 2), cash below median negotiated 7/50 (14%). Reports updated.
- Mayo (21.5 GB) still downloading; not loaded. Human: run `python -m pipeline.run 030103` and `python -m pipeline.h1_profile 030103` when data/processed/downloads.csv shows it ok.

## Phase 6 - Search API and screen specification (2026-10-12)
- FastAPI (api/main.py): GET /search?q=&plan=&zip= (best-matching launch procedure via full-text + pg_trgm; up to 10 hospitals in the user's metro, sorted by applicable price; gross, cash, negotiated or allowed range with methodology labels; completeness; city; straight-line distance; provenance), GET /procedures/suggest, GET /plans. Logs keep the path only (no procedure or ZIP).
- Latency (api/bench.py, 500 mixed requests over 14 hospitals / 33,991 price rows): search p95 9.6 ms over HTTP, 11.9 ms in-process (target 500 ms); suggest p95 4.9 ms (target 150 ms). Must be re-measured when more hospitals are loaded.
- ZIP centroids: 2020 ZCTA internal points for 417 AZ ZCTAs from Census TIGERweb (the gazetteer on www2.census.gov is disallowed by its robots.txt when read strictly per RFC 9309). Hospital phones and addresses from CMS Hospital General Information; 37 of 46 geocoded by the Census Geocoder, the rest at their ZIP centroid (flagged in hospital_geo.csv).
- docs/results_screen_spec.md, web/wireframes/results.html (grayscale, 5 real results, explainer, call summary). Explainer 91 words, Flesch-Kincaid 7.2; procedure descriptions rewritten so none is above grade 8 (mean 4.7).
- research/h3/study_plan_draft.md (5 tasks, between-subjects, measures, recruitment, power note: 39 per arm for 50% vs 80%); research/accuracy_check/plan.md + phone_check.csv (10 pairs, 10 hospitals, both metros).
- Data issue for a human: CMS lists CCN 030037 (registry: HonorHealth Tempe) at 1800 E Van Buren St, Phoenix.
- Tests: 20 passing (pytest), ruff clean.

## FINAL - Team summary (2026-10-12)
- docs/WEEK8_SUMMARY.md written: per-phase status, key numbers, 10 open human tasks, 5-sentence paragraph for Dr. Li.
- Branches: main (Phase 0) <- pipeline/phase1-registry <- ... <- api/phase6-search (stacked, one per phase); one PR per phase.
- Still running at the time of writing: Mayo (21.5 GB) validation and parse in pipeline.run (log: data/raw/mayo_etl.log).

## Addendum - Mayo loaded, repository published (2026-10-13)
- Mayo (21.5 GB, 57.5 million rows) validated (0 errors), parsed and loaded: 109,424 price rows, completeness 94.8. H1 now 13 of 15 usable (9 systems); Mayo is the only file with records missing 2026 elements (11,886).
- Out-of-memory fix: F4 normalization and the code frequency script now stream in batches (peak 3.1 GB; identical results for the other hospitals).
- Launch list under the same rules: 66821 replaces 10140 (45 CMS + 5). Dictionary 2,391 strings; coverage 72.6% without Mayo, 8.6% with Mayo (Mayo 3.0%). H2 unchanged at 2.81; cash below median negotiated 5 of 50.
- Database: 15 hospitals, 142,727 price rows; search p95 18.7 ms over HTTP.
- GitHub: public repo MrazzKa/cleartab, 14 issues, 6 stacked PRs. Branch protection was not yet set; no CI run had been created yet.

## Addendum - manual downloads loaded (2026-10-13)
- Team member downloaded the robots.txt-blocked files by hand; TMC, Northwest, Oro Valley and Sahuarita loaded from data/raw/manual/ (no network). City of Hope's file is for Duarte, CA (not used); azosh.com shows a vendor page (not found). TMC Rincon Hospital has its own file but is not in the registry.
- Northwest files are the first CMS CSV wide files in the sample; parsed values checked against the raw file.
- H1: 17 of 19 usable (11 systems, 7 in Tucson); 18 of 18 template files valid.
- Launch list under the same rules: 45331 replaces 31622; 51798 (bladder scan, a measurement) added to the exclusions.
- Dictionary 2,502 strings (16 new aliases for TMC and Northwest spellings); coverage 66.0% pooled without Mayo, 12.8% with Mayo.
- H2 now measurable in Tucson: Phoenix 2.81, Tucson 1.63, pooled 1.99. H2 not resolved until the dictionary is accepted by two raters.
- Database: 19 hospitals, 13 systems, 174,071 price rows; search p95 39.3 ms over HTTP.
- Rater files also provided as Excel with drop-down lists (irr_rater_A.xlsx, irr_rater_B.xlsx).

## Addendum - inter-rater round 1 (2026-10-13)
- Two team members labelled 200 payer strings independently: canonical_payer 136 of 200 = 68.0% (kappa 0.289), plan_type 98.5%. Below the 85% target, so the dictionary is not accepted.
- 50 of 64 disagreements: employer fund or administrator plus a listed insurer's contract in the plan column (rater A "other", rater B the insurer). 5: Banner hospital used as the payer. 9 other.
- Evidence for the contract reading: in the Mayo file all 136 payers under "AZ CIGNA [39]" have one rate per procedure. Dictionary now maps these 608 Mayo strings to the contract's insurer (medium confidence).
- 11 missed spellings fixed ("UHC ...", "BCBS AZ ...", mostly Northwest). Coverage: 66.7% pooled without Mayo, 51.0% with Mayo (Mayo 48.3%).
- H2 (provisional): Phoenix 2.81, Tucson 1.39, pooled 1.92. Identical with the contract rule switched off (--payer-rule).
- Guide rewritten with explicit rules; round 2 sample drawn (seed 20261013, round 1 strings excluded); files research/h2/irr_round2_rater_A.xlsx and B.xlsx.
- GitHub: ruleset "Protect main" active (2026-10-13): no deletion or force push; changes only through a pull request with 1 approval and the python, web and migrations checks passing. Team members still need to be added as collaborators so their approvals count; until then the repository admin can merge a pull request without approval (remove that bypass once they are added).

## Advisor follow-up Part 1 - data pack for Dr. Li (2026-10-15)
- Part 0 (round 2 labels, Banner accuracy row, TMC Rincon) postponed until the round 2 files arrive.
- `python -m research.advisor_pack --zip` builds exports/advisor_pack/ and exports/ClearTab_advisor_pack_2026-10-16.zip (3.2 MB; 93 MB unzipped).
- Contents: README, hospitals.csv (46, with C1-C5 for the 19 sampled), source_files.csv (19: URL, sha256, size, format, schema, file date, validator), prices_launch_procedures.csv (174,071 rows, same as the prices table, dropped rows kept with drop_reason), payer_aliases.csv (2,502), h1_tables/, h2_tables/ (incl. both reports), samples/.
- samples/: 50 raw records per hospital (reservoir sampling, seed 20261016-<CCN>), shown next to the stored normalized rows; 19 of 19 hospitals.
- exports/ is gitignored: the prices file is 84 MB and several systems' terms restrict reproduction, so the pack is shared privately. No raw hospital files in the pack.
- Finding from the samples: 8 parsed gross/cash values are missing from the pipeline output (Banner UMC Tucson, HonorHealth Deer Valley, TMC, Mayo, 2 each). In tall CSVs the parser keeps gross and cash once per (code, description, setting, billing class, modifiers); some files list two chargemaster lines with that key and different prices (HonorHealth CBC 85025: $23 and $281).
- Affected launch-procedure keys: HonorHealth Deer Valley 7 of 91, HonorHealth Osborn 7 of 91, TMC 2 of 163, Mayo 1 of 140; Banner x2, Valleywise, East Valley, Exceptional 0. Not fixed: fixing means re-parsing all tall files (Mayo about 35 min per pass) and may move cash figures and H2. Team decision.

## Advisor follow-up Part 0 (partial) - accuracy row and TMC Rincon (2026-10-16)
- Round 2 payer labeling: not scored yet; the two files have not arrived. H2 and coverage stay provisional.
- Accuracy check pair 1, Banner UMC Phoenix, knee MRI 73721 (research/accuracy_check/accuracy_log.csv, plan.md). Not in the H1 sample, so its file (dated 2026-09-25, validator 0 errors) was downloaded once and processed into data/raw/accuracy/ by research/accuracy_check/published_figures.py; H1/H2 inputs unchanged.
- (a) file: gross $1,547.00, cash $297.02, negotiated fixed dollar $140.78 - $1,119.73 (median $166.84, 22 rows). (b) Banner estimator 2026-10-13 (GFE, facility only, ID UNO5FC2Q): total $1,547.00, self-pay $355.81. (c) phone: no quote without a patient record.
- Gap: same gross and same facility-only scope; the estimator applies exactly 23% of gross (77% off), the file's cash price is 80.8% off. Reason unknown; to ask on the next call.
- TMC Rincon: separate location (license H13332, 5755 S. Houghton Rd) with its own file, 94% identical to TMC's; same NPI as TMC and no CCN in CMS Hospital General Information. Not added to the CCN-keyed registry; recorded in research/registry/compliance_findings.md. Needs a location key below the CCN (team decision).

## Advisor follow-up Part 2 - H2 as Dr. Li asked (2026-10-16, provisional dictionary)
- research/h2/advisor_followup.py (reproduces h2_provisional ratios exactly; seed 20261016, deterministic) and advisor_followup.md with two SVG charts.
- Primary pooled median 1.92, 95% CI 1.82-2.40 (10,000 bootstrap draws over procedures); 21.7% of draws >= 2.
- Phoenix 2.81 (2.81-3.90), 9 hospitals / 7 systems, median 7 hospitals per procedure; Tucson 1.39 (1.25-1.74), 5 hospitals / 3 systems, median 5.
- Phoenix cut to Tucson's hospital count per procedure (1,000 draws): 2.53 (2.12-2.81), never as low as Tucson. Cut to Tucson's system count: 1.66 (1.49-1.86). Tucson system level 1.20.
- Exploratory: price index follows the system (HonorHealth 1.41, Dignity 0.86-0.98, Northwest 1.17-1.28); beds rank correlation -0.31 (n = 14). Context from CMS HGI and POS (research/h2/fetch_context.py, data/processed/hospital_context.csv).
- Not obtained: ZIP income and uninsured rate. The Census API now requires a key (redirect to missing_key.html); add CENSUS_API_KEY to .env and re-run fetch_context.
- Some CMS ownership labels look inconsistent (HonorHealth Osborn "Proprietary", Abrazo "Physician"); reported as published.

## Advisor follow-up Part 3 - payer coverage, clustered CIs, Mayo sensitivity (2026-10-16, provisional)
- research/h2/coverage_followup.py and coverage_followup.md; counts equal f4_coverage.csv; cluster bootstrap over hospitals, 2,000 draws.
- With Mayo (main): pooled 51.0% (48.8-73.5), mean of hospitals 70.7% (60.5-80.2), 5 of 14 below 60%.
- Without Mayo (sensitivity): pooled 66.7% (55.3-76.5), mean 72.4% (61.6-82.4), 4 of 13 below 60%.
- Only the pooled verdict flips (Mayo has 85% of rows). Tucson's mean is 56.1% either way (three Northwest hospitals).

## Advisor follow-up Part 4 - completeness score options (2026-10-16)
- research/h1/completeness_options.py and .md; no option picked. C1, C2, C5 are 20 for all but CORE, so only C3 and C4 separate hospitals.
- A equal weights; B no negotiated rates means a cap of 50 (only the 4 cash-only hospitals move); C patient-weighted (50 x share of launch procedures with a usable price + 10 per component). C lifts Valleywise and TMC, drops Carondelet and the specialty hospital Arizona Spine and Joint (5 to 17).

## Advisor follow-up Part 5 - meeting brief (2026-10-16)
- One-page brief written for Friday (kept local, not committed). Advisor pack rebuilt with the follow-up tables, reports and charts (3.3 MB zip).

## Advisor follow-up Part 0 step 1 - inter-rater round 2, dictionary accepted, H2 final (2026-10-16)
- Round 2 (seed 20261013, 200 fresh strings, same two raters, rewritten guide): canonical_payer 192/200 = 96.0% (kappa 0.939), plan_type 99.0%. Target 85% met: dictionary accepted (2,493 of 2,502 strings).
- Labels saved as research/h2/irr_round2_rater_A.csv and B.csv (source columns unchanged), score in irr_round2_score.txt; blank xlsx templates removed.
- 9 strings pending joint review by the raters (data/processed/payer_review.csv, 0.46% of rows): 8 disagreements and 1 where both raters differ from the dictionary (Arizona Physicians IPA / Medicaid). No label changed by anyone else.
- plan_type rule now follows the guide (employer plans, funds, administrators = commercial; self pay = unknown): matches the raters' agreed plan_type in 196/198 (was 59). 1,662 strings unknown -> commercial; no canonical change; plan_type is not used by H2, coverage or the API.
- Normalization re-run on all 19 files: f4_coverage, f4_flag_log and every H2 ratio identical apart from timestamps. Database prices unchanged (they store the canonical insurer only), so no reload.
- **H2 final: NOT MET.** Pooled median 1.92 (95% CI 1.82-2.40) < 2; Phoenix 2.81, Tucson 1.39; cash below median negotiated 1 of 50. Per Table 13 the project reframes around interpretation and provenance (to confirm with Dr. Li). Coverage final: 51.0% pooled with Mayo, 66.7% without, 70.7% mean of hospitals.
- Reports (H2 REPORT, advisor_followup, coverage_followup), charts, brief and advisor pack updated to final.

## v2 prototype: bill check and financial assistance (2026-11-02)
- Direction changed within the same topic (instructor, 2026-10-27): from comparing prices before care to checking a bill after care. Plan: docs/PLAN_V2.md.
- Evidence: Campus Health insurance office interview (main pain is reading the EOB and checking the bill); KFF 2022: 41% of US adults have medical or dental debt, 44% of them did not pay a bill in full because they were not sure it was correct; only 2 of 19 hospitals publish physician fees.
- billcheck/: rule engine (EOB arithmetic, bill vs EOB, duplicates, CMS MUE units, CMS NCCI pairs, allowed vs published rate, self-pay vs cash price, No Surprises Act) with sources on every finding; dispute letter and phone script by template. POST /bill/check, GET /bill/cases (6 synthetic cases, prices from real files).
- CMS MUE tables (2026 Q4) downloaded by `python -m billcheck.fetch_reference`; NCCI PTP tables need the AMA license click-through (MANUAL_DOWNLOADS.md), pair check skipped until then.
- Financial assistance: policies of 8 systems covering 41 of 46 registry hospitals (data/processed/assistance_policies.json, 2026 HHS guidelines). Free care up to about 200% FPL at Banner, HonorHealth, Dignity and Mayo; Tenet and Northwest do not publish income limits; TMC's grid still uses 2025 guidelines. Same Banner policy: free care below 200% in Arizona, up to 250% in Colorado (state law). Second reader pending.
- Web: home, bill check with examples and results, dispute kit, assistance finder, price lookup; mobile to 390 px checked.
- Tests: 34 passed; ruff, eslint and tsc clean.

## v2: guided flow, CMS pair check, Dr. Li round 2, R1 registry, R2 pilot (2026-11-02)
- Quick check is now a guided flow (what you got, three amounts, network, ambulance); detailed line entry is optional. Bill without an EOB now says "wait for the EOB" instead of "looks right"; nothing to compare gives "not enough data".
- Photo reading (F10): qwen/qwen3.8-27b on Groq, consent required, photos not stored; reads EOB and bill together. Installable web app (manifest, icon).
- CMS NCCI PTP v323r0 downloaded by hand after the AMA license (cms.gov robots.txt disallows /license/); `python -m billcheck.build_ptp` builds 1,406,699 facility and 1,732,820 practitioner pairs active on 2026-10-01.
- Dr. Li round 2 (research/h2/li_round2.md): H2 pooled 1.92 (1.82-2.39), Phoenix 2.81, Tucson 1.39, Phoenix at Tucson's system count 1.66 (1.47-1.86); Mayo a constant 1.12x the median hospital on its 14 comparable procedures; 60% coverage threshold on a 60-65% plateau (9 of 14 hospitals); random weights: ranks stable at both ends (Kendall tau median 0.86).
- R1: 83 Arizona acute and critical access hospitals; 44 nonprofit (501(r)); policies collected for 41 hospitals, 16 nonprofit still to collect (data/processed/r1_az_hospitals.csv). Second-reader kit for the 8 collected policies: research/assistance/.
- R2 pilot (exploratory, research/r2/REPORT.md): rules 100%; gpt-oss-120b caught 84% of errors, gpt-oss-20b 63%, qwen 43%; a payment not subtracted was caught once in 30 model answers. Photo reading + rules: 12 of 40 cases before the free daily token limit, all correct so far; rerun to complete.
- Proposal revision draft (docs/PROPOSAL_V2_CHANGES.md) with H4-H6 decision rules; demo script (docs/MIDSEM_DEMO.md).

## v2: second reader, simpler product, ambulance rates, Spanish, My visits (2026-11-02)
- Second reader of assistance policies: 114 of 131 values agreed (87.0%, target 85%); 17 disagreements checked against the documents (14 confirmed newer HonorHealth and CommonSpirit policies, Valleywise contacts, Mayo wording; 3 Abrazo values accepted from the second reader, site blocks automated clients). Findings: Mayo helps insured patients only in network; CommonSpirit bands leave 200-201% FPL uncovered.
- Home is one question with four choices. "Lower my bill": hospital, household, income, then the hospital's own policy result and an application kit (form link, documents from the form, where to send, 501(r) collections pause, letter). Official forms are not fillable PDFs, so no auto-fill.
- Arizona ground ambulance: ADHS rate schedule (prepared 2026-10-01, 103 services) parsed into data/processed/az_ground_ambulance_rates.csv; A.R.S. 36-2239(D) forbids charging other than the approved rate; refused transport may be gratuitous under (K). New rule compares bills with the approved ALS/BLS base and mileage.
- Spanish: whole interface (language switch) and every finding; letters stay in English for billing offices; assistance policy text in Spanish.
- My visits: all papers from one visit on the device; per provider pay, wait or question; reminders (.ics), family sharing, collector validation letter (CFPB sample structure).
- Market check: five new "photo of a bill" apps in 2026 with almost no ratings; CFPB medical debt complaints since 2025: 15,303 US, 385 AZ, top issues "not mine or already paid" and "not enough information to verify".
- Tests 39 passed; ruff, eslint, tsc clean.

## v2: real EOB, PDF reading and redesign (2026-11-03)
- Tested on a real, anonymized insurer EOB (ER visit, 10 lines, PDF from the insurer website). First reading put
  the "amount from another source" column into "plan paid"; the EOB arithmetic rule flagged all 9 affected lines.
- Fix: the reader now only copies the column headers and each row's amounts; fixed rules (billcheck/reader.py
  COLUMNS) place each amount under its header. Result: all 10 lines and totals match the paper.
- PDFs with a text layer are read through text (openai/gpt-oss-120b on Groq); scans still need a photo.
- New rules: eob_owe_zero, network_discount, eob_zero_allowed (bundled line), oop_max_met; discount column
  supported (allowed = billed - discount - not covered). Spanish text for all four. Tests: 41 passed.
- Interface: bottom tab bar on phones, scan-first home and check page, review table of read lines before the check,
  "See an example" in My visits.

## v2: reading services and example-only public mode (2026-11-09)
- Advisor (Dr. Li): private documents may only be processed by a locally deployed model. UA faculty (Greg Chism)
  offered Jetstream2 Inference (free, Indiana University) but it is not rated for health information (HIPAA) and
  advised representative documents for the iShowcase demo.
- Reader: services tried in order (READER_PROVIDERS=jetstream,groq; Jetstream2 gpt-oss-120b for PDF text,
  muse-glimmer for photos), next service on error or 429; answers parsed also when wrapped in a code fence.
- READ_MODE: on (any document, local testing), examples (public site: only synthetic example documents are read,
  people type their own amounts), off. Example reads are cached in memory.
- Two synthetic example documents (billcheck/examples, rendered from HTML): an ER EOB whose allowed amount,
  $1,543.00, is Banner UMC Tucson's published UnitedHealthcare commercial ER rate, and a hospital bill that did not
  write off a $1,818.00 line the plan zeroed. The quick check finds "likely error, $1,818.00".
- Web: "Try it with an example" on the check page; scan buttons and home page copy follow READ_MODE; consent text
  names the service in use. Tests: 48 passed; ruff, eslint, build clean.

## P10: emergency visit vs published ER rates (2026-11-09)
- New table data/processed/er_rates.csv (python -m pipeline.er_rates, 2 seconds from the normalized files):
  CPT 99281-99285 negotiated dollar rates per hospital, insurer, plan and plan type, plus cash and gross;
  2,696 rows, 17 of 19 hospitals (the two specialty hospitals have no ED). Case rates F4 dropped as above_gross
  are kept with that flag (a per-visit case rate is often above the level-1 line's gross).
- Rule er_visit: an EOB line with an ER code or an ER description; hospital and insurer from the context or from
  the names printed on the papers. Allowed equal to a published rate -> ok (er_rate_matches); above every
  published rate for that insurer and plan type -> warning (er_rate_over, amount limited to the patient's share);
  otherwise info. Spanish text added. The reader now also copies the insurer name.
- Example visit: "Banner - University Medical Center Tucson publishes $1,543.00 per visit (any visit level) for
  UnitedHealthcare (Commercial plan, case rate)"; the same hospital's UnitedHealthcare ER rates range from $54.54
  (Medicaid) to $1,543.00. Tests: 49 passed.

## Local reading, plan balances, Medicare yardstick, global period (2026-11-10)
- Decision: real documents are read on our server only (advisor: private documents only on a local model; Jetstream2
  is not rated for health information). READ_MODE=local is the public default.
- billcheck/local_reader.py: PDF text layer (pdfplumber; rotated watermark text dropped) or on-server text
  recognition (RapidOCR, ONNX, CPU) for photos and scans, then fixed layout rules. Real anonymized EOBs: 19 of 19
  service lines and 4 of 4 totals right, from PDF and from images (about 5 s per page on CPU).
- R2 condition D (local reader + rules, no model): 100% on all 100 synthetic cases (exploratory, after a units fix).
- P11: plan balances box read (deductible and out-of-pocket: limit, used, remaining, network, family); rules for
  what is left, numbers that do not add up, limit reached but still billed. My visits: balances across EOBs, warning
  when the amount used goes down.
- P3: Arizona 2026 Medicare physician fee schedule (CMS RVU26D, 9,526 priced codes, data/processed/
  medicare_pfs_az_2026.csv, no AMA descriptors); "N x Medicare" per coded line (not for hospital facility charges;
  OPPS Addendum B needs a manual AMA-license download, see MANUAL_DOWNLOADS.md).
- P12: E/M visit inside a 10 or 90-day global period of a procedure (CMS global days, MLN907166) -> warning; same-day
  visit with a procedure -> ask about modifier 25/57.
- P1: dispute kit covers the new findings; when a bill cannot be confirmed, the first step is an itemized bill
  request (letter and phone script). Tests: 55 passed; ruff, eslint, build clean.

## R2 rerun on Jetstream2 (2026-11-11)
- Jetstream2 Inference access through Greg Chism's ACCESS allocation (Indiana University, free). Models:
  gpt-oss-120b, gemma-4-31b-it, muse-glimmer, qwen-3.8-27b. Used only for research and the synthetic examples.
- Photo reading default is now gemma-4-31b-it: the sample bill photo read correctly in about 4 s (muse-glimmer 26 s).
- research/r2/run.py --provider jetstream: same pilot cases, default model settings, condition C on all 100 cases.
- Errors caught / clean passed / amount due right: qwen-3.8-27b 99% / 100% / 86%; gemma-4-31b-it 88% / 65% / 94%;
  gpt-oss-120b 84% / 95% / 82%; gemma reads images + rules 100% / 100% / 100%.
- The pilot's low qwen score (43%) came from free-tier limits (reasoning off, 600 tokens). On these exploratory
  cases the best model is within 5 points of the hybrid on detection; H4 is decided on the confirmatory set.

## R2 confirmatory run (2026-11-11)
- Plan committed first (940c245), then 100 new cases (seed 20261111), run once on Jetstream2, A/B/C/D.
- Rules, hybrid (gemma reads images + rules) and local reader + rules: 100% caught, 100% clean passed, 100% amount.
- qwen-3.8-27b alone: 100% / 100%, amount due 88% (9 of 12 differences are a defensible different reading of
  "allowed above published rate"). gpt-oss-120b 82.5% / 90% / 76%; gemma-4-31b-it 92.5% / 70% / 94%.
- H4 ("AI alone is not enough") not supported by its fixed rule. Product keeps rules for privacy (no hosted model on
  real bills) and sourced findings; the comparison and the serving-limit effect are the paper result.

## A1: "My insurer said no" (2026-11-16)
- New door and page (#/denied): the reason printed on the EOB or denial letter (or one picked by hand) -> what it
  means, the first thing to do, deadlines, a call script and an appeal letter. English and Spanish.
- billcheck/denial.py: 11 reasons found by fixed rules from the printed words and CARC code numbers (X12 list is
  copyrighted: only numbers are matched, explanations are ours). Reasons a call usually fixes (billing error, other
  insurance, eligibility, late filing, duplicate, bundling) say so instead of sending people to an appeal.
- Deadlines from official pages: ACA plans 180 days for the internal appeal and 4 months for external review
  (HealthCare.gov; Arizona DIFI for state plans), AHCCCS 60 days (ACOM 444), Medicare: printed on the notice.
  Emergency care: no prior approval and in-network cost share (No Surprises Act).
- API POST /denial and GET /denial/reasons; nothing logged or stored. Tests: 56 passed; ruff, eslint, tsc clean.

## B1: "A collector is after me" (2026-11-16)
- New door and page (#/collections): who sent it (collector, provider, court), first-notice date, date of care,
  amount and interest rate -> rights and next steps, and a dispute letter. English and Spanish.
- billcheck/collection_letter.py: Regulation F dispute window (30 days after the validation notice; collection
  stops until verification); Arizona Prop 209 interest cap for medical debt from care after Dec 5, 2022 (3% or the
  one-year Treasury yield; upheld by the Court of Appeals in 2024); credit bureaus' voluntary medical debt policy
  (under $500 not reported, one-year wait, paid removed; CFPB rule vacated July 2025); 501(r) 240-day assistance
  window; court papers -> free legal aid (Step Up to Justice, AZLawHelp). Tests: 57 passed; lint and types clean.

## R4: Arizona Marketplace denials and appeals (2026-11-16)
- CMS Transparency in Coverage PUF (PY2027 = 2025 claims, PY2026 = 2024), python -m pipeline.tc_puf; outputs in
  data/processed/r4_*.csv; report research/r4/REPORT.md. National 2024 check: 18.73% vs about 19% (KFF, MoneyGeek).
- Arizona 2025: 16.1% of 8,988,391 in-network claims denied; 0.77 internal appeals per 100 denials; 40.2% of
  appeals overturned (2024: 20.1%, 0.78, 30.4%). Insurer denial rates from about 10% to 50%.
- The denial page shows the 2025 Arizona numbers with the CMS link.

## "You can't be billed for this": AHCCCS and Medicare QMB (2026-12-01)
- New question in the bill check (insured path): AHCCCS, Medicare + QMB, or neither.
- Rule protected_billing: AHCCCS members may not be billed by registered providers except the listed exceptions
  (A.A.C. R9-22-702); QMB members may not be billed Medicare cost sharing by any Medicare provider (CMS MLN7936176,
  Sept 2025). Warning with the balance at stake, a letter paragraph citing the rule, Spanish text.
- Tests: 57 passed (1 needs the database); ruff, eslint and tsc clean.

## Denial before care, extraction benchmark started (2026-12-01)
- "My insurer said no" now has a "care not yet given" path: peer-to-peer review, letter of medical necessity, 30-day
  decision for care not yet given, urgent appeal (within 4 business days) and expedited external review (72 hours),
  covered alternatives. English and Spanish.
- R2 v2 (paper with Dr. Li: extraction framing): research/r2/extraction.py scores every extracted field against the
  ground truth. On clean rendered images both gemma-4-31b-it and our non-AI reader extract 100% of fields
  (3,497 of 3,497 on the confirmatory set), so clean images do not separate the readers. research/r2/degrade.py
  makes reproducible phone-style copies (rotation, perspective, shadow, blur, noise, JPEG) at two levels.
- My visits: follow-up log ("What I did and when to check back"). Each call, letter, records request, appeal,
  assistance application or collector dispute gets a check-back date (HIPAA 30 days for records, 60 days for an
  appeal decision on care already given, practical defaults elsewhere), the next step if nothing happens, and a
  calendar reminder. Stored only on the device. English and Spanish.
- R2 v2 phone-style images: gemma-4-31b-it extracts 97.1% of fields (hard level 72.6%); our local reader 43.9%
  (hard 9.8%). With the rules on top: errors caught 86% vs 59%, amount due right 71% vs 12%. The local reader
  needs deskew and perspective correction before photos can be trusted (research/r2/REPORT.md).
