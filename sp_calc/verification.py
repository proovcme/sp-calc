"""Проверка закреплённых ссылок. Сетевые зависимости нужны только для norm-check."""
import argparse
import asyncio
import hashlib
import json
import os
import sys
from importlib.resources import files
from importlib.util import find_spec
from urllib.parse import urldefrag


async def _pdf_link(document, client):
    url = document["pdf_url"]
    try:
        digest = hashlib.sha256()
        size = 0
        async with client.stream("GET", urldefrag(url).url) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > 32 * 1024 * 1024:
                    raise ValueError("Размер файла превышает 32 МиБ")
                digest.update(chunk)
        actual = digest.hexdigest()
        return dict(url=url, sha256=actual, matches=actual == document["pdf_sha256"])
    except Exception as exc:
        return dict(url=url, matches=False, error=str(exc))


async def verify_references(source, call, check_pdf):
    """Проверить живой снимок, вхождения пунктов, официальные карточки и байты PDF."""
    tool_errors = []

    async def query(tool, args):
        try:
            result = await call(tool, args)
            if result.get("status") == "error":
                raise RuntimeError(result.get("message") or result.get("error_code") or "Ошибка МСР")
            return result
        except Exception as exc:
            tool_errors.append({"tool": tool,
                                "reference": args.get("number") or args.get("code") or args.get("url") or args.get("query"),
                                "error": str(exc)})
            return {}

    html = await query("sp_open_document", dict(url=source["source_url"], refresh=True))
    snapshot = html.get("snapshot_id")
    digest = html.get("provenance", {}).get("sha256")
    clauses = dict.fromkeys(source["clauses"], "not_checked")
    clause_text_searches = source.get("clause_text_searches", {})
    clauses.update(dict.fromkeys(clause_text_searches, "not_checked"))
    if snapshot and digest:
        for number in source["clauses"]:
            result = await query("sp_read_clause", dict(snapshot_id=snapshot, expected_sha256=digest, number=number))
            clauses[number] = result.get("status", "unavailable")
        for number, phrase in clause_text_searches.items():
            result = await query("sp_search_document", dict(snapshot_id=snapshot, query=phrase, limit=2))
            found = len(result.get("items", []))
            clauses[number] = "found" if found == 1 else "ambiguous_or_unavailable"

    reports = []
    climate = source.get("example_climate")
    for doc in (source, climate) if climate else (source,):
        args = dict(code=doc["code"], refresh=True)
        if doc is source and snapshot:
            args["snapshot_id"] = snapshot
        status = await query("sp_check_status", args)
        evidence = [item["provenance"]["source_url"] for item in status.get("evidence", [])]
        reports.append({
            "code": doc["code"],
            **{key: status.get(key) for key in ("as_of", "document_status", "verification",
               "text_revision_status", "required_changes", "missing_changes", "source_errors", "applicability")},
            "catalog_url": doc["catalog_url"], "catalog_in_evidence": doc["catalog_url"] in evidence,
            "evidence_urls": evidence, "pdf": await check_pdf(doc) if "pdf_sha256" in doc else None,
        })
    html_matches = bool(digest and html.get("code") == source["code"] and digest == source.get("html_sha256"))
    links_ok = (html_matches and all(state == "found" for state in clauses.values())
                and all(r["catalog_in_evidence"] and (r["pdf"] is None or r["pdf"]["matches"]) for r in reports))
    status_ok = all(r["document_status"] == "active" and r["verification"] == "confirmed"
                    and not r["source_errors"] for r in reports)
    climate_needs_review = bool(climate and reports[1]["required_changes"])
    # СП 131 provides a pinned numeric example. The SP MCP status check does
    # not attest the revision of an external PDF, even if its hash matches.
    return {
        "source_url": source["source_url"], "snapshot_id": snapshot, "html_sha256": digest,
        "html_matches": html_matches, "clauses": clauses, "documents": reports, "links_ok": links_ok,
        "tool_errors": tool_errors,
        "review_required": not (links_ok and status_ok and not climate_needs_review and
                                reports[0]["text_revision_status"] == "amendments_accounted_for"),
    }


async def _live(source):
    import httpx
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = {k: v for k, v in os.environ.items() if k.startswith("SP_MCP_")}
    server = StdioServerParameters(command=sys.executable, args=["-m", "sp_mcp"], env=env)
    async with stdio_client(server) as (read, write), ClientSession(read, write) as session:
        await session.initialize()

        async def call(name, args):
            reply = await session.call_tool(name, args)
            if reply.is_error:
                raise RuntimeError(f"{name}: {reply.content[0].text}")
            data = reply.structured_content or json.loads(reply.content[0].text)
            if "error" in data:
                raise RuntimeError(f"{name}: {data['error']}")
            return data

        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            return await verify_references(source, call, lambda doc: _pdf_link(doc, client))


def norm_check(argv, source):
    parser = argparse.ArgumentParser(prog="python -m sp_calc norm-check", description="Проверка оснований через SP MCP")
    parser.add_argument("--standard", choices=("sp50", "sp256"), default="sp50")
    args = parser.parse_args(argv)
    if find_spec("sp_mcp") is None:
        parser.exit(2, "Для norm-check установите sp-mcp v0.2.8 в это окружение (см. README).\n")
    if args.standard == "sp256":
        source = json.loads(files("sp_calc").joinpath("sp256-source.json").read_text(encoding="utf-8"))
    try:
        report = asyncio.run(_live(source))
    except Exception as exc:
        print(json.dumps({"review_required": True, "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["tool_errors"]:
        return 2
    return 1 if report["review_required"] else 0
