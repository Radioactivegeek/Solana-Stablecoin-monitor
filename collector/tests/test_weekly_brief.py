import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from weekly_brief import _money, build_weekly_brief


FIXTURE_PATH = (
    Path(__file__).parent / "fixtures" / "weekly_brief_contract.json"
)


def test_weekly_brief_formats_all_assets_and_preserves_unavailable_values() -> None:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    markdown = build_weekly_brief(data)

    for symbol in ("USDC", "USDT", "PYUSD", "USDS", "USDG", "USDe", "USD1"):
        assert f"| {symbol} |" in markdown
    assert "| USDC | $1.000055 | +0.55 bps | $1,200,000.00 | 51.20% | 96.0/100 | Normal | Fresh · 1m 0s |" in markdown
    assert "| USDT | $1.000200 | +2.00 bps | — | — | — | Unknown | Stale · 2h 0m |" in markdown
    assert "Peg Stability" in markdown
    assert "Exit Depth & Slippage" in markdown
    assert "The six pillars are" in markdown
    assert "Protocol & Issuer Guardrail Review" in markdown
    assert "Evidence unavailable" in markdown
    assert "stablecoin issuers, lending and borrowing protocols, vault curators, and depeg risk analysts" in markdown
    assert "Data by CoinGecko API" in markdown
    assert "not smart-contract audits or exploit detection" in markdown
    assert "is not insurance" in markdown
    assert "cannot move funds" in markdown
    assert "$0.00" not in markdown


def test_weekly_brief_calculates_only_observed_endpoint_changes() -> None:
    data = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    markdown = build_weekly_brief(data)

    assert "$0.999800 → $1.000055 (+2.55 bps)" in markdown
    assert "$1,000,000.00 → $1,200,000.00 ($200,000.00; 20.0%)" in markdown
    assert "48.00% → 51.20% (+3.20 percentage points)" in markdown


def test_weekly_brief_formats_negative_dollar_changes() -> None:
    assert _money(-1_307_183.88) == "-$1,307,183.88"
