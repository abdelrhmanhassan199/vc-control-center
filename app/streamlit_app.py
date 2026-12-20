"""Vision Construction — Technical Office Control Center (Streamlit).

E1/E2 come only from the online OneDrive workbooks (links in st.secrets), re-read every few minutes.
"""
from __future__ import annotations

import datetime as dt
import hmac
import json
import pathlib
import re

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import logs

HERE = pathlib.Path(__file__).parent


def sec(k, d=""):
    try:
        return st.secrets.get(k, d)
    except Exception:  # noqa: BLE001  (no secrets file)
        return d


REFRESH_MIN = int(sec("REFRESH_MINUTES", 10))
PRI, GREEN, AMBER, RED, GREY, NS = "#004750", "#2e8b57", "#d89a1c", "#c00000", "#8a979b", "#dce6e8"
DISC = ["Civil", "Architectural", "Mechanical", "Electrical", "ICT"]

st.set_page_config(page_title="VC Technical Office Control Center", page_icon="🏗️", layout="wide")

# ---------------------------------------------------------------- language
if "lang" not in st.session_state:
    st.session_state.lang = "ar"
AR = st.session_state.lang == "ar"
L = lambda en, ar: ar if AR else en  # noqa: E731
DN = {"Civil": L("Structural / Civil", "إنشائي / مدني"), "Architectural": L("Architectural", "معماري"),
      "Mechanical": L("Mechanical", "ميكانيكا"), "Electrical": L("Electrical", "كهرباء"), "ICT": "ICT",
      "Elevators": L("Elevators", "مصاعد"), "Staircase T11": L("Staircase T11", "الدرج T11"),
      "Staircase": L("Staircase T11", "الدرج T11"), "External": L("External works", "أعمال خارجية"),
      "TOTAL": L("Total", "الإجمالي"), "Total": L("Total", "الإجمالي")}
dn = lambda k: DN.get(k, k)  # noqa: E731

st.markdown(f"""<style>
html,body,[class*="css"]{{font-family:"IBM Plex Sans Arabic","Inter",system-ui,sans-serif}}
{'[data-testid="stAppViewContainer"] .main, .block-container{direction:rtl;text-align:right}' if AR else ''}
.block-container{{padding-top:1.2rem;max-width:1400px}}
.hd{{background:{PRI};color:#fff;border-radius:14px;padding:14px 18px;margin-bottom:14px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}}
.hd b{{font-size:18px}} .hd span{{color:#b9d6d8;font-size:13px}}
div[data-testid="stMetric"]{{background:var(--background-color,#fff);border:1px solid #dce6e8;border-radius:12px;padding:10px 14px}}
.note{{background:#e2f0f0;color:#1f2a30;border-radius:10px;padding:8px 12px;font-size:13.5px;margin:4px 0 12px}}
</style>""", unsafe_allow_html=True)


# ---------------------------------------------------------------- password
def gate() -> bool:
    pw = sec("APP_PASSWORD")
    if not pw or st.session_state.get("ok"):
        return True
    st.markdown(f"<div class='hd'><b>VC · {L('Technical Office Control Center', 'مركز التحكم — المكتب الفني')}</b></div>", unsafe_allow_html=True)
    with st.form("login"):
        p = st.text_input(L("Password", "كلمة المرور"), type="password")
        if st.form_submit_button(L("Enter", "دخول"), type="primary"):
            if hmac.compare_digest(p, pw):
                st.session_state.ok = True
                st.rerun()
            st.error(L("Wrong password", "كلمة المرور غلط"))
    return False


if not gate():
    st.stop()


# ---------------------------------------------------------------- data
@st.cache_data(ttl=REFRESH_MIN * 60, show_spinner=False)
def load_online(url1: str, url2: str):
    out, errs = {}, []
    for key, url, fn in (("e1", url1, logs.parse_e1), ("e2", url2, logs.parse_e2)):
        if not url:
            errs.append(f"{key.upper()}: " + L("no link set", "مفيش لينك متحط"))
            continue
        try:
            out[key] = fn(logs.download(url))
        except Exception as e:  # noqa: BLE001
            errs.append(f"{key.upper()}: {e}")
    out["read_at"] = dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).strftime("%Y-%m-%d %H:%M")
    return out, errs


