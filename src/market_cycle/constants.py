"""Shared constants for the market-cycle data engine."""

SCHEMA_VERSION = 1

BASE_URL = "https://www.niftyindices.com"
MAPPING_URL = "https://liveindexsa.niftyindices.com/assets/json/IndexMapping.json"

GROUP_TOTAL_RETURN = "Total returns Index Values"
GROUP_PE_PB = "P/E, P/B & Div.Yield values"
GROUP_HISTORICAL = "Historical Index Data"

ENDPOINT_SUBINDEX_TYPES = "/BackPage/gethistoricaltypeSubindexdata"
ENDPOINT_INDICES = "/BackPage/gethistoricaltypeindexdata"
ENDPOINT_TOTAL_RETURN = "/BackPage/getTotalReturnIndexString"
ENDPOINT_PE_PB = "/BackPage/getpepbHistoricaldataDBtoString"
ENDPOINT_HISTORICAL_TABLE = "/BackPage/getHistoricaldatatabletoString"

GROUP_TO_ENDPOINT = {
    GROUP_HISTORICAL: ENDPOINT_HISTORICAL_TABLE,
    GROUP_PE_PB: ENDPOINT_PE_PB,
    GROUP_TOTAL_RETURN: ENDPOINT_TOTAL_RETURN,
}

DATE_FMT_API = "%d-%b-%Y"

METRICS = ("close", "pe", "pb", "div_yield", "roe")

# Curated export universe: (index name as returned by the indices endpoint, segment).
# Every entry was probed live (2026-12-10) to return non-empty total-return and
# PE/PB rows; NIFTY POWER was excluded because its PE/PB series is sparse.
CURATED_INDICES: tuple[tuple[str, str], ...] = (
    ("NIFTY 50", "Broad Market Indices"),
    ("NIFTY NEXT 50", "Broad Market Indices"),
    ("NIFTY 100", "Broad Market Indices"),
    ("NIFTY 200", "Broad Market Indices"),
    ("NIFTY 500", "Broad Market Indices"),
    ("NIFTY MIDCAP 150", "Broad Market Indices"),
    ("NIFTY SMALLCAP 250", "Broad Market Indices"),
    ("NIFTY TOTAL MARKET", "Broad Market Indices"),
    ("NIFTY BANK", "Sectoral Indices"),
    ("NIFTY FINANCIAL SERVICES", "Sectoral Indices"),
    ("NIFTY IT", "Sectoral Indices"),
    ("NIFTY PHARMA", "Sectoral Indices"),
    ("NIFTY FMCG", "Sectoral Indices"),
    ("NIFTY METAL", "Sectoral Indices"),
    ("NIFTY AUTO", "Sectoral Indices"),
    ("NIFTY REALTY", "Sectoral Indices"),
    ("NIFTY OIL & GAS", "Sectoral Indices"),
    ("NIFTY DIVIDEND OPPORTUNITIES 50", "Strategy Indices"),
    ("NIFTY ALPHA 50", "Strategy Indices"),
    ("NIFTY100 QUALITY 30", "Strategy Indices"),
    ("NIFTY500 VALUE 50", "Strategy Indices"),
    ("NIFTY INDIA MANUFACTURING", "Thematic Indices"),
    ("NIFTY INDIA DEFENCE", "Thematic Indices"),
    ("NIFTY INDIA CONSUMPTION", "Thematic Indices"),
    ("NIFTY INFRASTRUCTURE", "Thematic Indices"),
    ("NIFTY CPSE", "Thematic Indices"),
    ("NIFTY MNC", "Thematic Indices"),
)

SEGMENT_BY_INDEX = dict(CURATED_INDICES)
