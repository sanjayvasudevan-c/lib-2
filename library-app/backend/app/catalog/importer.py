"""Pure conversion of the accession register workbook into catalog documents (no IO)."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import openpyxl

from app.catalog.model import copy_id, dept_slug, normalize_call_no
from app.catalog.sections import SECTION_CATEGORY, default_section


@dataclass
class RawCatalog:
    titles: list[dict]
    copies: list[dict]


@dataclass
class CatalogDocs:
    titles: dict[str, dict] = field(default_factory=dict)
    copies: dict[str, dict] = field(default_factory=dict)
    availability: dict[str, dict] = field(default_factory=dict)
    max_acc_no: int = 0

    def summary(self) -> dict:
        ref = sum(1 for c in self.copies.values() if c["resourceType"] == "reference")
        return {
            "titles": len(self.titles), "copies": len(self.copies), "reference": ref,
            "issuable": len(self.copies) - ref, "availabilityDocs": len(self.availability),
            "maxAccNo": self.max_acc_no,
        }


def _sheet_rows(ws) -> list[dict]:
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() if h is not None else "" for h in next(it)]
    out = []
    for r in it:
        if all(v is None for v in r):
            continue
        out.append(dict(zip(header, r)))
    return out


def read_workbook(path) -> RawCatalog:
    wb = openpyxl.load_workbook(Path(path), read_only=True, data_only=True)
    try:
        return RawCatalog(titles=_sheet_rows(wb["Titles"]), copies=_sheet_rows(wb["Copies"]))
    finally:
        wb.close()


def _s(v) -> str | None:
    if v is None:
        return None
    t = str(v).strip()
    return t or None


def _split(v, sep=";") -> list[str]:
    return [p.strip() for p in (_s(v) or "").split(sep) if p.strip()]


def build_documents(raw: RawCatalog, books_summary_ids: set[str]) -> CatalogDocs:
    docs = CatalogDocs()
    title_rows = {str(t["Title_ID"]).strip(): t for t in raw.titles}
    for tid in sorted(title_rows):
        t = title_rows[tid]
        depts = _split(t.get("Department"))
        primary = depts[0] if depts else ""
        clean, valid = normalize_call_no(t.get("Call No"))
        docs.titles[tid] = {
            "id": tid, "title": _s(t.get("Title")) or tid, "authors": _split(t.get("Authors")),
            "publisher": _s(t.get("Publisher")), "year": t.get("Year") if isinstance(t.get("Year"), int) else None,
            "edition": _s(t.get("Edition")), "departments": depts, "primaryDept": primary,
            "callNo": _s(t.get("Call No")), "callNoClean": clean, "callNoValid": valid,
            "isbn13": _s(t.get("ISBN-13")), "copyCount": 0, "issuableCount": 0, "referenceCount": 0,
            "hasContent": tid in books_summary_ids, "dataFlags": [], "availDept": dept_slug(primary),
            "acc0": None, "section": None,
        }
    for c in sorted(raw.copies, key=lambda r: int(r["Acc.No."])):
        acc = int(c["Acc.No."])
        tid = str(c["Title_ID"]).strip()
        title = docs.titles[tid]
        rtype = "reference" if str(c.get("Resource Type") or "").strip().lower() == "reference" else "issuable"
        dept = _s(c.get("Department_Normalized")) or _s(c.get("Department")) or title["primaryDept"]
        clean, _ = normalize_call_no(c.get("Call.No"))
        shelf = default_section(dept, clean, rtype)
        flags = sorted({f.strip() for f in str(c.get("Flags") or "").split(";") if f.strip()})
        cid = copy_id(acc)
        docs.copies[cid] = {
            "id": cid, "accNo": acc, "titleId": tid, "title": title["title"],
            "author": "; ".join(title["authors"]), "category": SECTION_CATEGORY[shelf], "department": dept,
            "shelfId": shelf, "row": 1, "status": "on_shelf", "resourceType": rtype,
            "callNo": clean, "loc": None, "availDept": title["availDept"], "dataFlags": flags, "description": "",
        }
        docs.max_acc_no = max(docs.max_acc_no, acc)
        if title["acc0"] is None:  # copies are visited in accNo order
            title["acc0"], title["section"] = acc, shelf
        title["copyCount"] += 1
        title["referenceCount" if rtype == "reference" else "issuableCount"] += 1
        title["dataFlags"] = sorted(set(title["dataFlags"]) | set(flags))
    docs.availability = compute_availability(docs.titles, docs.copies.values())
    return docs


def compute_availability(titles: dict[str, dict], copies) -> dict[str, dict]:
    """On-shelf issuable counts per title, grouped by the title's primary-department slug."""
    out: dict[str, dict] = {dept_slug(t["primaryDept"]): {"counts": {}, "backOn": {}} for t in titles.values()}
    for c in copies:
        if c["resourceType"] == "issuable" and c["status"] == "on_shelf":
            counts = out[c["availDept"]]["counts"]
            counts[c["titleId"]] = counts.get(c["titleId"], 0) + 1
    return out