@st.cache_data(show_spinner=False)
def _bundle(key: str):
    """BIM and Aconex snapshots, encrypted in the repo (data.enc) with the DATA_KEY secret."""
    p = HERE / "data.enc"
    if not key or not p.exists():
        return {}
    from cryptography.fernet import Fernet, InvalidToken
    try:
        return json.loads(Fernet(key.encode()).decrypt(p.read_bytes()))
    except (InvalidToken, ValueError):
        return {}


def static(name):
    return _bundle(sec("DATA_KEY")).get(name)


with st.sidebar:
    st.button("English" if AR else "عربي", on_click=lambda: st.session_state.update(lang="en" if AR else "ar"))
    page = st.radio(L("Page", "الصفحة"), ["dash", "e1", "e2", "po", "bim", "acx"],
                    format_func=lambda k: {"dash": L("Dashboard", "الرئيسية"), "e1": L("E1 log", "سجل E1"),
                                           "e2": L("E2 log", "سجل E2"), "po": L("Procurement", "المشتريات"),
                                           "bim": "BIM", "acx": "Aconex"}[k])
    if st.button(L("Refresh now", "حدّث دلوقتي")):
        load_online.clear()
        st.rerun()
    st.caption(L(f"Re-reads the online workbooks every {REFRESH_MIN} min.", f"بيعيد قراية الملفات الأونلاين كل {REFRESH_MIN} دقايق."))

D, ERRS = load_online(sec("E1_URL"), sec("E2_URL"))

if ERRS:
    with st.sidebar.expander(L("Upload the workbook instead", "ارفع الملف بدل اللينك"), expanded=True):
        st.caption(L("Use only when the online link cannot be read. Use the file downloaded from the same OneDrive workbook.",
                     "استخدمها بس لو اللينك ماتقريش. ارفع نسخة من نفس ملف OneDrive."))
        for key, fn in (("e1", logs.parse_e1), ("e2", logs.parse_e2)):
            f = st.file_uploader(key.upper(), type=["xlsx"], key="up_" + key)
            if f is not None:
                try:
                    D[key] = fn(f.getvalue())
                except Exception as e:  # noqa: BLE001
                    st.error(str(e))

E1 = D.get("e1") or {"rows": [], "summary": {}}
E2 = D.get("e2") or {"rows": [], "summary": {}}
S1, S2 = E1["summary"], E2["summary"]
fd = lambda s: f"{s[8:10]}-{s[5:7]}-{s[:4]}" if s else "—"  # noqa: E731
pct = lambda a, b: f"{a / b * 100:.1f}%" if b else "0.0%"  # noqa: E731

st.markdown(f"<div class='hd'><div><b>VC · {L('Technical Office Control Center', 'مركز التحكم — المكتب الفني')}</b><br>"
            f"<span>{L('Civil Defense Building', 'مبنى الدفاع المدني')} · E1 {fd(S1.get('as_of'))} · E2 {fd(S2.get('as_of'))}</span></div>"
            f"<span>{L('Read from OneDrive', 'اتقرا من OneDrive')} {D.get('read_at', '')}</span></div>", unsafe_allow_html=True)
for e in ERRS:
    st.warning(e)
for e in logs.check_e1(S1) + (logs.check_e2(S2) if S2 else []):
    st.error(L("Summary check failed: ", "الملخص مش متطابق: ") + e)


def donut(parts, center):
    parts = [p for p in parts if p[1] > 0]
    fig = go.Figure(go.Pie(labels=[p[0] for p in parts], values=[p[1] for p in parts], hole=.62, sort=False,
                           marker=dict(colors=[p[2] for p in parts]), textinfo="none"))
    fig.update_layout(height=230, margin=dict(l=0, r=0, t=0, b=0), showlegend=True,
                      annotations=[dict(text=center, showarrow=False, font=dict(size=20))],
                      legend=dict(orientation="v", x=1, y=.5))
    return fig


