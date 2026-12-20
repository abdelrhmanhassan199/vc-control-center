"""Read the E1 (shop drawings) and E2 (material submittals) workbooks.

The parsing rules match the summary sheets inside the workbooks:
- E1 status of each drawing = column AP (index 41) of its discipline sheet.
- E2 unique item = helper column (index 39, +1 on a shifted sheet such as ICT) equals 1 AND "Sr." is filled.
"""
from __future__ import annotations

import base64
import datetime as dt
import io
import re

import openpyxl
import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; VC-Control-Center/1.0)"}


# ---------------------------------------------------------------- download
def _candidates(url: str):
    base = url.split("?")[0]
    yield base + "?download=1"
    enc = base64.urlsafe_b64encode(url.encode()).decode().rstrip("=")
    yield f"https://api.onedrive.com/v1.0/shares/u!{enc}/root/content"
    enc2 = base64.urlsafe_b64encode(base.encode()).decode().rstrip("=")
    yield f"https://api.onedrive.com/v1.0/shares/u!{enc2}/root/content"


def download(url: str, timeout: int = 60) -> bytes:
    """Download a OneDrive share link ("Anyone with the link") as .xlsx bytes."""
    errors = []
    for u in _candidates(url):
        try:
            r = requests.get(u, headers=UA, timeout=timeout, allow_redirects=True)
            if r.ok and r.content[:2] == b"PK":
                return r.content
            errors.append(f"{r.status_code} {r.headers.get('content-type', '')[:40]}")
        except requests.RequestException as e:  # noqa: PERF203
            errors.append(type(e).__name__)
    raise RuntimeError("Could not download the workbook: " + "; ".join(errors))


# ---------------------------------------------------------------- helpers
def _rows(wb, name):
    return [list(r) for r in wb[name].iter_rows(values_only=True)]


def _g(r, i):
    return r[i] if r is not None and i < len(r) else None


def _d(v):
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    return None


def _s(v):
    return "" if v is None else str(v).strip()


