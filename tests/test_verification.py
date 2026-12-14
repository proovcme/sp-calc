import json
import unittest
from importlib.resources import files

from sp_calc.verification import verify_references


class ReferenceTests(unittest.IsolatedAsyncioTestCase):
    async def verify(self, *, changed=False, clause="found", revision="amendments_accounted_for",
                     evidence=True, pdf_matches=True, status="active"):
        source = json.loads(files("sp_calc").joinpath("source.json").read_text(encoding="utf-8"))

        async def call(tool, args):
            if tool == "sp_open_document":
                self.assertTrue(args["refresh"])
                return dict(code=source["code"], snapshot_id="live", provenance={
                    "sha256": "new" if changed else source["html_sha256"]})
            if tool == "sp_read_clause":
                self.assertEqual(args["snapshot_id"], "live")
                self.assertEqual(args["expected_sha256"], "new" if changed else source["html_sha256"])
                return dict(status=clause)
            self.assertEqual(tool, "sp_check_status")
            self.assertTrue(args["refresh"])
            doc = source if args["code"] == source["code"] else source["example_climate"]
            return dict(code=args["code"], verification="confirmed", document_status=status,
                        text_revision_status=revision if doc is source else "not_loaded",
                        evidence=[{"provenance": {"source_url": doc["catalog_url"]}}] if evidence else [])

        async def pdf(doc):
            return dict(url=doc["pdf_url"], matches=pdf_matches)

        return await verify_references(source, call, pdf)

    async def test_resolved_references(self):
        report = await self.verify()
        self.assertTrue(report["links_ok"])
        self.assertFalse(report["review_required"])
        self.assertEqual(len(report["documents"]), 2)

    async def test_changed_snapshot_unresolved_clause_catalog_and_pdf(self):
        for kwargs in [dict(changed=True), dict(clause="ambiguous"), dict(evidence=False), dict(pdf_matches=False)]:
            with self.subTest(kwargs=kwargs):
                report = await self.verify(**kwargs)
                self.assertFalse(report["links_ok"])
                self.assertTrue(report["review_required"])

    async def test_document_status_and_revision_are_independent(self):
        for kwargs in [dict(revision="unconfirmed"), dict(revision="outdated"), dict(status="replaced")]:
            with self.subTest(kwargs=kwargs):
                report = await self.verify(**kwargs)
                self.assertTrue(report["links_ok"])
                self.assertTrue(report["review_required"])

    async def test_unavailable_html_does_not_skip_other_checks(self):
        source = json.loads(files("sp_calc").joinpath("source.json").read_text(encoding="utf-8"))
        checked = []

        async def call(tool, args):
            if tool == "sp_open_document":
                raise RuntimeError("HTTP 404")
            self.assertEqual(tool, "sp_check_status")
            checked.append(args["code"])
            return {}

        async def pdf(doc):
            return dict(matches=True)

        report = await verify_references(source, call, pdf)
        self.assertEqual(checked, [source["code"], source["example_climate"]["code"]])
        self.assertFalse(report["links_ok"])
        self.assertTrue(report["review_required"])
        self.assertEqual(report["clauses"]["Г.1"], "not_checked")
        self.assertEqual(report["tool_errors"][0]["error"], "HTTP 404")

    async def test_sp256_single_document_with_lettered_clause(self):
        source = json.loads(files("sp_calc").joinpath("sp256-source.json").read_text(encoding="utf-8"))

        async def call(tool, args):
            if tool == "sp_open_document":
                return dict(code=source["code"], snapshot_id="live", provenance={"sha256": source["html_sha256"]})
            if tool == "sp_read_clause":
                return {"status": "found"}
            if tool == "sp_search_document":
                self.assertEqual(args["snapshot_id"], "live")
                self.assertEqual(args["query"], source["clause_text_searches"]["7.1.2а"])
                return {"items": [{"start": 10}]}
            self.assertEqual(tool, "sp_check_status")
            self.assertEqual(args["code"], source["code"])
            return dict(verification="confirmed", document_status="active", text_revision_status="unconfirmed",
                        evidence=[{"provenance": {"source_url": source["catalog_url"]}}])

        async def pdf(doc):
            self.fail("СП 256 проверяется по закреплённому HTML")

        report = await verify_references(source, call, pdf)
        self.assertEqual(len(report["documents"]), 1)
        self.assertEqual(report["clauses"]["7.1.2а"], "found")
        self.assertTrue(report["links_ok"])
        self.assertTrue(report["review_required"])
