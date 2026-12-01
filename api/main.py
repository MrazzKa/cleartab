"""ClearTab API (Feature 1 search, Feature 2 comparison data, Feature 5 provenance, Feature 6 call summary data).

GET /search?q=&plan=&zip=   best-matching launch procedure, up to 10 hospitals sorted by the applicable price
GET /procedures/suggest?q=  autocomplete over launch procedures
GET /plans                  the plan choices (canonical insurers, plus "cash")

Matching is deterministic: PostgreSQL full-text search plus pg_trgm similarity. No ML.
Privacy (proposal 6.1): request logs keep the path only; the query string (procedure, plan, ZIP) is never logged.
Figures per hospital when a file lists several line items for the same code: the median of those items, with
the count and the min-max shown, so nothing is hidden.
"""
import logging
import math
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from api.limits import ReadLimiter
from pipeline.common import DATABASE_URL, PROCESSED

log = logging.getLogger("cleartab")
pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=int(os.environ.get("DB_POOL", "8")), open=False,
                      kwargs={"row_factory": dict_row})
ZCTA: dict[str, tuple[float, float]] = {}
CASH_WORDS = {"", "cash", "none", "no insurance", "uninsured", "self pay", "self-pay"}


@asynccontextmanager
async def lifespan(_app: FastAPI):
    import csv
    with open(PROCESSED / "az_zcta_centroids.csv", newline="") as f:
        ZCTA.update({r["zip"]: (float(r["lat"]), float(r["lon"])) for r in csv.DictReader(f)})
    pool.open()
    yield
    pool.close()


app = FastAPI(title="ClearTab API", version="0.1", lifespan=lifespan)


@app.middleware("http")
async def path_only_log(request: Request, call_next):
    response = await call_next(request)
    log.info("%s %s %s", request.method, request.url.path, response.status_code)  # no query string
    return response


