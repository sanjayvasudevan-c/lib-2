"""Shelf geometry + department table: load, validate and turn into store documents (design-v2 6.1/6.2)."""
from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass, field


@dataclass(frozen=True)
class ShelfCfg:
    shelf_id: str
    label: str
    order: int
    map_item_id: str
    zone_depts: list
    bays: int
    rows: int
    slot_capacity: int

    @property
    def capacity(self) -> int:
        return self.bays * self.rows * self.slot_capacity


@dataclass
class ShelfConfig:
    shelves: list
    dept_default: dict
    reference_policy: str
    reference_shelf: str
    reference_row: int
    fill_target: float
    near_full: float
    bulk_copy_threshold: int
    textbook_bank: dict = field(default_factory=lambda: {"enabled": False, "shelfId": None})

    def shelf(self, shelf_id: str) -> ShelfCfg:
        return next(s for s in self.shelves if s.shelf_id == shelf_id)

    def slot_target(self, shelf_id: str) -> int:
        return int(self.shelf(shelf_id).slot_capacity * self.fill_target)


def _pos_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def validate_config(raw: dict) -> list[str]:
    errs: list[str] = []
    geo = raw.get("geometry") or {}
    defaults = geo.get("defaults") or {}
    shelves = geo.get("shelves") or []
    rules = raw.get("rules") or {}
    ids, orders = set(), set()
    for i, s in enumerate(shelves):
        sid = s.get("shelfId")
        if not sid:
            errs.append(f"shelf[{i}] has no shelfId")
            continue
        if sid in ids:
            errs.append(f"duplicate shelfId {sid}")
        ids.add(sid)
        if s.get("order") in orders:
            errs.append(f"order {s.get('order')} is not unique ({sid})")
        orders.add(s.get("order"))
        for key in ("bays", "rows", "slotCapacity"):
            if not _pos_int(s.get(key, defaults.get(key))):
                errs.append(f"{sid}: {key} must be a positive integer")
    if not shelves:
        errs.append("no shelves configured")
    for dept, targets in (rules.get("deptDefault") or {}).items():
        for t in targets:
            if t not in ids:
                errs.append(f"deptDefault {dept}: unknown shelf {t}")
    ft, nf = rules.get("fillTarget"), rules.get("nearFull")
    if not isinstance(ft, (int, float)) or not 0 < ft <= 1:
        errs.append("fillTarget must be in (0, 1]")
    if not isinstance(nf, (int, float)) or (isinstance(ft, (int, float)) and nf < ft) or nf > 1:
        errs.append("nearFull must be between fillTarget and 1")
    if rules.get("referencePolicy") not in ("ref_shelf", "top_row_same_bay"):
        errs.append("referencePolicy must be ref_shelf or top_row_same_bay")
    ref = rules.get("referenceShelf")
    if ref not in ids:
        errs.append(f"referenceShelf {ref} is not a configured shelf")
    else:
        rows = next((s.get("rows", defaults.get("rows")) for s in shelves if s.get("shelfId") == ref), 0) or 0
        if not _pos_int(rules.get("referenceRow")) or rules.get("referenceRow") > rows:
            errs.append("referenceRow must be between 1 and the reference shelf rows")
    if not _pos_int(rules.get("bulkCopyThreshold")):
        errs.append("bulkCopyThreshold must be a positive integer")
    bank = rules.get("textbookBank") or {}
    if bank.get("enabled") and bank.get("shelfId") not in ids:
        errs.append("textbookBank enabled but its shelfId is not a configured shelf")
    return errs


def load_config(path) -> ShelfConfig:
    raw = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    errs = validate_config(raw)
    if errs:
        raise ValueError("invalid shelf config: " + "; ".join(errs))
    d = raw["geometry"]["defaults"]
    shelves = sorted(
        (ShelfCfg(s["shelfId"], s.get("label", s["shelfId"]), int(s["order"]), s.get("mapItemId", s["shelfId"]),
                  list(s.get("zoneDepts", [])), int(s.get("bays", d["bays"])), int(s.get("rows", d["rows"])),
                  int(s.get("slotCapacity", d["slotCapacity"])))
         for s in raw["geometry"]["shelves"]), key=lambda s: s.order)
    r = raw["rules"]
    return ShelfConfig(
        shelves=shelves, dept_default={k.upper(): list(v) for k, v in r["deptDefault"].items()},
        reference_policy=r["referencePolicy"], reference_shelf=r["referenceShelf"], reference_row=int(r["referenceRow"]),
        fill_target=float(r["fillTarget"]), near_full=float(r["nearFull"]), bulk_copy_threshold=int(r["bulkCopyThreshold"]),
        textbook_bank=dict(r.get("textbookBank") or {"enabled": False, "shelfId": None}))


def slot_key(bay: int, row: int) -> str:
    return f"B{bay:02d}R{row}"


def shelf_documents(cfg: ShelfConfig, used: dict | None = None) -> dict:
    """`shelves/{id}` docs; `used` maps shelfId -> {'B03R2': n}."""
    docs = {}
    for s in cfg.shelves:
        u = (used or {}).get(s.shelf_id, {})
        slots = {slot_key(b, r): {"cap": s.slot_capacity, "used": int(u.get(slot_key(b, r), 0))}
                 for b in range(1, s.bays + 1) for r in range(1, s.rows + 1)}
        docs[s.shelf_id] = {"label": s.label, "mapItemId": s.map_item_id, "order": s.order, "bays": s.bays,
                            "rows": s.rows, "slotCapacity": s.slot_capacity, "zoneDepts": list(s.zone_depts), "slots": slots}
    return docs


def rules_document(cfg: ShelfConfig, call_ranges: list, version: int) -> dict:
    return {"v": version, "deptDefault": {k: list(v) for k, v in cfg.dept_default.items()}, "callRanges": call_ranges,
            "referencePolicy": cfg.reference_policy, "referenceShelf": cfg.reference_shelf,
            "referenceRow": cfg.reference_row, "fillTarget": cfg.fill_target, "nearFull": cfg.near_full,
            "bulkCopyThreshold": cfg.bulk_copy_threshold, "textbookBank": dict(cfg.textbook_bank)}
