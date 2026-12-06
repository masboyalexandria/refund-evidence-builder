#!/usr/bin/env python3
"""Refund Evidence Builder — price-drop refund evidence-bundle generator.

Takes three JSON inputs (purchase record, current-price evidence, retailer
policy) and produces an evidence bundle a user can paste into a retailer's
price-adjustment claim form:

  - report.md    human-readable claim summary + verdict + reasons
  - bundle.json  machine-readable: inputs, computed values, SHA-256 of
                 every input file (and of the receipt file, if provided),
                 checker name/version, generation timestamp (UTC)

The tool never files claims, never logs in anywhere, and never touches
money. It only assembles evidence; the user files the claim themselves.

Usage:
  python3 refund_evidence.py build \
      --purchase purchase.json --price current_price.json \
      --policy policy.json --out bundle_dir

  python3 refund_evidence.py verify --bundle bundle_dir

Exit codes: 0 success · 2 invalid input · 3 verification mismatch.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

CHECKER_NAME = "refund-evidence-builder"
CHECKER_VERSION = "0.1.1"

VERDICT_ELIGIBLE = "ELIGIBLE"
VERDICT_NOT_ELIGIBLE = "NOT_ELIGIBLE"
VERDICT_INSUFFICIENT = "INSUFFICIENT_EVIDENCE"

RULES = [
    "INSUFFICIENT_EVIDENCE if the receipt file path is given but the file "
    "does not exist (evidence claimed but absent).",
    "INSUFFICIENT_EVIDENCE if the price evidence was observed on or before "
    "the purchase date (evidence must post-date the purchase).",
    "INSUFFICIENT_EVIDENCE if the price evidence currency (when stated) "
    "differs from the purchase currency.",
    "INSUFFICIENT_EVIDENCE if the price source URL is not an http(s) URL "
    "(provenance too weak to judge).",
    "NOT_ELIGIBLE if days since purchase exceed the retailer's "
    "price-adjustment window.",
    "NOT_ELIGIBLE if the current price is greater than or equal to the "
    "price paid (no drop to claim).",
    "ELIGIBLE otherwise: inside the policy window, current price below "
    "price paid, and evidence complete.",
]


class InputError(Exception):
    """Raised for missing/invalid input fields. Fails loudly, never defaults."""


# --------------------------------------------------------------------------
# Loading and validation
# --------------------------------------------------------------------------

def load_json_file(path: Path, label: str) -> tuple[dict, bytes]:
    if not path.is_file():
        raise InputError(f"{label}: file not found: {path}")
    raw = path.read_bytes()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InputError(f"{label}: not valid UTF-8 JSON ({path}): {exc}") from exc
    if not isinstance(data, dict):
        raise InputError(f"{label}: top-level JSON value must be an object ({path})")
    return data, raw


def _require(data: dict, field: str, label: str):
    if field not in data or data[field] is None:
        raise InputError(f"{label}: missing required field '{field}'")
    return data[field]


def _require_str(data: dict, field: str, label: str) -> str:
    value = _require(data, field, label)
    if not isinstance(value, str) or not value.strip():
        raise InputError(f"{label}: field '{field}' must be a non-empty string")
    return value


def _require_number(data: dict, field: str, label: str) -> float:
    value = _require(data, field, label)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise InputError(f"{label}: field '{field}' must be a number")
    return float(value)


def validate_purchase(data: dict) -> dict:
    label = "purchase record"
    item_name = _require_str(data, "item_name", label)
    retailer = _require_str(data, "retailer", label)
    purchase_date_raw = _require_str(data, "purchase_date", label)
    try:
        purchase_date = date.fromisoformat(purchase_date_raw)
    except ValueError as exc:
        raise InputError(
            f"{label}: field 'purchase_date' must be an ISO date (YYYY-MM-DD), "
            f"got {purchase_date_raw!r}"
        ) from exc
    price_paid = _require_number(data, "price_paid", label)
    if price_paid <= 0:
        raise InputError(f"{label}: field 'price_paid' must be greater than 0")
    currency = _require_str(data, "currency", label)
    if len(currency) != 3 or not currency.isalpha() or currency != currency.upper():
        raise InputError(
            f"{label}: field 'currency' must be a 3-letter uppercase ISO code, "
            f"got {currency!r}"
        )
    order_reference = _require_str(data, "order_reference", label)
    receipt_file = data.get("receipt_file")
    if receipt_file is not None and (not isinstance(receipt_file, str) or not receipt_file.strip()):
        raise InputError(f"{label}: field 'receipt_file' must be a non-empty string when present")
    return {
        "item_name": item_name,
        "retailer": retailer,
        "purchase_date": purchase_date,
        "price_paid": price_paid,
        "currency": currency,
        "order_reference": order_reference,
        "receipt_file": receipt_file,
    }


def validate_price_evidence(data: dict) -> dict:
    label = "current-price evidence"
    current_price = _require_number(data, "current_price", label)
    if current_price < 0:
        raise InputError(f"{label}: field 'current_price' must be 0 or greater")
    source_url = _require_str(data, "source_url", label)
    observed_raw = _require_str(data, "observed_at", label)
    try:
        observed_at = datetime.fromisoformat(observed_raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InputError(
            f"{label}: field 'observed_at' must be an ISO 8601 datetime, "
            f"got {observed_raw!r}"
        ) from exc
    if observed_at.tzinfo is None:
        raise InputError(
            f"{label}: field 'observed_at' must carry a timezone offset "
            f"(e.g. 2026-12-03T12:00:00Z), got {observed_raw!r}"
        )
    currency = data.get("currency")
    if currency is not None and (not isinstance(currency, str) or len(currency) != 3):
        raise InputError(f"{label}: field 'currency' must be a 3-letter ISO code when present")
    return {
        "current_price": current_price,
        "source_url": source_url,
        "observed_at": observed_at,
        "currency": currency,
    }


def validate_policy(data: dict) -> dict:
    label = "retailer policy"
    window_days = _require(data, "window_days", label)
    if isinstance(window_days, bool) or not isinstance(window_days, int):
        raise InputError(f"{label}: field 'window_days' must be an integer")
    if window_days <= 0:
        raise InputError(f"{label}: field 'window_days' must be greater than 0")
    policy_source_url = _require_str(data, "policy_source_url", label)
    return {"window_days": window_days, "policy_source_url": policy_source_url}


# --------------------------------------------------------------------------
# Computation
# --------------------------------------------------------------------------

def sha256_hex(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def compute(purchase: dict, price: dict, policy: dict, receipt_exists: bool) -> dict:
    observed_date = price["observed_at"].date()
    days_since_purchase = (observed_date - purchase["purchase_date"]).days
    inside_window = days_since_purchase <= policy["window_days"]
    price_difference = round(purchase["price_paid"] - price["current_price"], 2)
    percentage = round(price_difference / purchase["price_paid"] * 100, 2)
    potential_recovery = price_difference if (inside_window and price_difference > 0) else 0.0

    reasons: list[str] = []
    insufficient = False
    if purchase["receipt_file"] is not None and not receipt_exists:
        insufficient = True
        reasons.append(
            f"Receipt file path given ({purchase['receipt_file']}) but the file "
            "does not exist — evidence claimed but absent."
        )
    if days_since_purchase <= 0:
        insufficient = True
        reasons.append(
            f"Price evidence observed {observed_date.isoformat()} is not after "
            f"the purchase date {purchase['purchase_date'].isoformat()}."
        )
    if price["currency"] is not None and price["currency"] != purchase["currency"]:
        insufficient = True
        reasons.append(
            f"Price evidence currency {price['currency']} differs from purchase "
            f"currency {purchase['currency']}."
        )
    if not price["source_url"].startswith(("http://", "https://")):
        insufficient = True
        reasons.append(
            f"Price source URL is not an http(s) URL: {price['source_url']!r}."
        )

    if insufficient:
        verdict = VERDICT_INSUFFICIENT
        potential_recovery = 0.0
    elif not inside_window:
        verdict = VERDICT_NOT_ELIGIBLE
        reasons.append(
            f"{days_since_purchase} days since purchase exceeds the "
            f"{policy['window_days']}-day price-adjustment window."
        )
    elif price_difference <= 0:
        verdict = VERDICT_NOT_ELIGIBLE
        if price_difference == 0:
            reasons.append("Current price equals the price paid — no drop to claim.")
        else:
            reasons.append(
                f"Current price is higher than the price paid by "
                f"{abs(price_difference):.2f} {purchase['currency']} — no drop to claim."
            )
    else:
        verdict = VERDICT_ELIGIBLE
        reasons.append(
            f"Inside the {policy['window_days']}-day window "
            f"({days_since_purchase} days since purchase) and the price dropped "
            f"by {price_difference:.2f} {purchase['currency']} ({percentage:.2f}%)."
        )

    return {
        "days_since_purchase": days_since_purchase,
        "inside_window": inside_window,
        "price_difference": price_difference,
        "price_drop_percentage": percentage,
        "potential_recovery": round(potential_recovery, 2),
        "verdict": verdict,
        "reasons": reasons,
    }


# --------------------------------------------------------------------------
# Bundle writing
# --------------------------------------------------------------------------

def money(amount: float, currency: str) -> str:
    return f"{amount:.2f} {currency}"


def render_report(purchase: dict, price: dict, policy: dict, computed: dict,
                  hashes: dict, generated_at: str) -> str:
    cur = purchase["currency"]
    lines = [
        "# Price-Drop Refund Claim — Evidence Summary",
        "",
        f"**Verdict: {computed['verdict']}**",
        "",
        "## Purchase",
        "",
        f"- Item: {purchase['item_name']}",
        f"- Retailer: {purchase['retailer']}",
        f"- Purchase date: {purchase['purchase_date'].isoformat()}",
        f"- Price paid: {money(purchase['price_paid'], cur)}",
        f"- Order / receipt reference: {purchase['order_reference']}",
    ]
    if purchase["receipt_file"] is not None:
        if "receipt_file" in hashes:
            lines.append(
                f"- Receipt file: {purchase['receipt_file']} "
                f"(SHA-256 {hashes['receipt_file']})"
            )
        else:
            lines.append(
                f"- Receipt file: {purchase['receipt_file']} "
                "(MISSING at generation time — see verdict reasons)"
            )
    else:
        lines.append("- Receipt file: not provided (order reference used as proof of purchase)")

    lines += [
        "",
        "## Current price evidence",
        "",
        f"- Current price: {money(price['current_price'], cur)}",
        f"- Source: {price['source_url']}",
        f"- Observed at: {price['observed_at'].isoformat()}",
        "",
        "## Retailer policy",
        "",
        f"- Price-adjustment window: {policy['window_days']} days",
        f"- Policy source: {policy['policy_source_url']}",
        "",
        "## Computation",
        "",
        f"- Days since purchase: {computed['days_since_purchase']}",
        f"- Inside policy window: {'yes' if computed['inside_window'] else 'no'}",
        f"- Price difference: {money(computed['price_difference'], cur)} "
        f"({computed['price_drop_percentage']:.2f}%)",
        f"- Potential recovery: {money(computed['potential_recovery'], cur)}",
        "",
        "## Verdict reasons",
        "",
    ]
    lines += [f"- {reason}" for reason in computed["reasons"]]
    lines += [
        "",
        "## Paste-ready claim text",
        "",
        "> Hello, I purchased "
        f"{purchase['item_name']} on {purchase['purchase_date'].isoformat()} "
        f"(order {purchase['order_reference']}) for "
        f"{money(purchase['price_paid'], cur)}. The current price is "
        f"{money(price['current_price'], cur)} ({price['source_url']}, observed "
        f"{price['observed_at'].isoformat()}), a difference of "
        f"{money(computed['price_difference'], cur)}. This is within your "
        f"{policy['window_days']}-day price-adjustment window "
        f"({policy['policy_source_url']}). Please refund the difference of "
        f"{money(computed['potential_recovery'], cur)} to my original payment method.",
        "",
        "## Decision rules (deterministic)",
        "",
    ]
    lines += [f"{i}. {rule}" for i, rule in enumerate(RULES, start=1)]
    lines += [
        "",
        "## Evidence integrity",
        "",
        f"- Purchase record SHA-256: {hashes['purchase']}",
        f"- Current-price evidence SHA-256: {hashes['price']}",
        f"- Retailer policy SHA-256: {hashes['policy']}",
    ]
    if "receipt_file" in hashes:
        lines.append(f"- Receipt file SHA-256: {hashes['receipt_file']}")
    lines += [
        "",
        f"Generated by {CHECKER_NAME} {CHECKER_VERSION} at {generated_at}. "
        "This bundle assembles evidence only; the claim is filed by the "
        "purchaser. Retailer policies vary and change — confirm the current "
        "policy before filing. This is not legal advice.",
        "",
    ]
    return "\n".join(lines)


def build_bundle(purchase_path: Path, price_path: Path, policy_path: Path,
                 out_dir: Path) -> dict:
    purchase_raw_data, purchase_bytes = load_json_file(purchase_path, "purchase record")
    price_raw_data, price_bytes = load_json_file(price_path, "current-price evidence")
    policy_raw_data, policy_bytes = load_json_file(policy_path, "retailer policy")

    purchase = validate_purchase(purchase_raw_data)
    price = validate_price_evidence(price_raw_data)
    policy = validate_policy(policy_raw_data)

    hashes = {
        "purchase": sha256_hex(purchase_bytes),
        "price": sha256_hex(price_bytes),
        "policy": sha256_hex(policy_bytes),
    }
    receipt_exists = False
    receipt_resolved: Path | None = None
    if purchase["receipt_file"] is not None:
        receipt_resolved = Path(purchase["receipt_file"])
        if not receipt_resolved.is_absolute():
            receipt_resolved = (purchase_path.parent / receipt_resolved).resolve()
        if receipt_resolved.is_file():
            receipt_exists = True
            hashes["receipt_file"] = sha256_hex(receipt_resolved.read_bytes())

    computed = compute(purchase, price, policy, receipt_exists)
    generated_at = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    out_resolved = out_dir.resolve()

    def recorded_path(path: Path) -> str:
        # Paths are recorded relative to the bundle directory so a bundle
        # still verifies after the whole folder is moved or unzipped
        # elsewhere, as long as the inputs move with it.
        return os.path.relpath(path.resolve(), out_resolved)

    bundle = {
        "checker": {"name": CHECKER_NAME, "version": CHECKER_VERSION},
        "generated_at": generated_at,
        "verdict": computed["verdict"],
        "reasons": computed["reasons"],
        "rules": RULES,
        "inputs": {
            "purchase": purchase_raw_data,
            "price_evidence": price_raw_data,
            "policy": policy_raw_data,
        },
        "input_files": {
            "purchase": {"path": recorded_path(purchase_path), "sha256": hashes["purchase"]},
            "price_evidence": {"path": recorded_path(price_path), "sha256": hashes["price"]},
            "policy": {"path": recorded_path(policy_path), "sha256": hashes["policy"]},
        },
        "computed": {
            "days_since_purchase": computed["days_since_purchase"],
            "inside_window": computed["inside_window"],
            "price_difference": computed["price_difference"],
            "price_drop_percentage": computed["price_drop_percentage"],
            "potential_recovery": computed["potential_recovery"],
        },
    }
    if receipt_exists and receipt_resolved is not None:
        bundle["input_files"]["receipt_file"] = {
            "path": recorded_path(receipt_resolved),
            "sha256": hashes["receipt_file"],
        }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "bundle.json").write_text(
        json.dumps(bundle, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    (out_dir / "report.md").write_text(
        render_report(purchase, price, policy, computed, hashes, generated_at),
        encoding="utf-8",
    )
    return bundle


def verify_bundle(bundle_dir: Path) -> list[str]:
    bundle_path = bundle_dir / "bundle.json"
    if not bundle_path.is_file():
        raise InputError(f"bundle.json not found in {bundle_dir}")
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    mismatches: list[str] = []
    for name, entry in bundle.get("input_files", {}).items():
        path = Path(entry["path"])
        if not path.is_absolute():
            # Recorded paths are relative to the bundle directory (older
            # bundles recorded them relative to the working directory;
            # fall back to that when the bundle-relative path is absent).
            bundle_relative = (bundle_dir / path).resolve()
            path = bundle_relative if bundle_relative.is_file() else path
        if not path.is_file():
            mismatches.append(f"{name}: file missing at recorded path {path}")
            continue
        actual = sha256_hex(path.read_bytes())
        if actual != entry["sha256"]:
            mismatches.append(
                f"{name}: SHA-256 mismatch for {path} "
                f"(recorded {entry['sha256']}, actual {actual})"
            )
    return mismatches


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=CHECKER_NAME,
        description="Build a price-drop refund evidence bundle from three JSON inputs.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="build an evidence bundle")
    build.add_argument("--purchase", required=True, help="purchase record JSON")
    build.add_argument("--price", required=True, help="current-price evidence JSON")
    build.add_argument("--policy", required=True, help="retailer policy JSON")
    build.add_argument("--out", required=True, help="output bundle directory")

    verify = sub.add_parser("verify", help="re-hash inputs and compare with bundle.json")
    verify.add_argument("--bundle", required=True, help="bundle directory to verify")

    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            bundle = build_bundle(
                Path(args.purchase), Path(args.price), Path(args.policy), Path(args.out)
            )
            print(f"Verdict: {bundle['verdict']}")
            for reason in bundle["reasons"]:
                print(f"  - {reason}")
            print(f"Bundle written to {args.out} (report.md, bundle.json)")
            return 0
        mismatches = verify_bundle(Path(args.bundle))
        if mismatches:
            print("VERIFICATION FAILED:", file=sys.stderr)
            for mismatch in mismatches:
                print(f"  - {mismatch}", file=sys.stderr)
            return 3
        print("Verification OK: all recorded SHA-256 hashes match.")
        return 0
    except InputError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
