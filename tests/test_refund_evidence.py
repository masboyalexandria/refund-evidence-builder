#!/usr/bin/env python3
"""Tests for refund_evidence.py — stdlib unittest only.

Run from the repo root:  python3 -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import refund_evidence as reb


def write_json(directory: Path, name: str, data: dict) -> Path:
    path = directory / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class BundleTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.receipt = self.dir / "receipt.txt"
        self.receipt.write_text("RECEIPT\nItem: Widget\nPaid: 100.00\n", encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, purchase_over=None, price_over=None, policy_over=None):
        purchase = {
            "item_name": "Widget Pro",
            "retailer": "Example Store",
            "purchase_date": "2026-11-25",
            "price_paid": 100.00,
            "currency": "USD",
            "order_reference": "ORD-12345",
            "receipt_file": str(self.receipt),
        }
        price = {
            "current_price": 79.99,
            "source_url": "https://example.com/widget-pro",
            "observed_at": "2026-12-03T10:00:00Z",
            "currency": "USD",
        }
        policy = {
            "window_days": 14,
            "policy_source_url": "https://example.com/price-adjustment-policy",
        }
        purchase.update(purchase_over or {})
        price.update(price_over or {})
        policy.update(policy_over or {})
        purchase_path = write_json(self.dir, "purchase.json", purchase)
        price_path = write_json(self.dir, "price.json", price)
        policy_path = write_json(self.dir, "policy.json", policy)
        out_dir = self.dir / "bundle"
        bundle = reb.build_bundle(purchase_path, price_path, policy_path, out_dir)
        return bundle, out_dir

    # -- verdict cases -----------------------------------------------------

    def test_eligible_case(self):
        bundle, out_dir = self.build()
        self.assertEqual(bundle["verdict"], reb.VERDICT_ELIGIBLE)
        computed = bundle["computed"]
        self.assertEqual(computed["days_since_purchase"], 8)
        self.assertTrue(computed["inside_window"])
        self.assertEqual(computed["price_difference"], 20.01)
        self.assertEqual(computed["price_drop_percentage"], 20.01)
        self.assertEqual(computed["potential_recovery"], 20.01)
        self.assertTrue((out_dir / "report.md").is_file())
        self.assertTrue((out_dir / "bundle.json").is_file())
        self.assertIn("receipt_file", bundle["input_files"])
        self.assertEqual(bundle["checker"]["name"], "refund-evidence-builder")

    def test_outside_window_case(self):
        bundle, _ = self.build(
            purchase_over={"purchase_date": "2026-11-01"},
        )
        self.assertEqual(bundle["verdict"], reb.VERDICT_NOT_ELIGIBLE)
        self.assertFalse(bundle["computed"]["inside_window"])
        self.assertEqual(bundle["computed"]["potential_recovery"], 0.0)
        self.assertTrue(any("exceeds" in r for r in bundle["reasons"]))

    def test_price_increased_case(self):
        bundle, _ = self.build(price_over={"current_price": 119.99})
        self.assertEqual(bundle["verdict"], reb.VERDICT_NOT_ELIGIBLE)
        self.assertEqual(bundle["computed"]["price_difference"], -19.99)
        self.assertEqual(bundle["computed"]["potential_recovery"], 0.0)
        self.assertTrue(any("higher than the price paid" in r for r in bundle["reasons"]))

    def test_missing_receipt_file_is_insufficient_evidence(self):
        bundle, _ = self.build(
            purchase_over={"receipt_file": str(self.dir / "does-not-exist.pdf")},
        )
        self.assertEqual(bundle["verdict"], reb.VERDICT_INSUFFICIENT)
        self.assertNotIn("receipt_file", bundle["input_files"])

    def test_evidence_before_purchase_is_insufficient(self):
        bundle, _ = self.build(price_over={"observed_at": "2026-11-20T10:00:00Z"})
        self.assertEqual(bundle["verdict"], reb.VERDICT_INSUFFICIENT)

    # -- validation --------------------------------------------------------

    def test_missing_field_fails_loudly(self):
        purchase = {
            "item_name": "Widget Pro",
            "retailer": "Example Store",
            # purchase_date deliberately missing
            "price_paid": 100.00,
            "currency": "USD",
            "order_reference": "ORD-12345",
        }
        purchase_path = write_json(self.dir, "purchase.json", purchase)
        price_path = write_json(self.dir, "price.json", {
            "current_price": 79.99,
            "source_url": "https://example.com/widget-pro",
            "observed_at": "2026-12-03T10:00:00Z",
        })
        policy_path = write_json(self.dir, "policy.json", {
            "window_days": 14,
            "policy_source_url": "https://example.com/policy",
        })
        with self.assertRaises(reb.InputError) as ctx:
            reb.build_bundle(purchase_path, price_path, policy_path, self.dir / "bundle")
        self.assertIn("purchase_date", str(ctx.exception))

    def test_invalid_currency_fails_loudly(self):
        with self.assertRaises(reb.InputError):
            self.build(purchase_over={"currency": "usd"})

    def test_naive_timestamp_fails_loudly(self):
        with self.assertRaises(reb.InputError):
            self.build(price_over={"observed_at": "2026-12-03T10:00:00"})

    # -- integrity ---------------------------------------------------------

    def test_verify_ok_then_hash_mismatch_detected(self):
        _, out_dir = self.build()
        self.assertEqual(reb.verify_bundle(out_dir), [])
        # Tamper with the price evidence after bundle generation.
        price_path = self.dir / "price.json"
        data = json.loads(price_path.read_text(encoding="utf-8"))
        data["current_price"] = 1.00
        price_path.write_text(json.dumps(data), encoding="utf-8")
        mismatches = reb.verify_bundle(out_dir)
        self.assertEqual(len(mismatches), 1)
        self.assertIn("SHA-256 mismatch", mismatches[0])

    def test_deterministic_output(self):
        bundle_a, _ = self.build()
        bundle_b, _ = self.build()
        for key in ("verdict", "reasons", "rules", "inputs", "input_files", "computed"):
            self.assertEqual(bundle_a[key], bundle_b[key], key)


if __name__ == "__main__":
    unittest.main()