def stacked(rows, labels, colors):
    fig = go.Figure()
    names = [dn(r[0]) for r in rows]
    for i, (lab, col) in enumerate(zip(labels, colors)):
        fig.add_bar(y=names, x=[r[1][i] for r in rows], name=lab, orientation="h", marker_color=col)
    fig.update_layout(barmode="stack", height=40 * len(rows) + 90, margin=dict(l=0, r=0, t=10, b=0),
                      legend=dict(orientation="h", y=-.15), yaxis=dict(autorange="reversed"))
    return fig


# ---------------------------------------------------------------- pages
def dashboard():
    b = S1.get("building") or {}
    if b.get("Total"):
        t = b["Total"]
        st.subheader(L("Shop drawings — E1", "المخططات التنفيذية — E1"))
        c = st.columns(6)
        c[0].metric(L("Total required", "المطلوب"), t[0])
        c[1].metric(L("Submitted", "مقدّم"), t[2], pct(t[2], t[0]))
        c[2].metric("A / B", t[3] + t[4], pct(t[3] + t[4], t[2]), delta_color="off")
        c[3].metric(L("Under review", "تحت المراجعة"), t[6], pct(t[6], t[2]), delta_color="off")
        c[4].metric("C", t[5], pct(t[5], t[2]), delta_color="off")
        c[5].metric(L("Remaining", "المتبقي"), t[0] - t[2], pct(t[0] - t[2], t[0]), delta_color="off")
        l, r = st.columns([1, 2])
        l.plotly_chart(donut([("A/B", t[3] + t[4], GREEN), ("UR", t[6], AMBER), ("C", t[5], RED),
                              (L("Remaining", "متبقي"), t[0] - t[2], NS)], pct(t[2], t[0])), use_container_width=True)
        rows = [(k, [v[3] + v[4], v[6], v[5], v[0] - v[2]]) for k, v in b.items() if k != "Total"]
        r.plotly_chart(stacked(rows, ["A/B", "UR", "C", L("Remaining", "متبقي")], [GREEN, AMBER, RED, NS]), use_container_width=True)
        st.markdown(f"**E1 — Shop Drawings Status · {fd(S1.get('as_of'))}**")
        cols = [L("Discipline", "التخصص"), "Overall", "Planned", "Actual", "A", "B", "C", "UR", "%"]
        for title, blk in ((L("Civil Defense Building", "مبنى الدفاع المدني"), b), (dn("Staircase"), S1.get("staircase")),
                           (dn("External"), S1.get("external"))):
            if blk:
                st.caption(title)
                st.dataframe(pd.DataFrame([[dn(k)] + v + [pct(v[2], v[0])] for k, v in blk.items()], columns=cols),
                             hide_index=True, use_container_width=True)
    R = (S2.get("rows") or {})
    if R.get("TOTAL"):
        t = R["TOTAL"]
        st.subheader(L("Material submittals — E2", "اعتماد المواد — E2"))
        c = st.columns(6)
        c[0].metric(L("Items", "البنود"), t[0], L(f"long {t[1]} · short {t[2]}", f"طويل {t[1]} · قصير {t[2]}"), delta_color="off")
        c[1].metric(L("Submitted", "مقدّم"), t[4], pct(t[4], t[0]))
        c[2].metric("A / B", t[6], pct(t[6], t[4]), delta_color="off")
        c[3].metric(L("Under review", "تحت المراجعة"), t[5], pct(t[5], t[4]), delta_color="off")
        c[4].metric("C / D", t[7], pct(t[7], t[4]), delta_color="off")
        c[5].metric(L("Not submitted", "لم يُقدَّم"), t[8], pct(t[8], t[0]), delta_color="off")
        l, r = st.columns([1, 2])
        l.plotly_chart(donut([("A/B", t[6], GREEN), ("UR", t[5], AMBER), ("C/D", t[7], RED),
                              (L("Not submitted", "لم يُقدَّم"), t[8], NS)], pct(t[4], t[0])), use_container_width=True)
        keys = [k for k in ["Civil", "Architectural", "Mechanical", "Electrical", "ICT", "Elevators", "Staircase T11"] if k in R]
        r.plotly_chart(stacked([(k, [R[k][6], R[k][5], R[k][7], R[k][8]]) for k in keys],
                               ["A/B", "UR", "C/D", L("Not submitted", "لم يُقدَّم")], [GREEN, AMBER, RED, NS]), use_container_width=True)
        st.markdown(f"**E2 SUMMARY · {fd(S2.get('as_of'))}**")
        cols = [L("Discipline", "التخصص"), "Total", "Long", "Short", "Planned", "Submitted", "UR", "A/B", "C/D", "Not sub.", "%"]
        st.dataframe(pd.DataFrame([[dn(k)] + v + [pct(v[4], v[0])] for k, v in R.items() if not k.startswith("Staircase ")],
                                  columns=cols), hide_index=True, use_container_width=True)
        c = st.columns(3)
        if S2.get("long"):
            c[0].metric(L("Long lead submitted", "توريد طويل مقدّم"), f"{S2['long'][2]} / {S2['long'][0]}")
        if S2.get("short"):
            c[1].metric(L("Short lead submitted", "توريد قصير مقدّم"), f"{S2['short'][2]} / {S2['short'][0]}")
        if (S2.get("po") or {}).get("TOTAL"):
            p = S2["po"]["TOTAL"]
            c[2].metric(L("PO issued", "أوامر شراء صادرة"), f"{p[1]} / {p[0]}", L(f"{p[2]} not issued", f"{p[2]} لم يصدر"), delta_color="off")


