"""Accuracy benchmark for the whole ACORA pipeline (real Claude, real OCR, real database).

    python -m tools.benchmark                       # 36 labelled SYNTHETIC invoices (default)
    python -m tools.benchmark --n 60 --seed 7
    python -m tools.benchmark --folder my_invoices --truth truth.csv     # a firm's own ANONYMISED invoices

truth.csv columns: file,supplier_name,invoice_number,invoice_date(YYYY-MM-DD),ht,vat_amount,ttc  (empty = absent)
Reports field-level accuracy, error-detection recall, false-alarm rate and timing. Results on synthetic
data say the pipeline works on these layouts; only a run on real anonymised data measures real accuracy.
"""
import argparse
import csv
import json
import os
import random
import sys
import tempfile
import time
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

FIELDS = ["supplier_name", "invoice_number", "invoice_date", "ht", "vat_amount", "ttc"]
FR_SUPPLIERS = ["Tunisie Fournitures SA", "Atelier Mécanique Gafsa", "Papeterie Centrale SARL", "Sfax Électro SA",
                "Maison du Bureau SARL", "Carthage Logistique SA", "Olivier & Fils SARL", "Medina Informatique SA"]
EN_SUPPLIERS = ["Northwind Supplies Ltd", "Bluebird Office Ltd", "Harbor Freight Services", "Greenfield Print Co"]
AR_SUPPLIERS = ["شركة النور للتجهيزات", "مؤسسة الأمل للتجارة", "شركة قرطاج للخدمات", "مؤسسة الزيتونة للتوريد"]
ITEMS = ["Papier A4 (carton)", "Toner imprimante", "Câble réseau", "Chaise de bureau", "Révision véhicule", "Licence logiciel"]


@dataclass
class Case:
    name: str
    kind: str                      # fr_text | en_text | ar_text | fr_scan | fr_lowres | wrong_total | fr_blur
    content: bytes
    mime: str
    truth: dict[str, str | None]
    expect: str                    # verified | error | needs_human_review | any
    meta: dict = field(default_factory=dict)


def _amt(x: float, nd: int = 3) -> str:
    return f"{x:.{nd}f}"


