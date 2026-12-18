"""Licensed public tables. Query text and endpoint hosts are never supplied by a model."""

import html
import re
from datetime import UTC, date, datetime
from urllib.parse import quote

from pydantic import Field

from .live import Params, SourceFetchError, get, register


class Indicator(Params):
    indicator: str = Field(default="SP.POP.TOTL", pattern=r"^[A-Z0-9.]{3,30}$")
    year: int = Field(default=0, ge=0, le=2100)


# Only indicators with verified license and unit. Zero selects the latest reporting year.
INDICATORS = {
    "SP.POP.TOTL": ("population", "people"),
    "NY.GDP.MKTP.CD": ("GDP", "current USD"),
    "NY.GDP.PCAP.CD": ("GDP per capita", "current USD"),
    "SP.DYN.LE00.IN": ("life expectancy", "years at birth"),
    "SL.UEM.TOTL.ZS": ("unemployment", "% of labour force, ILO model"),
    "FP.CPI.TOTL.ZG": ("inflation", "annual % change in consumer prices"),
    "AG.LND.FRST.ZS": ("forest area", "% of land area"),
    "ST.INT.ARVL": ("international arrivals", "arrivals"),
    "SP.POP.GROW": ("population growth", "annual %"),
    "NY.GDP.MKTP.KD.ZG": ("GDP growth", "annual %"),
    "SP.DYN.TFRT.IN": ("fertility rate", "births per woman"),
    "SP.URB.TOTL.IN.ZS": ("urban population", "% of total population"),
    "IT.NET.USER.ZS": ("internet users", "% of population"),
    "SH.XPD.CHEX.PC.CD": ("health spending per person", "current USD"),
    "SP.DYN.IMRT.IN": ("infant mortality", "deaths per 1,000 live births"),
}


@register(
    "world-bank",
    "World Bank indicators",
    "Countries",
    "One year of reported country values with each country's region and income group. "
    "Aggregates and missing values excluded. "
    + ", ".join(f"{label} ({code})" for code, (label, _) in INDICATORS.items()),
    "rankings",
    "country iso3 region income_level year indicator unit",
    {"value": "indicator units"},
    "value",
    "Which country has the largest population?",
    Indicator,
    "World Bank, World Development Indicators (arrivals from UN Tourism)",
    "https://data.worldbank.org/indicator",
    "CC BY 4.0, World Bank dataset terms",
    2,
)
def bank(p, http):
    if p.indicator not in INDICATORS:
        raise SourceFetchError("Choose a listed World Bank indicator.", 422)
    label, unit = INDICATORS[p.indicator]
    base = "https://api.worldbank.org/v2/country"
    countries = get(http, base + "?format=json&per_page=400")
    codes = {c["id"]: c for c in countries[1] if c["region"]["id"] != "NA"}
    year = p.year or (2020 if p.indicator == "ST.INT.ARVL" else date.today().year - 1)
    for y in [year] if p.year else [year, year - 1]:
        url = f"{base}/all/indicator/{p.indicator}?format=json&per_page=300&date={y}"
        try:
            info, data = get(http, url)
        except SourceFetchError:
            # The API sometimes rejects a valid page size. Retry the same indicator/year.
            url = (
                f"{base}/all/indicator/{p.indicator}?date={y}&format=json&per_page=400"
            )
            info, data = get(http, url)
        if info["pages"] != 1 or countries[0]["pages"] != 1:
            raise SourceFetchError("Incomplete World Bank response.")
        rows = [
            [r["country"]["value"], r["countryiso3code"],
             (codes[r["countryiso3code"]].get("region") or {}).get("value"),
             (codes[r["countryiso3code"]].get("incomeLevel") or {}).get("value"),
             y, label, unit, r["value"]]
            for r in data or []
            if r["countryiso3code"] in codes
            and r["value"] is not None
            and int(r["date"]) == y
            and r["indicator"]["id"] == p.indicator
        ]
        if len(rows) >= 2:
            return rows, str(y), {"url": url, "updated": info["lastupdated"]}
    raise SourceFetchError("No comparable country observations for that year.", 404)


class ReportYear(Params):
    year: int = Field(default=0, ge=0, le=2100)