def log_page(kind):
    rows = (E1 if kind == "e1" else E2)["rows"]
    if not rows:
        st.info(L("No rows read yet.", "لسه مفيش سطور اتقرت."))
        return
    df = pd.DataFrame(rows)
    if kind == "e1":
        df["last_sub"] = df["revs"].map(lambda v: v[-1]["sub"] if v else "")
        df["last_reply"] = df["revs"].map(lambda v: v[-1]["reply"] if v else "")
        df["revs_n"] = df["revs"].map(len)
        show = ["status", "no", "title", "disc", "revs_n", "last_sub", "last_reply", "planned_sub", "planned_app", "package"]
    else:
        show = ["status", "item_status", "sr", "title", "subsystem", "disc", "no", "vendor", "lead", "actual_sub",
                "planned_app", "actual_app", "po_planned", "po", "unique"]
    c1, c2, c3 = st.columns([2, 1, 1])
    q = c1.text_input(L("Search number, title or vendor", "بحث برقم المستند أو العنوان أو المورد"))
    ds = c2.multiselect(L("Discipline", "التخصص"), sorted(df["disc"].unique()), format_func=dn)
    ss = c3.multiselect(L("Status", "الحالة"), sorted(df["status"].unique()))
    f = df
    if q:
        f = f[f.apply(lambda r: q.lower() in " ".join(str(r.get(k, "")) for k in ("no", "title", "vendor")).lower(), axis=1)]
    if ds:
        f = f[f["disc"].isin(ds)]
    if ss:
        f = f[f["status"].isin(ss)]
    st.caption(L(f"Showing {len(f)} of {len(df)}", f"يظهر {len(f)} من {len(df)}"))
    st.dataframe(f[[c for c in show if c in f]], hide_index=True, use_container_width=True, height=560)
    if kind == "e1":
        pick = st.selectbox(L("Revision history", "سجل المراجعات"), [""] + f["no"].tolist())
        if pick:
            st.dataframe(pd.DataFrame(df[df["no"] == pick].iloc[0]["revs"]), hide_index=True)