def synthetic_cases(n: int, seed: int) -> list[Case]:
    import io

    from PIL import Image, ImageFilter

    from utils.sample_docs import (make_arabic_invoice_custom, make_invoice_pdf, make_invoice_pdf_en, pdf_to_png,
                                   to_scanned_pdf)
    rnd = random.Random(seed)
    plan = (["fr_text"] * 8 + ["en_text"] * 6 + ["ar_text"] * 6 + ["fr_scan"] * 6 + ["fr_lowres"] * 4
            + ["wrong_total"] * 4 + ["fr_blur"] * 2)
    plan = (plan * (n // len(plan) + 1))[:n]
    cases = []
    used = set()
    for i, kind in enumerate(plan):
        while True:
            num = f"{rnd.choice(['F', 'FA', 'INV', 'N'])}-2026-{rnd.randint(100, 9999)}"
            if num not in used:
                used.add(num); break
        y, m, d = 2026, rnd.randint(1, 11), rnd.randint(1, 28)
        iso, dmy = f"{y}-{m:02d}-{d:02d}", f"{d:02d}/{m:02d}/{y}"
        lines = [(rnd.choice(ITEMS), rnd.randint(1, 20), round(rnd.uniform(5, 300), 3)) for _ in range(rnd.randint(1, 4))]
        rate = rnd.choice([0.19, 0.13, 0.07])
        if kind == "en_text":
            sup = rnd.choice(EN_SUPPLIERS)
            lines = [(l, q, round(p, 2)) for l, q, p in lines]
            ht = round(sum(q * p for _, q, p in lines), 2); vr = rnd.choice([0.20, 0.10])
            vat = round(ht * vr, 2)
            content, mime = make_invoice_pdf_en(sup, num, dmy, lines, vr, supplier_id=f"GB {100 + sum(map(ord, sup)) % 899} {1000 + sum(ord(c) * 7 for c in sup) % 8999}"), "application/pdf"
            truth = dict(supplier_name=sup, invoice_number=num, invoice_date=iso, ht=_amt(ht, 2), vat_amount=_amt(vat, 2), ttc=_amt(ht + vat, 2))
            expect = "verified"
        elif kind == "ar_text":
            sup = rnd.choice(AR_SUPPLIERS)
            ht = round(rnd.uniform(50, 2000), 3); vat = round(ht * rate, 3)
            content, mime = make_arabic_invoice_custom(sup, num, dmy, ht, rate), "application/pdf"
            truth = dict(supplier_name=sup, invoice_number=num, invoice_date=iso, ht=_amt(ht), vat_amount=_amt(vat), ttc=_amt(ht + vat))
            expect = "any"   # Arabic invoices of this layout carry no tax id: a missing-ID info is fine, any non-error is OK
        else:
            sup = rnd.choice(FR_SUPPLIERS)
            sid = f"{1000000 + sum(ord(ch) * (k + 3) for k, ch in enumerate(sup)) % 8999999}/A/M/000"   # one tax id per supplier
            ht = round(sum(q * p for _, q, p in lines), 3); vat = round(ht * rate, 3); ttc = round(ht + vat, 3)
            wrong = kind == "wrong_total"
            shown_ttc = round(ttc + rnd.choice([10, 20, 50, -15]), 3) if wrong else None
            pdf = make_invoice_pdf(sup, num, iso, lines, rate, ttc_override=shown_ttc, supplier_id=sid)
            if kind == "fr_scan":
                content, mime = to_scanned_pdf(pdf, 150), "application/pdf"
            elif kind == "fr_lowres":
                content, mime = pdf_to_png(pdf, 100), "image/png"
            elif kind == "fr_blur":
                im = Image.open(io.BytesIO(pdf_to_png(pdf, 150))).convert("L").filter(ImageFilter.GaussianBlur(2.8))
                b = io.BytesIO(); im.save(b, "PNG"); content, mime = b.getvalue(), "image/png"
            else:
                content, mime = pdf, "application/pdf"
            truth = dict(supplier_name=sup, invoice_number=num, invoice_date=iso, ht=_amt(ht), vat_amount=_amt(vat),
                         ttc=_amt(shown_ttc if wrong else ttc))
            expect = {"wrong_total": "error", "fr_blur": "needs_human_review"}.get(kind, "verified")
        ext = ".png" if mime == "image/png" else ".pdf"
        cases.append(Case(f"{i:03d}_{kind}{ext}", kind, content, mime, truth, expect))
    return cases


def load_folder_cases(folder: Path, truth_csv: Path) -> list[Case]:
    cases = []
    with truth_csv.open(encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            p = folder / row["file"]
            mime = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}[p.suffix.lower()]
            cases.append(Case(p.name, "real", p.read_bytes(), mime, {k: (row.get(k) or None) for k in FIELDS}, "any"))
    return cases


def _eq(field_name: str, got: str | None, want: str | None) -> bool:
    from backend.duplicate_detector import norm_number, norm_supplier
    from backend.financial_extractor import parse_amount
    if want is None or want == "":
        return not got
    if not got:
        return False
    if field_name in ("ht", "vat_amount", "ttc"):
        a, b = parse_amount(got), parse_amount(want)
        return a is not None and b is not None and abs(a - b) <= Decimal("0.001")
    if field_name == "supplier_name":
        return norm_supplier(got) == norm_supplier(want)
    if field_name == "invoice_number":
        return norm_number(got) == norm_number(want)
    return got == want


def run(cases: list[Case], workers: int) -> dict:
    from sqlalchemy import select
    from sqlalchemy.orm import sessionmaker

    from backend import processing_service as ps
    from backend import request_service as svc
    from backend.financial_extractor import InvoiceData
    from backend.security import pipeline_limiter
    from database import database as dbm
    from database.models import Client, Request, User

    pipeline_limiter.max_calls = 10 ** 6
    tmp = Path(tempfile.mkdtemp()) / "bench.db"
    eng = dbm.make_engine(f"sqlite:///{tmp}")
    dbm.engine, dbm.SessionLocal = eng, sessionmaker(bind=eng, expire_on_commit=False)
    dbm.init_db()
    with dbm.session_scope() as s:
        acc = s.scalars(select(User).where(User.role == "accountant")).first()
        client = s.scalars(select(Client).where(Client.firm_id == acc.firm_id)).first()
        ids = {}
        for c in cases:
            r = svc.create_request(s, acc, client.id, f"Facture {c.name}", "Veuillez vérifier cette facture.", sender="c@x.example",
                                   files=[(c.name, c.content)])
            ids[c.name] = r.id
    t0 = time.perf_counter()
    with dbm.session_scope() as s:
        acc = s.scalars(select(User).where(User.role == "accountant")).first()
        done, failed, err = ps.process_all_unprocessed(s, acc, workers=workers)
    wall = time.perf_counter() - t0
    rows = []
    with dbm.session_scope() as s:
        for c in cases:
            req = s.get(Request, ids[c.name])
            doc = req.documents[0]
            rec = ps.latest_extraction(s, doc.id)
            data = InvoiceData.from_json(rec.data_json) if rec and rec.outcome == "ok" else None
            ver = ps.latest_verification(s, req.id)
            from backend import analysis_service as an
            rd = an.latest_read(s, doc.id)
            ok = {f: (_eq(f, data.value(f) if data else None, c.truth[f])) for f in FIELDS}
            codes = sorted({x["code"] for x in json.loads(ver.checks_json) if x["severity"] in ("warning", "error")}) if ver else []
            wrong = {f: (data.value(f) if data else None, c.truth[f]) for f in FIELDS if not ok[f]}
            rows.append(dict(case=c.name, kind=c.kind, status=ver.status if ver else None, expect=c.expect,
                             read=rd.method if rd else None, fields=ok, extraction=rec.outcome if rec else None,
                             seconds=ver.processing_seconds if ver else None, codes=codes, wrong=wrong))
    return {"rows": rows, "wall_seconds": round(wall, 1), "done": done, "failed": failed, "error": err, "workers": workers}


def summarise(res: dict) -> str:
    rows = res["rows"]
    out = [f"# ACORA benchmark: {len(rows)} documents, {res['workers']} workers, wall time {res['wall_seconds']} s "
           f"({res['wall_seconds'] / max(1, len(rows)):.1f} s per document), failed pipelines: {res['failed']}", ""]
    out.append("## Field accuracy (value equals ground truth)")
    kinds = sorted({r["kind"] for r in rows})
    out.append("| kind | n | " + " | ".join(FIELDS) + " | all fields |")
    out.append("|---|---|" + "---|" * (len(FIELDS) + 1))
    for k in kinds + ["ALL"]:
        sub = [r for r in rows if k == "ALL" or r["kind"] == k]
        cells = [f"{100 * sum(r['fields'][f] for r in sub) / len(sub):.0f}%" for f in FIELDS]
        allf = 100 * sum(all(r["fields"].values()) for r in sub) / len(sub)
        out.append(f"| {k} | {len(sub)} | " + " | ".join(cells) + f" | {allf:.0f}% |")
    out.append("")
    err = [r for r in rows if r["expect"] == "error"]
    clean = [r for r in rows if r["expect"] == "verified"]
    blur = [r for r in rows if r["expect"] == "needs_human_review"]
    if err:
        out.append(f"* **Wrong totals detected**: {sum(r['status'] == 'error' for r in err)}/{len(err)} (status *error*)")
    if clean:
        fa = [r for r in clean if r["status"] != "verified"]
        out.append(f"* **Clean invoices verified without false alarm**: {len(clean) - len(fa)}/{len(clean)}"
                   + (" (false alarms: " + ", ".join(f"{r['case']}={r['status']}" for r in fa) + ")" if fa else ""))
    if blur:
        out.append(f"* **Unreadable (blurred) scans sent to a human**: {sum(r['status'] == 'needs_human_review' for r in blur)}/{len(blur)}")
    wrong_but_clean = [r for r in rows if r["status"] in ("verified",) and not all(r["fields"].values())]
    out.append(f"* **Silent errors** (status *verified* although a field is wrong): {len(wrong_but_clean)}/{len(rows)}"
               + (" -> " + ", ".join(r["case"] for r in wrong_but_clean) if wrong_but_clean else ""))
    from collections import Counter
    alarm_codes = Counter(c for r in clean if r["status"] != "verified" for c in r["codes"])
    if alarm_codes:
        out.append("* False-alarm causes (check codes on clean invoices): " + ", ".join(f"{k}×{v}" for k, v in alarm_codes.most_common()))
    bad = [r for r in rows if r["wrong"]]
    if bad:
        out.append("* Wrong values (got | truth): " + "; ".join(f"{r['case']}: " + ", ".join(f"{f}={g!r}|{w!r}" for f, (g, w) in r["wrong"].items()) for r in bad if r["kind"] != "fr_blur"))
    out.append(f"* Mean agent time per document: {sum(r['seconds'] or 0 for r in rows) / len(rows):.1f} s")
    return "\n".join(out)


def main() -> None:
    # the synthetic set mixes Tunisian (0/7/13/19) and French/UK style (10/20) VAT rates
    os.environ.setdefault("ACORA_VAT_RATES", "0,7,10,13,19,20")
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=36)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--folder"); ap.add_argument("--truth")
    ap.add_argument("--json", help="write raw results to this file")
    a = ap.parse_args()
    cases = load_folder_cases(Path(a.folder), Path(a.truth)) if a.folder else synthetic_cases(a.n, a.seed)
    res = run(cases, a.workers)
    text = summarise(res)
    sys.stdout.reconfigure(encoding="utf-8")
    print(text)
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