def miles(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 3958.8 * 2 * math.asin(math.sqrt(h))


MATCH_SQL = """
SELECT id, code, code_type, plain_name, description, category, setting,
       GREATEST(similarity(plain_name, %(q)s), similarity(coalesce(synonyms, ''), %(q)s),
                CASE WHEN code = %(q)s THEN 1 ELSE 0 END,
                ts_rank(search_tsv, websearch_to_tsquery('english', %(q)s))) AS score
FROM procedures
WHERE is_launch AND (code = %(q)s OR search_tsv @@ websearch_to_tsquery('english', %(q)s)
                     OR plain_name %% %(q)s OR synonyms %% %(q)s OR word_similarity(%(q)s, synonyms) > 0.5)
ORDER BY score DESC, plain_name
LIMIT %(n)s
"""

# One row per hospital for the procedure: gross, cash, the plan's fixed-dollar negotiated rates, and the
# allowed-amount range for percent / algorithm rates. Dropped rows (flag dropped:*) are excluded.
PRICE_SQL = """
WITH p AS (
  SELECT pr.*, py.canonical_name
  FROM prices pr LEFT JOIN payers py ON py.id = pr.payer_id
  WHERE pr.procedure_id = %(pid)s AND pr.setting IN ('outpatient', 'both')
    AND NOT EXISTS (SELECT 1 FROM unnest(pr.flags) f WHERE f LIKE 'dropped:%%')
)
SELECT h.id, h.ccn, h.name, h.city, h.metro, h.phone, h.latitude, h.longitude, h.completeness_score, h.status,
  sf.url AS source_url, sf.retrieved_at AS downloaded_at, sf.file_last_updated, sf.schema_version,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY p.amount) FILTER (WHERE p.price_type = 'gross') AS gross,
  count(*) FILTER (WHERE p.price_type = 'gross') AS gross_n,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY p.amount) FILTER (WHERE p.price_type = 'cash') AS cash,
  count(*) FILTER (WHERE p.price_type = 'cash') AS cash_n,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY p.amount) FILTER (WHERE p.price_type = 'negotiated_dollar'
      AND p.methodology = 'fixed dollar' AND p.canonical_name = %(plan)s) AS neg_median,
  min(p.amount) FILTER (WHERE p.price_type = 'negotiated_dollar' AND p.methodology = 'fixed dollar'
      AND p.canonical_name = %(plan)s) AS neg_min,
  max(p.amount) FILTER (WHERE p.price_type = 'negotiated_dollar' AND p.methodology = 'fixed dollar'
      AND p.canonical_name = %(plan)s) AS neg_max,
  count(*) FILTER (WHERE p.price_type = 'negotiated_dollar' AND p.methodology = 'fixed dollar'
      AND p.canonical_name = %(plan)s) AS neg_n,
  array_agg(DISTINCT p.methodology) FILTER (WHERE p.canonical_name = %(plan)s
      AND p.price_type LIKE 'negotiated%%') AS plan_methods,
  percentile_cont(0.5) WITHIN GROUP (ORDER BY p.amount) FILTER (WHERE p.price_type = 'allowed_median'
      AND p.canonical_name = %(plan)s) AS allowed_median,
  min(p.amount) FILTER (WHERE p.price_type = 'allowed_p10' AND p.canonical_name = %(plan)s) AS allowed_p10,
  max(p.amount) FILTER (WHERE p.price_type = 'allowed_p90' AND p.canonical_name = %(plan)s) AS allowed_p90,
  count(*) FILTER (WHERE p.canonical_name = %(plan)s) AS plan_rows,
  count(*) FILTER (WHERE p.price_type LIKE 'negotiated%%') AS any_negotiated
FROM p
JOIN hospitals h ON h.id = p.hospital_id
JOIN source_files sf ON sf.id = p.source_file_id
GROUP BY h.id, sf.id
"""

NOT_PUBLISHED_SQL = """
SELECT h.ccn, h.name, h.city, h.metro, h.phone, h.latitude, h.longitude, h.status, h.completeness_score,
       coalesce(h.mrf_url, h.cms_hpt_url) AS url_checked, h.retrieved_at AS checked_at
FROM hospitals h
WHERE h.id <> ALL(%(ids)s) AND (%(metro)s::text IS NULL OR h.metro = %(metro)s)
ORDER BY h.name
"""


def money(x) -> float | None:
    return None if x is None else round(float(x), 2)


def completeness_label(score, status) -> str:
    if score is None:
        return "not checked yet"
    if status == "not published" or float(score) == 0:
        return "not published"
    return "complete" if float(score) >= 80 else "partial"


@app.get("/plans")
def plans():
    with pool.connection() as conn:
        names = [r["canonical_name"] for r in conn.execute(
            "SELECT canonical_name FROM payers WHERE plan_type IS NULL AND canonical_name <> 'other' ORDER BY 1")]
    return {"plans": ["cash"] + names}


@app.get("/procedures/suggest")
def suggest(q: str = Query(..., min_length=2, max_length=80)):
    with pool.connection() as conn:
        rows = conn.execute(MATCH_SQL, {"q": q.strip(), "n": 8}).fetchall()
    return {"suggestions": [{"code": r["code"], "plain_name": r["plain_name"], "category": r["category"]}
                            for r in rows]}


@app.get("/search")
def search(q: str = Query(..., min_length=2, max_length=80), plan: str = "", zip: str = Query("", max_length=10)):
    plan_key = plan.strip()
    is_cash = plan_key.casefold() in CASH_WORDS
    origin = ZCTA.get(zip.strip()[:5]) if zip else None
    with pool.connection() as conn:
        match = conn.execute(MATCH_SQL, {"q": q.strip(), "n": 1}).fetchone()
        if not match:
            raise HTTPException(404, "No launch procedure matches this search.")
        if not is_cash:
            known = conn.execute("SELECT 1 FROM payers WHERE canonical_name = %s", (plan_key,)).fetchone()
            if not known:
                raise HTTPException(422, "Unknown plan. Use GET /plans for the list, or 'cash'.")
        rows = conn.execute(PRICE_SQL, {"pid": match["id"], "plan": plan_key}).fetchall()
        metro = None
        if origin:
            nearest = min(rows, key=lambda r: miles(origin, (r["latitude"], r["longitude"])), default=None)
            metro = nearest["metro"] if nearest else None
        all_ids = [r["id"] for r in rows]
        if metro:  # results stay inside the user's metro area (Tucson or Phoenix)
            rows = [r for r in rows if r["metro"] == metro]
        missing = conn.execute(NOT_PUBLISHED_SQL, {"ids": all_ids, "metro": metro}).fetchall()

    results = []
    for r in rows:
        dist = round(miles(origin, (r["latitude"], r["longitude"])), 1) if origin and r["latitude"] else None
        negotiated = None
        if not is_cash:
            if r["neg_n"]:
                negotiated = {"kind": "negotiated rate", "methodology": "fixed dollar", "median": money(r["neg_median"]),
                              "min": money(r["neg_min"]), "max": money(r["neg_max"]), "rates_count": r["neg_n"]}
            elif r["allowed_median"] is not None:
                negotiated = {"kind": "allowed amount estimate", "methodology": ", ".join(
                    m for m in (r["plan_methods"] or []) if m and m != "fixed dollar") or "percent of charges",
                    "median": money(r["allowed_median"]), "p10": money(r["allowed_p10"]),
                    "p90": money(r["allowed_p90"])}
            elif r["plan_rows"]:
                negotiated = {"kind": "not a dollar amount", "methodology": ", ".join(
                    m for m in (r["plan_methods"] or []) if m) or "unlabelled", "median": None}
            else:
                negotiated = {"kind": "plan not matched", "median": None}
        applicable = money(r["cash"]) if is_cash else (negotiated or {}).get("median")
        results.append({
            "ccn": r["ccn"], "hospital": r["name"], "city": r["city"], "metro": r["metro"], "phone": r["phone"],
            "distance_miles": dist, "distance_note": "straight line from the ZIP code centre" if dist is not None else None,
            "gross": {"amount": money(r["gross"]), "methodology": "gross charge (list price)", "items": r["gross_n"]},
            "cash": {"amount": money(r["cash"]), "methodology": "discounted cash price", "items": r["cash_n"]},
            "negotiated": negotiated, "applicable_price": applicable,
            "completeness": {"score": float(r["completeness_score"]) if r["completeness_score"] is not None else None,
                             "label": completeness_label(r["completeness_score"], r["status"])},
            "provenance": {"source_url": r["source_url"], "downloaded_at": r["downloaded_at"].isoformat(),
                           "file_last_updated": r["file_last_updated"].isoformat() if r["file_last_updated"] else None,
                           "file_version": r["schema_version"]},
        })
    results.sort(key=lambda x: (x["applicable_price"] is None, x["applicable_price"] or 0,
                                x["distance_miles"] if x["distance_miles"] is not None else 1e9))
    return {
        "procedure": {k: match[k] for k in ("code", "code_type", "plain_name", "description", "category")},
        "plan": "cash" if is_cash else plan_key, "zip": zip[:5] or None, "metro": metro,
        "sort": "lowest applicable price first; no price last",
        "explainer": EXPLAINER,
        "results": results[:10],
        "not_published": [{"hospital": m["name"], "city": m["city"],
                           "status": completeness_label(m["completeness_score"], m["status"])
                           if m["completeness_score"] is not None else ("blocked by robots.txt or site"
                                                                        if m["status"] == "blocked" else "not checked yet"),
                           "url_checked": m["url_checked"],
                           "checked_at": m["checked_at"].isoformat() if m["checked_at"] else None}
                          for m in missing],
    }


EXPLAINER = ("These are prices the hospital published for its own part of the care, called the facility charge. "
             "They do not include the doctor's fee, which is billed separately. The gross charge is the list price "
             "that almost no one pays. The cash price is what the hospital says it charges people who pay for "
             "themselves. A negotiated rate is the amount a hospital agreed with an insurance plan; what you pay "
             "depends on your deductible and coinsurance. Your final bill can be different. Call the hospital to "
             "confirm before your visit.")


# ---------------------------------------------------------------- v2: bill check (Features 7 and 8)
from billcheck import demo_cases, run_check  # noqa: E402
from billcheck.models import CheckRequest, CheckResult  # noqa: E402


@app.post("/bill/check", response_model=CheckResult)
def bill_check(req: CheckRequest):
    """Check an EOB and a bill. The body is never logged or stored (only the path is logged)."""
    if req.context.hospital_ccn:
        with pool.connection() as conn:
            return run_check(req, conn)
    return run_check(req)


@app.get("/bill/cases")
def bill_cases():
    """Synthetic demo cases (made-up patients; prices from the hospitals' published files)."""
    return {"cases": demo_cases()}


@app.get("/hospitals")
def hospitals():
    with pool.connection() as conn:
        rows = conn.execute("""SELECT h.ccn, h.name, h.city, h.metro, h.health_system, h.phone, h.status,
                                      EXISTS (SELECT 1 FROM prices p WHERE p.hospital_id = h.id) AS has_prices
                               FROM hospitals h ORDER BY h.metro, h.name""").fetchall()
    return {"hospitals": rows}


# ---------------------------------------------------------------- v2: financial assistance finder (Feature 9)
from billcheck.assistance import AssistanceRequest, evaluate, policies  # noqa: E402


@app.post("/assistance")
def assistance(req: AssistanceRequest):
    """Income and household size are used for this answer only; never logged or stored."""
    return evaluate(req)


@app.get("/assistance/policies")
def assistance_policies():
    return policies()


from datetime import date as _date  # noqa: E402

from pydantic import BaseModel as _BaseModel  # noqa: E402
from pydantic import Field as _Field  # noqa: E402

from billcheck import denial  # noqa: E402


class DenialRequest(_BaseModel):
    text: str = _Field("", max_length=2000)
    codes: list[str] = _Field(default_factory=list, max_length=20)
    reason: str | None = None          # a reason the person picked by hand
    plan: str = "unknown"
    notice_date: _date | None = None
    emergency: bool = False
    pre_service: bool = False          # the insurer refused to approve care not yet given


@app.post("/denial")
def denial_explain(req: DenialRequest):
    """What a claim denial means, what to do and the appeal deadlines. The printed reason is used for this answer
    only; never logged or stored."""
    res = denial.explain(req.text, req.codes, req.plan, req.notice_date, req.emergency, req.pre_service)
    if req.reason in denial.BY_KEY:
        res.reasons = [req.reason] + [k for k in res.reasons if k != req.reason]
        res.letter = denial.letter(res.reasons, req.plan, req.emergency)
        res.call_script = denial.call_script(res.reasons)
    return {"reasons": denial.reason_info(res.reasons), "deadlines": res.deadlines, "letter": res.letter,
            "call_script": res.call_script, "emergency_note": res.emergency_note,
            "pre_service_steps": res.pre_service_steps,
            "sources": [{"title": t, "url": u} for t, u in res.sources]}


@app.get("/denial/reasons")
def denial_reasons():
    return denial.reason_info()


from billcheck import collection_letter as _collections  # noqa: E402


class CollectionRequest(_BaseModel):
    sender: str = "collector"                 # collector | hospital | court
    first_notice: _date | None = None
    service_date: _date | None = None
    interest_rate: float | None = _Field(None, ge=0, le=100)
    amount: float | None = _Field(None, ge=0, le=10_000_000)
    nonprofit: str = "unknown"
    insured: str = "unknown"


@app.post("/collections")
def collections_check(req: CollectionRequest):
    """Rights and next steps for a medical debt in collections. Used for this answer only; never logged or stored."""
    res = _collections.assess(req.sender, req.first_notice, req.service_date, req.interest_rate, req.amount,
                              req.nonprofit, req.insured)
    return {"items": res.items, "letter": res.letter, "sources": [{"title": t, "url": u} for t, u in res.sources]}


# ---------------------------------------------------------------- v2: read a photo (Feature 10, optional)
import base64 as _b64  # noqa: E402
import hashlib as _hashlib  # noqa: E402
import json as _json  # noqa: E402

from pydantic import BaseModel as _Model  # noqa: E402
from pydantic import Field as _Field  # noqa: E402

from billcheck import reader  # noqa: E402


class _Image(_Model):
    data: str           # base64, no data: prefix
    type: str


class _ReadRequest(_Model):
    images: list[_Image] = _Field(min_length=1, max_length=6)
    consent: bool = False


@app.get("/bill/read/status")
def bill_read_status():
    services = reader.providers()
    local = reader.read_mode() == "local"
    return {"available": reader.available(), "mode": reader.read_mode(), "service": reader.service_label(),
            "models": None if local or not services else {k: services[0][1][k] for k in ("text", "vision")}}


@app.get("/bill/examples")
def bill_examples():
    """Synthetic example documents (no real person). They can be read in every READ_MODE."""
    meta = {}
    index = reader.EXAMPLES_DIR / "index.json"
    if index.exists():
        meta = {e["file"]: e for e in _json.loads(index.read_text())}
    return {"examples": [{"name": e["name"], "title": meta.get(e["name"], {}).get("title", e["name"]),
                          "about": meta.get(e["name"], {}).get("about", "")} for e in reader.examples()]}


@app.get("/bill/examples/{name}")
def bill_example_file(name: str):
    if name not in {e["name"] for e in reader.examples()}:
        raise HTTPException(404, "No such example.")
    return FileResponse(reader.EXAMPLES_DIR / name)


_read_limiter = ReadLimiter()
_example_reads: dict[str, reader.ReadResult] = {}     # example documents never change, so one read is enough
_TYPES = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
          ".webp": "image/webp"}