def po_page():
    rows = E2["rows"]
    if (S2.get("po") or {}):
        st.subheader(L("PO summary (workbook)", "ملخص أوامر الشراء (من الشيت)"))
        st.dataframe(pd.DataFrame([[dn(k)] + v + [pct(v[1], v[0])] for k, v in S2["po"].items()],
                                  columns=[L("Discipline", "التخصص"), L("Items", "البنود"), L("PO issued", "صادر"),
                                           L("Not issued", "لم يصدر"), "%"]), hide_index=True, use_container_width=True)
    if not rows:
        return
    df = pd.DataFrame(rows)
    ap = df[df["status"].isin(["A", "B"])].copy()
    today = dt.date.today().isoformat()
    ap["late"] = ap.apply(lambda r: (not r["po"]) and bool(r["po_planned"]) and r["po_planned"] < today, axis=1)
    c = st.columns(3)
    c[0].metric(L("Approved rows without PO", "سطور معتمدة بدون PO"), int((ap["po"] == "").sum()))
    c[1].metric(L("Approved rows with PO", "سطور معتمدة عليها PO"), int((ap["po"] != "").sum()))
    c[2].metric(L("Past planned PO date", "تجاوزت تاريخ PO المخطط"), int(ap["late"].sum()))
    st.dataframe(ap[["status", "title", "disc", "vendor", "actual_app", "po_planned", "po", "po_status", "late"]]
                 .sort_values(["late", "po_planned"], ascending=[False, True]), hide_index=True, use_container_width=True)


def bim_page():
    m = static("meeting.json")
    if not m or "bim" not in m:
        st.info(L("No BIM data.", "مفيش بيانات BIM."))
        return
    b, meta = m["bim"], m["bim"].get("meta", {})
    st.subheader(L("BIM progress", "تقدم BIM") + (f" · {fd(meta.get('date'))}" if meta else ""))
    if meta:
        c = st.columns(3)
        c[0].metric(L("Current", "الحالي"), f"{meta['cur']}%", f"{meta['cur'] - meta['prev']:+.1f} pp")
        c[1].metric(L("Previous", "السابق") + f" ({fd(meta['prevDate'])})", f"{meta['prev']}%")
        c[2].metric(L("Floors reporting", "أدوار مُبلَّغة"), meta.get("floors", ""))
        st.dataframe(pd.DataFrame([[d[0], d[1], d[2], round(d[1] - d[2], 1)] for d in meta["disc"]],
                                  columns=[L("Discipline", "التخصص"), "Current %", "Previous %", "Δ pp"]),
                     hide_index=True, use_container_width=True)
    st.dataframe(pd.DataFrame(b["rows"], columns=["Floor"] + b["cols"] + ["Avg"]), hide_index=True, use_container_width=True)
    st.caption(L("Source: BIM progress report (PowerPoint), not the E1/E2 workbooks.", "المصدر: تقرير تقدم BIM (PowerPoint)، مش ملفات E1/E2."))


def nk(no):
    u = re.sub(r"[_-]DWG$", "", str(no or "").upper().strip())
    return re.sub(r"-0*(\d+)$", r"-\1", u)


def acx_page():
    a = static("acx.json")
    if not a:
        st.info(L("No Aconex export.", "مفيش تصدير Aconex."))
        return
    st.markdown(f"<div class='note'>{L('Aconex data as of', 'بيانات Aconex بتاريخ')} <b>{a.get('date', '')}</b> · "
                f"{L('compared against the online E1 log', 'مقارنة بسجل E1 الأونلاين')}</div>", unsafe_allow_html=True)
    A = {nk(r[0]): r for r in a.get("rows", [])}
    out = []
    for r in E1["rows"]:
        x = A.get(nk(r["no"]))
        if x:
            ec = r["status"] if r["status"] != "NS" else "—"
            last = r["revs"][-1]["rev"] if r["revs"] else None
            if ec != x[2] or (last is not None and str(last) != str(int(x[1] or 0))):
                out.append([r["no"], r["title"], dn(r["disc"]), ec, last, x[2], x[1]])
    st.metric(L("Differences", "الفروقات"), len(out))
    if out:
        st.dataframe(pd.DataFrame(out, columns=["No", "Title", "Disc", "Log code", "Log rev", "Aconex code", "Aconex rev"]),
                     hide_index=True, use_container_width=True)


{"dash": dashboard, "e1": lambda: log_page("e1"), "e2": lambda: log_page("e2"),
 "po": po_page, "bim": bim_page, "acx": acx_page}[page]()
