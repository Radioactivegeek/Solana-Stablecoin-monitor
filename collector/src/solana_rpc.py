"""Read-only Helius JSON-RPC helpers for discovering pool-owned token vaults."""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

from coingecko_client import parse_decimal, sanitize_payload
from db import ROOT, update_pool_vault_metadata

TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
TOKEN_PROGRAMS = (TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID)
BASE58_PATTERN = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def _is_pubkey(value: Any) -> bool:
    return isinstance(value, str) and BASE58_PATTERN.fullmatch(value) is not None


def _rpc_call(
    client: httpx.Client,
    rpc_url: str,
    method: str,
    params: list[Any],
) -> tuple[Any, dict[str, Any]]:
    fetched_at = datetime.now(timezone.utc)
    endpoint = f"rpc/{method}"
    record: dict[str, Any] = {
        "source": "helius",
        "endpoint": endpoint,
        "http_status": None,
        "fetched_at": fetched_at,
        "payload_json": None,
    }
    try:
        response = client.post(
            rpc_url,
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
        )
        record["http_status"] = response.status_code
        if response.status_code >= 400:
            record["payload_json"] = {"error": "provider_http_error"}
            return None, record
        try:
            payload = response.json()
        except ValueError:
            record["payload_json"] = {"error": "non_json_response"}
            return None, record
        if not isinstance(payload, dict) or payload.get("error") is not None:
            error = payload.get("error") if isinstance(payload, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            safe_error = code if isinstance(code, int) else "rpc_error"
            record["payload_json"] = {"error": safe_error}
            return None, record
        record["payload_json"] = sanitize_payload(payload)
        return payload.get("result"), record
    except httpx.RequestError as exc:
        record["payload_json"] = {"error": type(exc).__name__}
        return None, record


def _token_account(
    item: Any,
    *,
    expected_program: str | None = None,
) -> dict[str, Any] | None:
    if not isinstance(item, dict) or not _is_pubkey(item.get("pubkey")):
        return None
    account = item.get("account")
    if not isinstance(account, dict):
        return None
    if expected_program is not None and account.get("owner") != expected_program:
        return None
    data = account.get("data")
    parsed = data.get("parsed") if isinstance(data, dict) else None
    info = parsed.get("info") if isinstance(parsed, dict) else None
    if not isinstance(info, dict):
        return None
    mint = info.get("mint")
    token_amount = info.get("tokenAmount")
    if not _is_pubkey(mint) or not isinstance(token_amount, dict):
        return None
    raw_amount = token_amount.get("amount")
    decimals = token_amount.get("decimals")
    if (
        not isinstance(raw_amount, str)
        or not raw_amount.isdigit()
        or isinstance(decimals, bool)
        or not isinstance(decimals, int)
        or not 0 <= decimals <= 30
    ):
        return None
    amount = Decimal(raw_amount) / (Decimal(10) ** decimals)
    return {
        "vault": item["pubkey"],
        "mint": mint,
        "decimals": decimals,
        "amount": amount,
        "authority": info.get("owner"),
    }


def _owner_token_accounts(
    client: httpx.Client,
    rpc_url: str,
    pool_address: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accounts: list[dict[str, Any]] = []
    logs: list[dict[str, Any]] = []
    for program_id in TOKEN_PROGRAMS:
        result, record = _rpc_call(
            client,
            rpc_url,
            "getTokenAccountsByOwner",
            [
                pool_address,
                {"programId": program_id},
                {"encoding": "jsonParsed", "commitment": "confirmed"},
            ],
        )
        logs.append(record)
        values = result.get("value") if isinstance(result, dict) else None
        if not isinstance(values, list):
            continue
        for item in values:
            account = _token_account(item, expected_program=program_id)
            if (
                account is not None
                and account["authority"] == pool_address
                and account["amount"] > 0
            ):
                accounts.append(account)
    return accounts, logs


def _empty_vault_mapping(pool_address: str) -> dict[str, Any]:
    return {
        "pool_address": pool_address,
        "vault_a": None,
        "mint_a": None,
        "decimals_a": None,
        "vault_b": None,
        "mint_b": None,
        "decimals_b": None,
    }


def _resolve_pair(
    pool_address: str,
    accounts: list[dict[str, Any]],
    expected: dict[str, Any] | None,
) -> dict[str, Any]:
    mapping = _empty_vault_mapping(pool_address)
    if expected:
        base_mint = expected.get("base_mint_address")
        quote_mint = expected.get("quote_mint_address")
        if _is_pubkey(base_mint) and _is_pubkey(quote_mint) and base_mint != quote_mint:
            base_accounts = [entry for entry in accounts if entry["mint"] == base_mint]
            quote_accounts = [entry for entry in accounts if entry["mint"] == quote_mint]
            if len(base_accounts) == 1 and len(quote_accounts) == 1:
                base, quote_account = base_accounts[0], quote_accounts[0]
                return {
                    "pool_address": pool_address,
                    "vault_a": base["vault"],
                    "mint_a": base["mint"],
                    "decimals_a": base["decimals"],
                    "vault_b": quote_account["vault"],
                    "mint_b": quote_account["mint"],
                    "decimals_b": quote_account["decimals"],
                }
            return mapping

    if len(accounts) == 2 and accounts[0]["mint"] != accounts[1]["mint"]:
        first, second = accounts
        return {
            "pool_address": pool_address,
            "vault_a": first["vault"],
            "mint_a": first["mint"],
            "decimals_a": first["decimals"],
            "vault_b": second["vault"],
            "mint_b": second["mint"],
            "decimals_b": second["decimals"],
        }
    return mapping


def save_pool_vaults(
    mappings: dict[str, dict[str, Any]],
    *,
    path: Path | None = None,
    connection: Any = None,
) -> Path:
    target = path or ROOT / "collector" / "config" / "pool_vaults.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(
            {"updated_at": datetime.now(timezone.utc).isoformat(), "pools": mappings},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    if connection is not None:
        for pool_address, mapping in mappings.items():
            update_pool_vault_metadata(
                connection, pool_address=pool_address, mapping=mapping
            )
    return target


def discover_pool_vaults(
    pools: list[dict[str, Any]],
    rpc_url: str,
    *,
    pool_tokens: dict[str, dict[str, Any]] | None = None,
    client: httpx.Client | None = None,
    timeout: float = 15.0,
    output_path: Path | None = None,
    connection: Any = None,
) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    """Resolve vaults only when the pool authority and paired mints are unambiguous."""
    if not rpc_url.strip():
        raise ValueError("SOLANA_RPC_URL is required for pool vault discovery.")
    owns_client = client is None
    http = client or httpx.Client(
        timeout=httpx.Timeout(timeout, connect=min(timeout, 8.0))
    )
    mappings: dict[str, dict[str, Any]] = {}
    logs: list[dict[str, Any]] = []
    try:
        for pool in pools:
            pool_address = pool.get("pool_address")
            if not _is_pubkey(pool_address) or pool_address in mappings:
                continue
            accounts, pool_logs = _owner_token_accounts(http, rpc_url, pool_address)
            logs.extend(pool_logs)
            expected = (pool_tokens or {}).get(pool_address)
            mappings[pool_address] = _resolve_pair(pool_address, accounts, expected)
    finally:
        if owns_client:
            http.close()
    save_pool_vaults(mappings, path=output_path, connection=connection)
    return mappings, logs


def parse_multiple_accounts(
    payload: Any,
    expected_vaults: set[str] | None = None,
) -> dict[str, dict[str, Any] | None]:
    if not isinstance(payload, dict):
        return {}
    result = payload.get("result")
    values = result.get("value") if isinstance(result, dict) else None
    if not isinstance(values, list):
        return {}
    output: dict[str, dict[str, Any] | None] = {}
    for item in values:
        if item is None:
            continue
        account = item.get("account")
        if not isinstance(account, dict) or account.get("owner") not in TOKEN_PROGRAMS:
            continue
        parsed = _token_account(item)
        if parsed is None:
            continue
        if expected_vaults is not None and parsed["vault"] not in expected_vaults:
            continue
        output[parsed["vault"]] = {
            "mint": parsed["mint"],
            "decimals": parsed["decimals"],
            "amount": parsed["amount"],
        }
    return output


def fetch_vault_balances(
    vault_map: dict[str, dict[str, Any]],
    rpc_url: str,
    *,
    client: httpx.Client | None = None,
    timeout: float = 15.0,
    batch_size: int = 100,
) -> tuple[dict[str, dict[str, Any] | None], list[dict[str, Any]]]:
    if not rpc_url.strip():
        raise ValueError("SOLANA_RPC_URL is required for vault balance reads.")
    if not 1 <= batch_size <= 100:
        raise ValueError("getMultipleAccounts batch size must be from 1 to 100.")
    vaults = sorted(
        {
            value
            for mapping in vault_map.values()
            for key in ("vault_a", "vault_b")
            if _is_pubkey(value := mapping.get(key))
        }
    )
    balances: dict[str, dict[str, Any] | None] = {vault: None for vault in vaults}
    if not vaults:
        return balances, []

    owns_client = client is None
    http = client or httpx.Client(
        timeout=httpx.Timeout(timeout, connect=min(timeout, 8.0))
    )
    logs: list[dict[str, Any]] = []
    try:
        for start in range(0, len(vaults), batch_size):
            batch = vaults[start : start + batch_size]
            result, record = _rpc_call(
                http,
                rpc_url,
                "getMultipleAccounts",
                [batch, {"encoding": "jsonParsed", "commitment": "confirmed"}],
            )
            logs.append(record)
            if not isinstance(result, dict):
                continue
            values = result.get("value")
            if not isinstance(values, list):
                continue
            for vault, item in zip(batch, values, strict=False):
                if item is None:
                    continue
                if not isinstance(item, dict) or item.get("owner") not in TOKEN_PROGRAMS:
                    continue
                parsed = _token_account(
                    {"pubkey": vault, "account": item}
                )
                if parsed is not None:
                    balances[vault] = {
                        "mint": parsed["mint"],
                        "decimals": parsed["decimals"],
                        "amount": parsed["amount"],
                    }
    finally:
        if owns_client:
            http.close()
    return balances, logs


def compute_dominance_pct(
    reserve_a: Any,
    reserve_b: Any,
    price_a_usd: Any,
    price_b_usd: Any,
) -> Decimal | None:
    values = [
        parse_decimal(value)
        for value in (reserve_a, reserve_b, price_a_usd, price_b_usd)
    ]
    if any(value is None or value < 0 for value in values):
        return None
    amount_a, amount_b, unit_price_a, unit_price_b = values
    assert amount_a is not None and amount_b is not None
    assert unit_price_a is not None and unit_price_b is not None
    side_a = amount_a * unit_price_a
    side_b = amount_b * unit_price_b
    total = side_a + side_b
    if total <= 0:
        return None
    return max(side_a, side_b) / total * Decimal(100)


def compute_stable_pair_dominance_pct(
    mint_a: Any,
    mint_b: Any,
    reserve_a: Any,
    reserve_b: Any,
    price_a_usd: Any,
    price_b_usd: Any,
    verified_stable_mints: set[str],
) -> Decimal | None:
    if (
        not isinstance(mint_a, str)
        or not isinstance(mint_b, str)
        or mint_a not in verified_stable_mints
        or mint_b not in verified_stable_mints
    ):
        return None
    return compute_dominance_pct(
        reserve_a,
        reserve_b,
        price_a_usd,
        price_b_usd,
    )
