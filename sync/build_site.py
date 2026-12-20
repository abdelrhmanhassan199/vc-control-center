"""Rebuild the password-protected GitHub Pages site from the online E1/E2 workbooks.

Env: E1_URL, E2_URL (OneDrive share links), SITE_PW (page password), DATA_KEY (unlocks template + BIM/Aconex).
Writes index.html only when the data changed. Exit code 1 if a workbook could not be read or its summary fails the checks.
"""
import base64, hashlib, json, os, pathlib, secrets, sys, datetime as dt
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
import logs  # noqa: E402

F = Fernet(os.environ["DATA_KEY"].encode())
template = F.decrypt((ROOT / "sync/template.enc").read_bytes()).decode("utf-8")
bundle = json.loads(F.decrypt((ROOT / "app/data.enc").read_bytes()))

e1 = logs.parse_e1(logs.download(os.environ["E1_URL"]))
e2 = logs.parse_e2(logs.download(os.environ["E2_URL"]), as_of=dt.datetime.now(dt.timezone(dt.timedelta(hours=3))).date().isoformat())
problems = logs.check_e1(e1["summary"]) + logs.check_e2(e2["summary"])
if problems:
    print("Summary checks failed:", *problems, sep="\n  ")
    sys.exit(1)

# ---- convert to the site's formats
def e1row(r):
    return {"no": r["no"], "t": r["title"], "g": r["disc"], "dc": r["dc"], "ps": r["planned_sub"], "pa": r["planned_app"],
            "rv": [[v["rev"], v["sub"], v["reply"], v["code"]] for v in r["revs"]], "pk": r["package"],
            "cs": "" if r["status"] == "NS" else r["status"]}

def e2row(r):
    o = {"g": "Utilities" if r["disc"] == "Staircase T11" else r["disc"], "sr": r["sr"], "boq": r["boq"], "ss": r["subsystem"],
         "t": r["title"], "lt": r["lead"], "no": r["no"], "v": r["vendor"], "br": r["brand"], "sup": r["supplier"],
         "msp": r["planned_sub"], "msa": r["actual_sub"], "map": r["planned_app"], "maa": r["actual_app"], "rev": r["rev"],
         "st": r["status"], "pop": r["po_planned"], "poa": r["po"], "pos": r["po_status"], "dls": r["delivery"],
         "rm": r["remarks"], "bl": r["package"], "u": r["unique"], "is": r["item_status"], "il": r["item_lead"]}
    return {k: v for k, v in o.items() if v not in (None, "") or k == "u"}

s1, s2 = e1["summary"], e2["summary"]
ren = lambda d: {("Staircase" if k == "Staircase T11" else k): v for k, v in (d or {}).items()}  # noqa: E731
static = {
    "e1sum": {"asOf": s1["as_of"], "b": s1["building"], "st": s1["staircase"], "ex": s1["external"]},
    "e2sum": {"asOf": s2["as_of"], "rows": ren(s2["rows"]), "ll": s2["long"], "sl": s2["short"], "po": ren(s2["po"])},
    "e1": {"asOf": s1["as_of"], "rows": [e1row(r) for r in e1["rows"]]},
    "e2": {"asOf": s2["as_of"], "rows": [e2row(r) for r in e2["rows"]]},
}
files = {"meeting.json": json.dumps(bundle["meeting.json"], ensure_ascii=False),
         "acx.json": json.dumps(bundle["acx.json"], ensure_ascii=False),
         "data/static.json": json.dumps(static, ensure_ascii=False, separators=(",", ":"))}

# ---- change detection (hash of the data only; the summary date for E2 is today's, so leave it out)
probe = json.loads(json.dumps(static)); probe["e2sum"]["asOf"] = probe["e2"]["asOf"] = ""
digest = hashlib.sha256((json.dumps(probe, sort_keys=True) + files["meeting.json"] + files["acx.json"] + template).encode()).hexdigest()
hfile = ROOT / "sync/last.sha256"
if hfile.exists() and hfile.read_text().strip() == digest and os.environ.get("FORCE") != "1":
    print("No change in the workbooks."); sys.exit(0)

# ---- build + encrypt the page
shim = ("<script>(()=>{const F=" + json.dumps(files).replace("<", "\\u003c") +
        ';const of=window.fetch.bind(window);window.fetch=(u,o)=>{const k=String(u).replace(/^\\.?\\//,"").split("?")[0];'
        'if(k in F)return Promise.resolve(new Response(F[k],{headers:{"content-type":"application/json"}}));return of(u,o)}})()</script>')
html = template.replace("<head>", "<head>" + shim, 1)
pw = os.environ["SITE_PW"]
salt, iv, it = secrets.token_bytes(16), secrets.token_bytes(12), 600000
ct = AESGCM(hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, it, 32)).encrypt(iv, html.encode("utf-8"), None)
b = lambda x: base64.b64encode(x).decode()  # noqa: E731
page = (ROOT / "sync/login.html").read_text(encoding="utf-8")
page = page.replace("@S@", b(salt)).replace("@I@", b(iv)).replace("@C@", b(ct)).replace("@N@", str(it))
(ROOT / "index.html").write_text(page, encoding="utf-8")
hfile.write_text(digest)
t = s1["building"].get("Total", []); t2 = s2["rows"].get("TOTAL", [])
print(f"Updated: E1 {s1['as_of']} total {t[:1]} submitted {t[2:3]} · E2 items {t2[:1]} submitted {t2[4:5]} · rows E1 {len(e1['rows'])} E2 {len(e2['rows'])}")