def _n(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return 0
    return int(x) if x == int(x) else round(x, 3)


# ---------------------------------------------------------------- E1
E1_SHEETS = {"ST": "Civil", "AR": "Architectural", "MECH": "Mechanical", "ELEC": "Electrical",
             "ICT": "ICT", "STAIR CASE": "Staircase", "External Work ": "External"}


def parse_e1(data: bytes) -> dict:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    if "Shop Drawings Status" not in wb.sheetnames:
        raise ValueError("This is not the E1 workbook (no 'Shop Drawings Status' sheet).")
    rows = []
    for sh, g in E1_SHEETS.items():
        if sh not in wb.sheetnames:
            continue
        for i, r in enumerate(_rows(wb, sh)):
            if i < 6 or not _g(r, 0) or not _g(r, 12):
                continue
            rv = []
            for k in range(6):
                a, b, c = _g(r, 17 + 3 * k), _g(r, 18 + 3 * k), _g(r, 19 + 3 * k)
                if a or b or c:
                    rv.append({"rev": k, "sub": _d(a) or _s(a), "reply": _d(b) or _s(b), "code": _s(c).upper()})
            rows.append({"no": _s(_g(r, 0)), "title": _s(_g(r, 1)), "disc": g, "dc": _s(_g(r, 12)),
                         "planned_sub": _d(_g(r, 15)), "planned_app": _d(_g(r, 16)),
                         "package": _s(_g(r, 36)) or _s(_g(r, 35)),
                         "status": _s(_g(r, 41)).upper() or "NS", "revs": rv})
    R = _rows(wb, "Shop Drawings Status")
    as_of = None
    for r in R[:4]:
        for c in r or []:
            if isinstance(c, (dt.datetime, dt.date)):
                as_of = _d(c)

    def block(pattern):
        idx = next((i for i, r in enumerate(R) if r and re.search(pattern, _s(_g(r, 0)), re.I)), None)
        if idx is None:
            return {}
        out = {}
        for r in R[idx + 1: idx + 16]:
            a = _s(_g(r, 0))
            if not a or re.fullmatch(r"Shop Drawings", a, re.I):
                continue
            if re.match(r"Overall", a, re.I):
                break
            out[a] = [_n(_g(r, j)) for j in range(1, 8)]  # Overall, Planned, Actual, A, B, C, UR
            if a == "Total":
                break
        return out

    summary = {"as_of": as_of, "building": block(r"^CIVIL DEFEN"), "staircase": block(r"^STAIRCASE"),
               "external": block(r"^External")}
    return {"rows": rows, "summary": summary}


# ---------------------------------------------------------------- E2
E2_SHEETS = ["Civil", "Electrical", "Architectural", "Mechanical", "ICT", "Utilities"]


def parse_e2(data: bytes, as_of: str | None = None) -> dict:
    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    sname = "E2 SUMMARY" if "E2 SUMMARY" in wb.sheetnames else ("Summary" if "Summary" in wb.sheetnames else None)
    if not sname:
        raise ValueError("This is not the E2 workbook (no 'E2 SUMMARY' sheet).")
    rows = []
    for sh in E2_SHEETS:
        if sh not in wb.sheetnames:
            continue
        R = _rows(wb, sh)
        shift = 1 if any(r and _g(r, 4) and isinstance(_g(r, 39), str) and _g(r, 39).strip()
                         and not _g(r, 39).strip().replace(".", "").isdigit() for r in R[7:]) else 0
        for i, r in enumerate(R):
            if i < 6 or not _g(r, 4) or _s(_g(r, 16)) == "Status":
                continue
            rows.append({
                "disc": "Staircase T11" if sh == "Utilities" else sh, "sr": _s(_g(r, 0)), "boq": _s(_g(r, 1)),
                "subsystem": _s(_g(r, 3)), "title": _s(_g(r, 4)), "lead": _s(_g(r, 5)).lower(),
                "no": _s(_g(r, 6)), "vendor": _s(_g(r, 7)), "brand": _s(_g(r, 8)), "supplier": _s(_g(r, 9)),
                "planned_sub": _d(_g(r, 11)), "actual_sub": _d(_g(r, 12)),
                "planned_app": _d(_g(r, 13)), "actual_app": _d(_g(r, 14)), "rev": _s(_g(r, 15)),
                "status": _s(_g(r, 16)).upper() or "NS", "po_planned": _d(_g(r, 17)),
                "po": _d(_g(r, 18)) or _s(_g(r, 18)), "po_status": _s(_g(r, 19)),
                "delivery": _s(_g(r, 26)), "remarks": _s(_g(r, 29)), "package": _s(_g(r, 30)),
                "unique": 1 if (_n(_g(r, 39 + shift)) == 1 and _s(_g(r, 0)) != "") else 0,
                "item_status": _s(_g(r, 41 + shift)) or "NS", "item_lead": _s(_g(r, 42 + shift)).lower(),
            })
    R = _rows(wb, sname)
    top, po, ll, sl, sec = {}, {}, None, None, ""
    c9 = range(2, 11)  # Total, Long, Short, Planned, Submitted, UR, A/B, C/D, Not submitted
    for r in R:
        if not r:
            continue
        a, b = _s(_g(r, 0)), _s(_g(r, 1))
        up = a.upper()
        if up.startswith("LONG LEAD"):
            sec = "LL"; continue
        if up.startswith("SHORT LEAD"):
            sec = "SL"; continue
        if up.startswith("PO SUMMARY"):
            sec = "PO"; continue
        v = lambda js: [_n(_g(r, j)) for j in js]  # noqa: E731
        if sec == "":
            if a == "Building" and b:
                top[b] = v(c9)
            elif a.lower().startswith("staircase") and b:
                top["Staircase " + b] = v(c9)
            elif a.lower().startswith("subtotal") and "stair" in a.lower():
                top["Staircase T11"] = v(c9)
            elif a == "TOTAL":
                top["TOTAL"] = v(c9)
        elif sec == "PO":
            x = v([2, 6, 7])  # Total, PO issued, Not issued
            if a == "Building" and b:
                po[b] = x
            elif a.lower().startswith("subtotal") and "stair" in a.lower():
                po["Staircase T11"] = x
            elif a == "TOTAL":
                po["TOTAL"] = x
        elif a == "TOTAL":
            x = v(range(1, 8))  # Items, Planned, Submitted, UR, A/B, C/D, Not submitted
            if sec == "LL":
                ll = x
            else:
                sl = x
    summary = {"as_of": as_of or dt.date.today().isoformat(), "rows": top, "long": ll, "short": sl, "po": po}
    return {"rows": rows, "summary": summary}


# ---------------------------------------------------------------- checks
def check_e1(s: dict) -> list[str]:
    out = []
    for k, r in (s.get("building") or {}).items():
        if len(r) == 7 and r[2] != r[3] + r[4] + r[5] + r[6]:
            out.append(f"E1 {k}: Actual {r[2]} ≠ A+B+C+UR {r[3] + r[4] + r[5] + r[6]}")
    return out


def check_e2(s: dict) -> list[str]:
    t = (s.get("rows") or {}).get("TOTAL")
    if not t:
        return ["E2 TOTAL row not found"]
    out = []
    if t[4] != t[5] + t[6] + t[7]:
        out.append(f"E2 submitted {t[4]} ≠ UR+A/B+C/D {t[5] + t[6] + t[7]}")
    if t[0] != t[4] + t[8]:
        out.append(f"E2 total {t[0]} ≠ submitted+not submitted {t[4] + t[8]}")
    return out
