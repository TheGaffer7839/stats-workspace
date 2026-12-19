import os
import re
from io import BytesIO

import pandas as pd
from fastapi import FastAPI, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import Field, JsonValue, ValidationError

from api.sweeps import sweep
from api.demo_limits import DemoQuota, PublicDemoGuard, positive_limit
from contract import Design, Model, Result
from contract.experiments import Sweep, SweepHistory, SweepRequest
from evidence import MonidClient, MonidError, football_evidence
from evidence.discovery import Discovery, csv_bytes
from discovery.planner import plan as plan_discovery
from evidence.entities import entity_comparison
from llm.client import Client, ProviderError
from llm.interpret import Interpretation, interpret
from llm.planning import (
    Confirmation,
    InvalidPlan,
    Plan,
    PlanRequest,
    confirm,
    make_plan,
)
from registry import METHODS
from registry.catalogue import catalogue
from store import Store
from textdata import TextRequest, make_preview, to_csv
from textdata import units as text_units
from sources import (
    SourceFetchError,
    build_grid,
    default_http_get,
    fetch_entry,
    football_grid,
    get_entry,
    headline,
    list_entries,
    public,
    sufficiency,
    to_csv_bytes,
)
from sources.select import suggest as suggest_source
import advanced
from advanced import answer, followup, views
from sources import ranking, summaries
from sources.select import SourceProposal
from brain import routes as brain_routes
from brain import adjust as brain_adjust
from brain.interpret import blocking as reading_blocks
from brain.source import choose_catalogue, need as data_need
from brain import quick as brain_quick


class EvidenceSearch(Model):
    claim: str = Field(min_length=3, max_length=400)
    purpose: str = Field(default="tables", pattern="^(tables|prices)$")


class EvidenceFetch(Model):
    urls: list[str] = Field(min_length=1, max_length=3)


class DiscoverySearch(Model):
    question: str = Field(min_length=3, max_length=400)
    research: bool = False


class DiscoveryPreview(Model):
    search_id: str = Field(min_length=32, max_length=32)
    index: int = Field(ge=0, le=7)


class DiscoveryImport(Model):
    preview_id: str = Field(min_length=32, max_length=32)


class DiscoverPlan(Model):
    question: str = Field(min_length=3, max_length=400)


class ShoppingSearch(Model):
    query: str = Field(min_length=3, max_length=250)
    country: str = Field(default="us", pattern="^(us|in|gb)$")
    confirm: bool = False


class Changes(Model):
    params: dict[str, JsonValue] = Field(default_factory=dict)


class TextConfirm(Model):
    session_id: str | None = None


class CatalogueFetch(Model):
    entry_id: str = Field(min_length=1, max_length=80)
    params: dict[str, JsonValue] = Field(default_factory=dict)
    session_id: str | None = None
    numeric: str | None = Field(None, max_length=80)


class CatalogueAnalyze(Model):
    dataset_id: str
    numeric: str = Field(min_length=1, max_length=80)
    group: str | None = Field(None, max_length=80)
    outcome: str | None = Field(None, max_length=80)
    lo: float | None = None
    hi: float | None = None
    filter_column: str | None = Field(None, max_length=80)
    filter_value: str | None = Field(None, max_length=160)


class CatalogueSuggest(Model):
    question: str = Field(min_length=3, max_length=400)


def profile_of(raw):
    df = parse(raw)
    return {
        "columns": list(df),
        "dtypes": df.dtypes.astype(str).to_dict(),
        "missing": df.isna().sum().to_dict(),
        "n": len(df),
    }


class Run(Changes):
    dataset_id: str
    method: str
    question: str
    design: Design


def parse(raw):
    if b"\x00" in raw:
        raise ValueError("Invalid CSV")
    df = pd.read_csv(BytesIO(raw), encoding="utf-8-sig", low_memory=False)
    if df.empty or not isinstance(df.index, pd.RangeIndex):
        raise ValueError("Expected CSV header and matching data rows")
    return df


def metrics(r):
    items = {s.name: (s.value, s.unit) for s in r.stats}
    if r.test:
        for name in ("statistic", "p", "df"):
            value = getattr(r.test, name)
            if value is not None:
                items[name] = (value, None)
    return items


