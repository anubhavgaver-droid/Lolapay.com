import os, io, json, time, base64, secrets, hmac
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode, quote, urlsplit, parse_qsl
import requests, qrcode
from flask import Flask, request, session, redirect, render_template, jsonify, abort
from pymongo import MongoClient, ReturnDocument

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
app.config.update(SESSION_COOKIE_SAMESITE="Strict", SESSION_COOKIE_SECURE=True)
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
API_KEY = os.environ["API_KEY"]
db = MongoClient(os.environ["MONGO_URI"])["paytm_pay"]
STATUS_URL = "https://securegw.paytm.in/merchant-status/getTxnStatus"

def account():
    return db.settings.find_one({"_id": "paytm"})

def money(value):
    try:
        d = Decimal(str(value)).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None
    return str(d) if d.is_finite() and 1 <= d <= 100000 else None

def new_order(amount, note):
    acc = account()
    if not acc:
        abort(400, "Pehle admin page par Paytm account connect karein")
    oid = "ORD" + secrets.token_hex(10).upper()
    db.orders.insert_one({"_id": oid, "amount": amount, "note": note[:100], "status": "PENDING",
                          "mid": acc["mid"], "upi": acc["upi"], "name": acc["name"], "qr": acc.get("qr", ""),
                          "checked": 0, "created": datetime.now(timezone.utc)})
    return oid

def check(oid):
    order = db.orders.find_one({"_id": oid}) or abort(404)
    now = time.time()
    if order["status"] == "PAID" or now - order["checked"] < 4:
        return order
    db.orders.update_one({"_id": oid}, {"$set": {"checked": now}})
    try:
        data = requests.get(STATUS_URL, timeout=10, params={
            "JsonData": json.dumps({"MID": order["mid"], "ORDERID": oid})}).json()
    except (requests.RequestException, ValueError):
        return order
    if (data.get("STATUS") == "TXN_SUCCESS" and data.get("ORDERID") == oid
            and data.get("MID") == order["mid"]
            and money(data.get("TXNAMOUNT")) == order["amount"]):
        order = db.orders.find_one_and_update(
            {"_id": oid}, {"$set": {"status": "PAID", "txn": data.get("BANKTXNID")}},
            return_document=ReturnDocument.AFTER)
    return order

@app.route("/")
def home():
    return redirect("/admin")

@app.route("/admin", methods=["GET", "POST"])
def admin():
    error = link = None
    if request.method == "POST":
        f = request.form
        action = f.get("action")
        if action == "login":
            if hmac.compare_digest(f.get("password", "").encode(), ADMIN_PASSWORD.encode()):
                session["admin"] = True
            else:
                time.sleep(2)
                error = "Password galat hai"
        elif not session.get("admin"):
            abort(403)
        elif action == "connect":
            acc = {k: f.get(k, "").strip() for k in ("mid", "upi", "mobile", "name")}
            qr = f.get("qr", "").strip()
            qr_ok = not qr or (qr.startswith("upi://pay?") and dict(parse_qsl(urlsplit(qr).query)).get("pa") == acc["upi"])
            if all(acc.values()) and "@" in acc["upi"] and qr_ok:
                acc["qr"] = qr
                db.settings.replace_one({"_id": "paytm"}, acc, upsert=True)
            else:
                error = "Sabhi field sahi se bharein"
        elif action == "link":
            amount = money(f.get("amount"))
            if amount:
                link = request.url_root.replace("http://", "https://") + "pay/" + new_order(amount, f.get("note", ""))
            else:
                error = "Amount 1 se 100000 ke beech rakhein"
    ok = session.get("admin")
    return render_template("admin.html", ok=ok, error=error, link=link,
                           acc=account() if ok else None,
                           orders=list(db.orders.find().sort("created", -1).limit(20)) if ok else [])

@app.route("/pay/<oid>")
def pay(oid):
    o = db.orders.find_one({"_id": oid}) or abort(404)
    params = dict(parse_qsl(urlsplit(o.get("qr", "")).query))
    params.pop("sign", None)
    params.setdefault("pn", o["name"])
    params.update(pa=o["upi"], am=o["amount"], tr=oid, tn=oid, cu="INR")
    intent = "upi://pay?" + urlencode(params, quote_via=quote, safe="@")
    buf = io.BytesIO()
    qrcode.make(intent).save(buf, format="PNG")
    return render_template("pay.html", o=o, intent=intent, qr=base64.b64encode(buf.getvalue()).decode())

@app.route("/status/<oid>")
def status(oid):
    return jsonify(status=check(oid)["status"])

def require_key():
    if not hmac.compare_digest(request.headers.get("X-API-Key", "").encode(), API_KEY.encode()):
        abort(401)

@app.post("/api/create-order")
def api_create():
    require_key()
    body = request.get_json(silent=True) or {}
    amount = money(body.get("amount")) or abort(400)
    oid = new_order(amount, str(body.get("note", "")))
    return jsonify(order_id=oid, pay_url=request.url_root.replace("http://", "https://") + "pay/" + oid)

@app.get("/api/order/<oid>")
def api_order(oid):
    require_key()
    o = check(oid)
    return jsonify(order_id=oid, status=o["status"], amount=o["amount"], note=o["note"])

@app.get("/health")
def health():
    return "ok"