@register(
    "tourist-arrivals",
    "International tourist arrivals",
    "Travel",
    "The global top ten destinations, latest published annual ranking. Trips, not unique travellers.",
    "rankings",
    "country year",
    {"arrivals": "millions of arrivals"},
    "arrivals",
    "Which country gets the most tourists?",
    ReportYear,
    "Wikipedia contributors, World Tourism rankings (UN Tourism)",
    "https://en.wikipedia.org/wiki/World_Tourism_rankings",
    "CC BY-SA 4.0, adapted table, same license",
    10,
)
def tourism(p, http):
    url = "https://en.wikipedia.org/wiki/World_Tourism_rankings"
    source = get(http, url, text=True)
    # Only the first global table. Reject changed headers instead of using a regional table.
    table = re.search(r"<table\b[^>]*>.*?</table>", source, re.DOTALL | re.IGNORECASE)
    if not table or "International tourist arrivals (in millions)" not in table[0]:
        raise SourceFetchError("Global arrivals table missing.")

    def clean(s):
        return " ".join(html.unescape(re.sub("<[^>]*>", "", s)).split())

    cells = [
        [clean(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", r, re.DOTALL)]
        for r in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table[0], re.DOTALL)
    ]
    if (
        cells[0][0] != "Destination"
        or not re.match(r"^20\d\d\b", cells[0][1])
        or len(cells) != 11
    ):
        raise SourceFetchError("Global ranking format changed.")
    years = {
        int(label[:4]): i
        for i, label in enumerate(cells[0])
        if re.match(r"^20\d\d\b", label)
    }
    year = p.year or max(years)
    if year not in years:
        raise SourceFetchError(
            "Requested year absent from the published destination table.", 404
        )
    rows = [
        [r[0], year, float(r[years[year]])]
        for r in cells[1:]
        if re.fullmatch(r"\d+(?:\.\d+)?", r[years[year]])
    ]
    return rows, str(year), {"url": url}


@register(
    "crypto-markets",
    "Crypto market snapshot",
    "Money",
    "Top 20 assets by market cap, in USD. Non-commercial demo, not investment advice.",
    "rankings",
    "asset symbol updated",
    {"market_cap": "USD", "price": "USD", "change_24h": "percent"},
    "market_cap",
    "Which crypto has the biggest market cap?",
    Params,
    "Data provided by CoinGecko",
    "https://www.coingecko.com/en/api",
    "CoinGecko keyless API terms, non-commercial attribution, no resale",
    2,
)
def crypto(p, http):
    url = "https://api.coingecko.com/api/v3/coins/markets?vs_currency=usd&per_page=20"
    rows = [
        [
            r["name"],
            r["symbol"],
            r["last_updated"],
            r["market_cap"],
            r["current_price"],
            r.get("price_change_percentage_24h"),
        ]
        for r in get(http, url)
        if r.get("market_cap") is not None
    ]
    return rows, max((r[2] for r in rows), default=None), {"url": url}


class Foods(Params):
    barcodes: str = Field(
        default="3017620422003,5449000000996,7622210449283,5000159484695",
        pattern=r"^\d{8,14}(,\d{8,14}){0,7}$",
    )


@register(
    "food-facts",
    "Packaged food nutrition",
    "Food",
    "Compare up to eight barcodes. Values per 100 g or 100 ml as reported, missing nutrients left blank.",
    "entities",
    "product barcode modified",
    {"sugars": "g", "energy": "kcal", "salt": "g", "protein": "g"},
    "sugars",
    "Compare sugar in Open Food Facts products",
    Foods,
    "Open Food Facts contributors",
    "https://world.openfoodfacts.org/",
    "Open Database License 1.0, attribute and share alike",
)
def nutrition(p, http):
    rows = []
    for code in dict.fromkeys(p.barcodes.split(",")):
        d = get(
            http,
            "https://world.openfoodfacts.org/api/v2/product/"
            + code
            + ".json?fields=product_name,nutriments,last_modified_t",
        )
        product = d.get("product") or {}
        nutrients = product.get("nutriments", {})
        if not nutrients or not product.get("product_name"):
            raise SourceFetchError(f"No named nutrition record for {code}.", 404)
        modified = (
            datetime.fromtimestamp(product["last_modified_t"], UTC).date().isoformat()
        )
        rows.append(
            [product["product_name"], "GTIN " + code, modified]
            + [
                nutrients.get(k + "_100g")
                for k in ("sugars", "energy-kcal", "salt", "proteins")
            ]
        )
    return rows, max(r[2] for r in rows), {"barcodes": p.barcodes}


class Artist(Params):
    artist: str = Field(min_length=1, max_length=90, pattern=r"^[\w .’'&-]+$")


@register(
    "musicbrainz",
    "MusicBrainz album groups",
    "Music",
    "First release dates, excluding live albums, compilations and other secondary types. Up to 100 release groups.",
    "over time",
    "artist album first_release",
    {"year": "year"},
    "year",
    "Show albums by Coldplay",
    Artist,
    "MusicBrainz contributors",
    "https://musicbrainz.org/",
    "Core metadata CC0, MusicBrainz non-commercial web service, one request per second",
)
def albums(p, http):
    base = "https://musicbrainz.org/ws/2/"
    if re.fullmatch(r"[a-f0-9-]{36}", p.artist):
        artist = get(http, base + "artist/" + p.artist + "?fmt=json")
    else:
        artists = get(http, base + "artist?query=" + quote(p.artist) + "&fmt=json")[
            "artists"
        ]
        candidates = [
            a
            for a in artists
            if a["name"].casefold() == p.artist.casefold() and a["score"] == 100
        ]
        if len(candidates) != 1:
            raise SourceFetchError(
                "Choose one exact artist using a MusicBrainz artist ID.", 422
            )
        artist = candidates[0]
    mid = artist["id"]
    if not re.fullmatch(r"[a-f0-9-]{36}", mid):
        raise SourceFetchError("Invalid artist ID.")
    url = base + f"release-group?artist={mid}&type=album&limit=100&fmt=json"
    data = get(http, url)
    rows = [
        [
            artist["name"],
            r["title"],
            r["first-release-date"],
            int(r["first-release-date"][:4]),
        ]
        for r in data["release-groups"]
        if r.get("first-release-date")
        and r.get("primary-type") == "Album"
        and not r["secondary-types"]
    ]
    return (
        rows,
        max((r[2] for r in rows), default=None),
        {"url": url, "truncated": data["release-group-count"] > 100},
    )


class Wiki(Params):
    entity: str = Field(default="Q30", pattern=r"^Q[1-9]\d{0,10}$")
    properties: str = Field(
        default="P1082", pattern=r"^P[1-9]\d{0,9}(,P[1-9]\d{0,9}){0,5}$"
    )
    scope: str = Field(default="entity", pattern=r"^(entity|instances)$")


@register(
    "wikidata",
    "Wikidata properties",
    "Knowledge",
    "One subject/property/value per row, for an item or direct instances of a class. Capped at 200 facts.",
    "entities",
    "item label property value",
    {"number": "raw numeric value"},
    "number",
    "Wikidata Q30 P1082,P2046",
    Wiki,
    "Wikidata contributors",
    "https://www.wikidata.org/",
    "CC0 1.0, preferred truthy statements",
)
def wikidata(p, http):
    targets = (
        "VALUES ?item { wd:" + p.entity + " }"
        if p.scope == "entity"
        else "?item wdt:P31 wd:" + p.entity + " ."
    )
    props = " ".join("wdt:" + v for v in p.properties.split(","))
    query = (
        "SELECT ?item ?itemLabel ?prop ?v ?vLabel WHERE { "
        + targets
        + " VALUES ?prop { "
        + props
        + ' } ?item ?prop ?v . SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } } ORDER BY ?item ?prop LIMIT 201'
    )
    url = "https://query.wikidata.org/sparql?format=json&query=" + quote(query, safe="")
    facts = get(http, url)["results"]["bindings"]
    rows = []
    for b in facts[:200]:
        raw = b["v"]["value"]
        numeric = (
            float(raw)
            if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", raw)
            and b["v"].get("datatype", "").endswith(("#decimal", "#integer", "#double"))
            else None
        )
        rows.append(
            [
                b["item"]["value"].split("/")[-1],
                b["itemLabel"]["value"],
                b["prop"]["value"].split("/")[-1],
                b.get("vLabel", b["v"])["value"],
                numeric,
            ]
        )
    return rows, None, {"url": url, "truncated": len(facts) > 200}