def compare(a, b):
    left, right = metrics(a), metrics(b)
    same = (
        a.method == b.method
        and a.design.variables == b.design.variables
        and a.design.sampling == b.design.sampling
        and a.design.unit == b.design.unit
        and [g.label for g in a.design.groups or []]
        == [g.label for g in b.design.groups or []]
    )
    rows = []
    for name in sorted(left.keys() | right.keys()):
        x, u = left.get(name, (None, None))
        y, v = right.get(name, (None, None))
        ok = (
            same
            and u == v
            and isinstance(x, (int, float))
            and isinstance(y, (int, float))
        )
        row = {"name": name, "comparable": ok}
        if name in left:
            row["a"] = x
        if name in right:
            row["b"] = y
        if ok:
            row["absolute_difference"] = abs(x - y)
        rows.append(row)
    return {"a": a, "b": b, "metrics": rows}


def create_app(path=None, llm_client=None, monid_client=None, http_client=None):
    app = FastAPI(title="Statistics workspace")
    store = Store(path or os.environ.get("STATS_DB", "var/workspace.sqlite3"))
    app.state.store = store
    app.state.llm = llm_client if llm_client is not None else Client()
    app.state.monid = monid_client if monid_client is not None else MonidClient()
    discovery = Discovery(app.state.monid)
    app.state.http = http_client if http_client is not None else default_http_get

    public_demo = os.environ.get("BREAKPOINT_PUBLIC_DEMO") == "1"
    revision = os.environ.get("BREAKPOINT_BUILD_REVISION", "")

    @app.get("/healthz")
    def healthz():
        if re.fullmatch(r"[0-9a-f]{40}", revision):
            return JSONResponse({"ok": True, "revision": revision, "public_demo": public_demo},
                                headers={"Cache-Control": "no-store"})
        return {"ok": True}

    if public_demo:
        quota = DemoQuota(positive_limit(os.getenv("BREAKPOINT_EVIDENCE_HOURLY"), 80))
        pinned_quota = DemoQuota(positive_limit(os.getenv("BREAKPOINT_PINNED_HOURLY"), 120))
        # GETs are local, deterministic reads. POSTs share one hourly allowance
        # across live evidence fetches and LLM steps; paid shopping stays out.
        read = re.compile(
            r"^/(healthz|evidence/football|methods|catalogue|compare"
            r"|datasets/[^/]+(?:/adjust)?$|runs/[^/]+|sessions/[^/]+/(history|integrity))$"
        )
        write = re.compile(
            r"^/(evidence/(search|fetch|prices|discover|preview|read|import)|datasets/from-text(/[^/]+/confirm)?"
            r"|datasets|runs(/[^/]+/(rerun|sweep|interpret))?|plan(/[^/]+/confirm)?"
            r"|catalogue/(fetch|analyze|suggest)"
            r"|datasets/[^/]+/(answer|followup|view)|datasets/[^/]+/advanced/(suggest|plan)|demo/students|brain/(interpret|source|answer|adjust(/open|/text|/calc)?))$"
        )

        app.add_middleware(PublicDemoGuard, quota=quota, pinned_quota=pinned_quota, read=read, write=write)

    @app.exception_handler(MonidError)
    def evidence_unavailable(request, exc):
        return JSONResponse({"detail": str(exc)}, 502)

    @app.post("/evidence/search")
    def search_evidence(body: EvidenceSearch):
        return app.state.monid.search(body.claim, purpose="prices") if body.purpose == "prices" else app.state.monid.search(body.claim)

    @app.post("/evidence/fetch")
    def fetch_evidence(body: EvidenceFetch):
        return app.state.monid.fetch(body.urls)

    @app.post("/evidence/prices")
    def fetch_prices(body: EvidenceFetch):
        return app.state.monid.fetch_prices(body.urls)

    @app.post("/evidence/discover")
    def discover_dataset(body: DiscoverySearch):
        return discovery.search(body.question, research=body.research)

    @app.post("/evidence/preview")
    def preview_dataset(body: DiscoveryPreview):
        return discovery.preview(body.search_id, body.index)

    @app.post("/evidence/read")
    def read_evidence_source(body: DiscoveryPreview):
        return discovery.read(body.search_id, body.index)

    @app.post("/evidence/import")
    def import_dataset(body: DiscoveryImport):
        item = discovery.get(body.preview_id)
        raw = csv_bytes(item["rows"])
        df = parse(raw)
        if df.isin([float("inf"), float("-inf")]).any().any():
            raise ValueError("Source table contains non-finite numbers; choose another table.")
        profile = headline(df)
        comparison = entity_comparison(item["rows"], item["question"])
        numeric = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and df[c].count() >= 5]
        analysis = None
        if comparison is None and len(numeric) == 1:
            try:
                analysis = build_grid(df, numeric[0])
            except ValueError:
                pass
        info = store.upload(raw, None)
        return {**info, "source": "monid:dataset", "entry": None,
                "question": item["question"], "units": {}, "profile": profile,
                "sufficiency": None, "analysis": analysis, "analysis_error": None,
                "meta": item["meta"], "comparison": comparison}

    @app.post("/discover/plan")
    def discover_plan(body: DiscoverPlan):
        """Plan the data need and the search before any search runs (ops 023/024).
        The reading comes first; the keyword planner only runs when no model is available."""
        try:
            item = brain_routes.read(app.state.llm, body.question)
        except (ProviderError, ValidationError):
            return plan_discovery(body.question, llm=app.state.llm)
        return brain_routes.plan_from_reading(item, body.question)

    @app.post("/evidence/shopping")
    def shopping(body: ShoppingSearch):
        return app.state.monid.shopping(body.query, body.country, body.confirm)

    @app.get("/evidence/football")
    def football_pack():
        """Curated StatsBomb Premier League 2015/16 cutoff grid with provenance."""
        try:
            return football_evidence()
        except (OSError, ValueError) as exc:
            raise HTTPException(503, f"Football evidence pack unavailable: {exc}") from exc

    @app.get("/catalogue")
    def catalogue_list():
        return {"entries": list_entries()}

    @app.post("/catalogue/suggest")
    def catalogue_suggest(body: CatalogueSuggest) -> dict:
        """Read the question first, then match the catalogue on columns and coverage.
        The older rule router only runs when no model is available."""
        reading = None
        try:
            item = brain_routes.read(app.state.llm, body.question)
            reading = brain_routes.reading_json(item, body.question)
            stop = reading_blocks(item)
            if stop:
                proposal = SourceProposal(entry_id=None, why=stop[0].message, fallback="text", matched="none")
            else:
                need = data_need(item)
                pick = choose_catalogue(app.state.llm, item, need, question=body.question)
                if pick:
                    proposal = SourceProposal(entry_id=pick["entry_id"], params=pick["params"], why=pick["why"],
                                              fallback="none", matched="model")
                else:
                    proposal = SourceProposal(entry_id=None, matched="none", fallback="monid",
                                              why=f"No catalogued source holds {need['summary']}.")
        except (ProviderError, ValidationError):
            proposal = suggest_source(app.state.llm, body.question, app.state.http)
        out = {"proposal": proposal.model_dump(mode="json"), "entries": list_entries()}
        if reading is not None:
            out["reading"] = reading
        return out

    @app.post("/catalogue/fetch")
    def catalogue_fetch(body: CatalogueFetch):
        entry = get_entry(body.entry_id)
        if entry is None:
            raise HTTPException(404, "Unknown source entry")
        if body.numeric is not None:
            allowed = {c["name"] for c in entry.schema if c["kind"] == "quantity" and c["name"] != entry.primary.get("outcome")}
            if body.numeric not in allowed:
                raise HTTPException(422, "That measure is not available in this source.")
        try:
            result = fetch_entry(body.entry_id, body.params, app.state.http)
        except SourceFetchError as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        df = pd.DataFrame(result.rows, columns=result.columns)
        info = store.upload(to_csv_bytes(df), body.session_id)
        store.set_units(info["dataset_id"], result.units)
        analysis, analysis_error = None, None
        try:
            primary = dict(entry.primary)
            if body.numeric is not None:
                primary["numeric"] = body.numeric
            if primary.get("group") and df[primary["group"]].nunique() < 2:
                primary["group"] = None
            analysis = (
                football_grid(df)
                if entry.id == "football-pl-2015-16"
                else build_grid(df, **primary)
            )
        except ValueError as exc:
            analysis_error = str(exc)
        return {
            **info,
            "source": f"catalogue:{entry.id}",
            "entry": public(entry),
            "units": result.units,
            "profile": headline(df),
            "sufficiency": sufficiency(entry, df),
            "analysis": analysis,
            "analysis_error": analysis_error,
            "meta": result.meta,
        }

    @app.post("/demo/football/open")
    def pinned_football_open():
        # Fixed local snapshot; no caller-selected source, session, or provider.
        return catalogue_fetch(CatalogueFetch(entry_id="football-pl-2015-16"))

    @app.post("/catalogue/analyze")
    def catalogue_analyze(body: CatalogueAnalyze):
        ds = store.dataset(body.dataset_id)
        df = parse(ds["file"])
        try:
            group = body.group
            if (body.filter_column is None) != (body.filter_value is None):
                raise ValueError("Provide both a filter column and value.")
            if body.filter_column is not None:
                if body.filter_column not in df.columns:
                    raise ValueError("Unknown filter column.")
                df = df[df[body.filter_column].notna() & (df[body.filter_column].astype(str) == body.filter_value)].copy()
                if df.empty:
                    raise ValueError("No rows match that filter.")
                # A selected category no longer needs a between-category view.
                if group == body.filter_column:
                    group = None
            if group in df.columns and df[group].nunique() < 2:
                group = None
            return build_grid(
                df, body.numeric, group=group, outcome=body.outcome,
                lo=body.lo, hi=body.hi,
            )
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/demo/football/analyze")
    def pinned_football_analyze(body: CatalogueAnalyze):
        # This lower-cost path cannot analyze arbitrary uploads or call a provider.
        if (body.numeric, body.group, body.outcome) != ("share", "opponent_tier", "won"):
            raise HTTPException(422, "This path only analyzes the pinned football snapshot.")
        if not ((body.lo is None and body.hi is None) or
                (body.lo is not None and body.hi is not None and 0 <= body.lo < body.hi <= 100)):
            raise HTTPException(422, "Invalid pinned football range.")
        result = fetch_entry("football-pl-2015-16", {}, app.state.http)
        df = pd.DataFrame(result.rows, columns=result.columns)
        if store.dataset(body.dataset_id)["file"] != to_csv_bytes(df):
            raise HTTPException(422, "Dataset does not match the pinned football snapshot.")
        choices = set(df["opponent_tier"].dropna().astype(str))
        if not ((body.filter_column is None and body.filter_value is None) or
                (body.filter_column == "opponent_tier" and body.filter_value in choices)):
            raise HTTPException(422, "Invalid pinned football filter.")
        return catalogue_analyze(body)

    @app.post("/datasets/{id}/advanced/suggest")
    def advanced_suggest(id: str, body: advanced.SuggestRequest | None = None):
        """Registry methods that fit this dataset, plus what is missing. Rules only."""
        body = body or advanced.SuggestRequest()
        ds = store.dataset(id)
        entry = get_entry(body.entry_id) if body.entry_id else None
        return {
            "dataset_id": id,
            **advanced.suggest(
                parse(ds["file"]), store.units(id), entry, body.numeric,
                body.threshold, body.direction, ds["hash"],
            ),
        }

    @app.post("/datasets/{id}/advanced/plan")
    def advanced_plan(id: str, body: advanced.PlanRequest):
        """A one-candidate plan for a picked suggestion; run it via /plan/{id}/confirm."""
        ds = store.dataset(id)
        if ds["session_id"] != body.session_id:
            raise HTTPException(404, "Dataset not found in session")
        original = parse(ds["file"])
        data, item = advanced.make_plan(original, body)
        target = id
        if body.derive or not data.columns.equals(original.columns):
            target = store.upload(to_csv_bytes(data), body.session_id)["dataset_id"]
            if not (body.derive or {}).get("crosstab"):
                store.set_units(target, store.units(id))
        store.save_plan(target, item)
        return {"plan": item.model_dump(mode="json"), "dataset_id": target}

    def run_answer(id, question, value=None, group=None):
        ds = store.dataset(id)
        df = parse(ds["file"])
        if ranking.is_ranking(df):
            return ranking.answer(df, store.units(id), question)
        # The reading decides the measure and the depth; keyword parsing is the fallback.
        reading = brain_routes.cached_reading(question) if value is None and group is None else None
        if reading is not None and not reading_blocks(reading):
            hint = brain_routes.hints(question)
            column = hint.get("value") if hint.get("value") in df.columns else brain_routes.measure_column(df, reading)
            if column and reading.depth == "quick fact":
                fact = brain_quick.frame_fact(df, store.units(id), reading, column)
                if fact is not None:
                    return summaries.summary(fact["line"], pd.DataFrame(fact["rows"]))
            direct = summaries.describe(df, question)
            if direct is not None and direct.get("status") == "answered":
                return direct
            value = column
            group = hint.get("group") if hint.get("group") in df.columns and 2 <= df[hint["group"]].nunique() <= 12 \
                else brain_routes.group_column(df, reading)
        direct = summaries.describe(df, question) if value is None and group is None else None
        if direct is not None:
            return direct
        selection = answer.choose(df, store.units(id), question, ds["hash"], value=value, group=group)
        if selection["status"] == "missing":
            return selection
        suggestion = selection["suggestion"]
        plan = advanced_plan(id, advanced.PlanRequest(
            session_id=ds["session_id"], question=question,
            **{k: suggestion[k] for k in ("method", "column_roles", "params", "sampling", "tells", "derive")},
        ))
        result = confirm_plan(plan["plan"]["plan_id"], Confirmation(candidate_rank=1))
        return answer.present(selection, result)

    @app.post("/datasets/{id}/answer")
    def answer_question(id: str, body: answer.Question):
        return run_answer(id, body.question)

    @app.get("/datasets/{id}/adjust")
    def adjust_options(id: str):
        ds = store.dataset(id)
        return {"columns": followup.adjust_options(parse(ds["file"]), store.units(id))}

    @app.post("/datasets/{id}/followup")
    def answer_followup(id: str, body: followup.FollowUpRequest):
        """One validated change on the same data, then the same /answer path."""
        ds = store.dataset(id)
        df = parse(ds["file"])
        units = store.units(id)
        try:
            item = followup.plan(app.state.llm, df, units, body.question, body.followup,
                                 direct=body.change, selection=body.selection)
        except followup.Missing as exc:
            return {"status": "missing", "headline": str(exc), "result": None, "caveats": [],
                    "followup": {"text": body.followup, "label": None, "change": None,
                                 "source": None, "dataset_id": id}}
        target = id
        if item["rows"] is not df:
            target = store.upload(to_csv_bytes(item["rows"]), ds["session_id"])["dataset_id"]
            store.set_units(target, units)
        out = dict(run_answer(target, item["question"], value=item["value"], group=item["group"]))
        out["caveats"] = item["caveats"] + list(out.get("caveats") or [])
        out["followup"] = {"text": body.followup, "label": item["label"],
                           "change": item["change"].model_dump(mode="json"),
                           "source": item["source"], "dataset_id": target,
                           "question": item["question"],
                           "selection": {"value_column": item["value"], "group_column": item["group"]}}
        return out

    @app.post("/datasets/{id}/view")
    def default_view(id: str, body: views.ViewRequest | None = None):
        """The default chart for this data's shape; every number computed here."""
        body = body or views.ViewRequest()
        ds = store.dataset(id)
        return {"dataset_id": id, **views.default_view(
            parse(ds["file"]), store.units(id), body.question, body.numeric, view=body.view)}

    @app.post("/demo/students")
    def demo_students():
        """The offline demo: synthetic students, stored and gridded locally."""
        try:
            raw = advanced.demo_bytes()
        except OSError as exc:
            raise HTTPException(503, "The demo file demo/students.csv is missing.") from exc
        df = parse(raw)
        info = store.upload(raw, None)
        demo = advanced.DEMO
        store.set_units(info["dataset_id"], demo["units"])
        analysis, analysis_error = None, None
        try:
            analysis = build_grid(df, demo["numeric"], group=demo["group"])
        except ValueError as exc:
            analysis_error = str(exc)
        return {
            **info,
            "source": "demo:students",
            "entry": None,
            "question": demo["question"],
            "why": demo["why"],
            "units": demo["units"],
            "profile": headline(df),
            "sufficiency": None,
            "analysis": analysis,
            "analysis_error": analysis_error,
            "meta": {"offline": True},
        }

    @app.exception_handler(LookupError)
    def missing(request, exc):
        return JSONResponse({"detail": str(exc)}, 404)

    @app.exception_handler(ValueError)
    def invalid(request, exc):
        return JSONResponse({"detail": str(exc)}, 422)

    @app.post("/datasets")
    def upload(file: UploadFile, session_id: str | None = Form(None)):
        raw = file.file.read(10 * 1024 * 1024 + 1)
        if len(raw) > 10 * 1024 * 1024:
            raise HTTPException(413, "CSV exceeds 10 MiB")
        profile = profile_of(raw)
        return dict(**store.upload(raw, session_id), profile=profile)

    @app.get("/datasets/{id}")
    def dataset_csv(id: str):
        """The exact CSV bytes a stored dataset was computed from."""
        ds = store.dataset(id)
        return Response(
            content=ds["file"],
            media_type="text/csv",
            headers={
                "Content-Disposition": f'attachment; filename="breakpoint-{id[:12]}.csv"'
            },
        )

    @app.post("/datasets/from-text")
    def from_text(body: TextRequest):
        """Preview a table read from plain text. Nothing is stored as a dataset yet."""
        if body.session_id is not None:
            store.session_exists(body.session_id)
        try:
            preview = make_preview(app.state.llm, body)
        except ProviderError:
            raise HTTPException(
                502,
                "This text needs the language model, which is not available here "
                "(set LLM_BASE_URL, LLM_API_KEY and LLM_MODEL). Clean tables — "
                "comma, tab or semicolon separated — read without it.",
            ) from None
        store.save_preview(preview)
        return preview

    @app.post("/datasets/from-text/{id}/confirm")
    def confirm_text(id: str, body: TextConfirm | None = None):
        preview, _ = store.preview(id)
        if preview["status"] == "unreadable":
            raise HTTPException(422, "Nothing readable to save; edit the text and try again.")
        raw = to_csv(preview)
        sid = (body.session_id if body else None) or preview.get("session_id")
        units = text_units(preview)
        info, created = store.confirm_preview(id, raw, sid, units)
        return dict(**info, profile=profile_of(raw), units=units,
                    source="text", created=created)

    def execute(body, parent=None):
        if body.method not in METHODS:
            raise ValueError("Unknown method")
        ds = store.dataset(body.dataset_id)
        method = METHODS[body.method](
            ds["session_id"], body.question, ds["hash"], parent
        )
        result = method.run(parse(ds["file"]), body.design, body.params)
        return store.save(body.dataset_id, result)

    @app.post("/runs")
    def run(body: Run) -> Result:
        return execute(body)

    @app.post("/runs/{id}/rerun")
    def rerun(id: str, body: Changes) -> Result:
        key, r = store.run(id)
        return execute(
            Run(
                dataset_id=key,
                method=r.method,
                question=r.question,
                design=r.design,
                params=r.provenance.execution_params | body.params,
            ),
            id,
        )

    @app.post("/runs/{id}/sweep")
    def run_sweep(id: str, body: SweepRequest) -> Sweep:
        key, parent = store.run(id)
        item = sweep(parent, body, parse(store.dataset(key)["file"]))
        store.save_sweep(item)
        return Sweep(sweep_id=item.sweep_id, param=item.param, points=item.points)

    @app.get("/runs/{id}")
    def get(id: str) -> Result:
        return store.run(id)[1]

    @app.get("/compare")
    def comparison(a: str, b: str):
        return compare(store.run(a)[1], store.run(b)[1])

    @app.get("/sessions/{id}/history")
    def history(id: str) -> list[Result | SweepHistory]:
        return store.history(id)

    @app.get("/sessions/{id}/integrity")
    def integrity(id: str):
        return store.integrity(id)

    @app.exception_handler(ProviderError)
    def provider_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 502)

    @app.get("/methods")
    def methods():
        return catalogue()

    @app.post("/plan")
    def plan(body: PlanRequest) -> Plan:
        ds = store.dataset(body.dataset_id)
        if ds["session_id"] != body.session_id:
            raise HTTPException(404, "Dataset not found in session")
        try:
            item = make_plan(
                app.state.llm,
                body.question,
                parse(ds["file"]),
                store.units(body.dataset_id),
            )
        except InvalidPlan as exc:
            raise HTTPException(422, detail=exc.args[0]) from exc
        store.save_plan(body.dataset_id, item)
        return item

    @app.post("/plan/{plan_id}/confirm")
    def confirm_plan(plan_id: str, body: Confirmation) -> Result:
        row = store.plan(plan_id)
        item = Plan.model_validate_json(row["payload"])
        choice, design = confirm(
            item, body, parse(store.dataset(row["dataset_id"])["file"])
        )
        return execute(
            Run(
                dataset_id=row["dataset_id"],
                method=choice.method,
                params=choice.params,
                question=item.question,
                design=design,
            )
        )

    @app.post("/runs/{id}/interpret")
    def explain(id: str) -> Interpretation:
        _, result = store.run(id)
        snapshot = store.integrity(result.session_id)
        revision = snapshot["correction_revision"]
        cached = store.interpretation(id, revision)
        if cached:
            return Interpretation.model_validate_json(cached)
        item = interpret(app.state.llm, result, snapshot)
        store.cache_interpretation(id, revision, item)
        return item

    brain_routes.register(app, store=store, discovery=discovery, parse=parse)
    brain_adjust.register(app, store=store, discovery=discovery, parse=parse)
    return app