@app.post("/bill/read/example/{name}", response_model=reader.ReadResult)
def bill_read_example(name: str):
    """Read one synthetic example document (works in every READ_MODE except off; read once, then cached)."""
    if name not in {e["name"] for e in reader.examples()}:
        raise HTTPException(404, "No such example.")
    path = reader.EXAMPLES_DIR / name
    data = path.read_bytes()
    key = _hashlib.sha256(data).hexdigest()
    if key not in _example_reads:
        if reader.read_mode() == "off":
            raise HTTPException(403, "Document reading is turned off on this server.")
        try:
            _example_reads[key] = reader.read_document([(data, _TYPES[path.suffix.lower()])])
        except reader.ReaderError as e:
            raise HTTPException(422, str(e)) from e
    return _example_reads[key]


@app.post("/bill/read", response_model=reader.ReadResult)
def bill_read(req: _ReadRequest, request: Request):
    """Documents go to the reading service for this request only; ClearTab does not store or log them."""
    if not req.consent:
        raise HTTPException(400, "Consent is required before a photo is sent to the reading service.")
    try:
        imgs = [(_b64.b64decode(i.data, validate=True), i.type) for i in req.images]
    except ValueError as e:
        raise HTTPException(400, "The photo data is not valid.") from e
    try:
        reader.check_allowed(imgs)
    except reader.ReaderError as e:
        raise HTTPException(403, str(e)) from e
    key = "|".join(_hashlib.sha256(d).hexdigest() for d, _ in imgs)
    if key in _example_reads:
        return _example_reads[key]
    refused = _read_limiter.check(request.client.host if request.client else "unknown")
    if refused:
        raise HTTPException(429, refused)
    try:
        res = reader.read_document(imgs)
    except reader.ReaderError as e:
        raise HTTPException(422, str(e)) from e
    examples = {e["sha256"] for e in reader.examples()}
    if all(h in examples for h in key.split("|")):
        _example_reads[key] = res
    return res


# ---------------------------------------------------------------- v2: Arizona ground ambulance services (ADHS rates)
from billcheck.ambulance import rates as _ambulance_rates  # noqa: E402


@app.get("/ambulance/services")
def ambulance_services():
    """ADHS-approved ground ambulance rates per service (data/processed/az_ground_ambulance_rates.csv)."""
    return {"services": sorted(_ambulance_rates(), key=lambda r: r["entity"])}
