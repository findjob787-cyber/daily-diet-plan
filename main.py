"""
दैनिक आहार फोटो  —  single-file FastAPI app (Vercel ready)

FIX: photos ab hamesha DB (bytea, AES-256-GCM encrypted) me save hoti hain aur har baar DB se fetch hoke
     user + admin dono ko dikhti hain. Browser session/localStorage me kuch save nahi hota.
     Purani DB me 'img/thumb' column na hone ki wajah se insert fail hota tha -> ab schema version (v3) se
     auto-migrate hota hai.

Saari settings (password, codes, secret) code ke upar SETTINGS me hardcoded hain.
"""
import os, json, time, base64, hmac, hashlib, threading, uuid
import urllib.request, urllib.parse
import concurrent.futures as cf
from datetime import datetime, timezone, timedelta

from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import CollectionInvalid
from bson.binary import Binary
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import serialization

# ===================== SETTINGS =====================
# Photos SIRF MongoDB me save hoti hain (memory / session / browser me kabhi nahi). DB na ho to upload nahi hoga.
MONGO_URL = "mongodb+srv://findjob362_db_user:T5tBHIA8QAqWNdHE@cluster0.nekxocc.mongodb.net/"
DB_NAME = "daily-diet-plan"          # database (run time par apne-aap ban jaata hai)
COL_UPLOADS = "uploads"              # photos (collection run time par ban jaati hai)
COL_LOGIN = "login_attempts"         # galat login try (collection run time par ban jaati hai)

USER_CODE = "RP@#123"      # user (upload)
UPLOAD_CODE = "PR@#321"    # admin (sab photo dekhe + delete)
APP_SECRET = "diet-photo::rohit@9211#$::secret-key"      # encryption keys isi se bante hain (badlogey to purani photos nahi khulengi)

GRANTED_IMG = ""
DENIED_IMG = ""
DEBUG = False      # True karoge to server ka error text response me aayega (sirf debugging ke liye)

USER_LOC, ADMIN_LOC = "Areraj", "Punjab"        # USER code sirf Areraj se | ADMIN code sirf Punjab (Mohali) se
ROLE_LOC = {"user": USER_LOC, "admin": ADMIN_LOC}

DAY_START, DAY_END = 390, 1379     # site sirf 6:30 AM se 11:00 PM tak khuli; uske baad har jagah 404
MAX_FAILS, LOCK_MIN = 3, 30     # 3 galat try -> 30 min ke liye red 404 (block)
TOKEN_TTL = 12 * 3600
MAX_IMG_BYTES = 3 * 1024 * 1024
# ====================================================

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
print("APP VERSION k: legacy-key decrypt + IMG DECRYPT FAIL log")   # startup par ye line dikhe to naya code chal raha hai
IST = timezone(timedelta(hours=5, minutes=30))
b64e = lambda b: base64.b64encode(b).decode()
b64d = lambda s: base64.b64decode(s)


def ist_min():
    n = datetime.now(IST)
    return n.hour * 60 + n.minute


# ---------------------------------------------------------------- keys
def _hk(info: bytes, n=32) -> bytes:
    return HKDF(hashes.SHA256(), n, None, info).derive(APP_SECRET.encode())

_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
DATA_KEY = _hk(b"data-at-rest")
SIGN_KEY = _hk(b"token-sign")
SRV_PRIV = ec.derive_private_key(int.from_bytes(_hk(b"ecdh-p256", 48), "big") % (_P256_N - 1) + 1, ec.SECP256R1())
SRV_PUB = b64e(SRV_PRIV.public_key().public_bytes(serialization.Encoding.X962,
                                                    serialization.PublicFormat.UncompressedPoint))


def link_key(epk_b64: str) -> bytes:
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64d(epk_b64))
    return HKDF(hashes.SHA256(), 32, None, b"dietphoto-v1").derive(SRV_PRIV.exchange(ec.ECDH(), peer))


def seal(data: bytes, aad: bytes) -> bytes:
    n = os.urandom(12)
    return n + AESGCM(DATA_KEY).encrypt(n, data, aad)


# Purani APP_SECRET se save hui photos bhi padhne ke liye (secret badalne se pehle ki photos recover ho jaati hain)
LEGACY_SECRETS = ("change-me::rohit@9211#$", "change-me-please")
LEGACY_KEYS = [HKDF(hashes.SHA256(), 32, None, b"data-at-rest").derive(x.encode()) for x in LEGACY_SECRETS]


def unseal(blob, aad: bytes) -> bytes:
    blob = bytes(blob)
    for k in [DATA_KEY] + LEGACY_KEYS:
        try:
            return AESGCM(k).decrypt(blob[:12], blob[12:], aad)
        except InvalidTag:
            continue
    raise InvalidTag()


def dev_hash(dev: str) -> str:
    return hmac.new(SIGN_KEY, ("dev:" + dev).encode(), hashlib.sha256).hexdigest()[:32]


def code_ok(a: str, b: str) -> bool:
    return hmac.compare_digest(hashlib.sha256(a.encode()).digest(), hashlib.sha256(b.encode()).digest())


# ---------------------------------------------------------------- token
def tok_make(p: dict) -> str:
    p = {**p, "exp": int(time.time()) + TOKEN_TTL}
    raw = b64e(json.dumps(p, separators=(",", ":")).encode())
    return raw + "." + hmac.new(SIGN_KEY, raw.encode(), hashlib.sha256).hexdigest()


def tok_read(t):
    try:
        raw, sig = t.split(".")
        if not hmac.compare_digest(sig, hmac.new(SIGN_KEY, raw.encode(), hashlib.sha256).hexdigest()):
            return None
        p = json.loads(b64d(raw))
        return p if p["exp"] > time.time() else None
    except Exception:
        return None


class ApiErr(Exception):
    pass


class DbDown(Exception):
    pass


RANK = {"none": 0, "user": 1, "admin": 2}


def need(d, role):
    p = tok_read(d.get("tok", ""))
    if not p:
        raise ApiErr("SESSION")
    if p["role"] != "none" and p["loc"] != ROLE_LOC.get(p["role"]):
        raise ApiErr("SESSION")                   # galat location ka role token chalega hi nahi
    if RANK[p["role"]] < RANK[role]:
        raise ApiErr("DENIED")
    return p


# ---------------------------------------------------------------- rules (sab code me, DB se kuch match nahi hota)
# Location: sirf coordinates ka circle code me. Areraj zone = Areraj + Bettiah/Champaran area, sirf Bihar.
ZONES = [  # (naam, lat, lng, radius_km, all_day)
    ("Punjab", 30.7046, 76.7179, 25, True),  # admin zone: Punjab ka Mohali district (sirf geocoder band ho tab ye circle chalta hai)
    ("Areraj", 26.68, 84.60, 70, True),      # user zone: Areraj + Bettiah district area, Bihar
]
BIHAR_BOX = (24.2, 27.6, 83.3, 88.3)         # lat_min, lat_max, lng_min, lng_max  (Areraj zone sirf Bihar ke andar)

WIN = [dict(meal="breakfast", o=450, c=540, min=1, max=2), dict(meal="lunch", o=600, c=720, min=2, max=3),
       dict(meal="snack", o=960, c=1080, min=2, max=2), dict(meal="dinner", o=1200, c=1320, min=2, max=3)]


def hav(la1, lo1, la2, lo2):
    from math import radians, sin, cos, asin, sqrt
    a = sin(radians(la2 - la1) / 2) ** 2 + cos(radians(la1)) * cos(radians(la2)) * sin(radians(lo2 - lo1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(a))


def coord_zone(lat, lng):
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    best = None
    for n, la, lo, r, ad in ZONES:
        if n == "Areraj" and not (BIHAR_BOX[0] <= lat <= BIHAR_BOX[1] and BIHAR_BOX[2] <= lng <= BIHAR_BOX[3]):
            continue
        dist = hav(la, lo, lat, lng)
        if dist <= r and (best is None or dist < best[0]):
            best = (dist, n, ad)
    return {"name": best[1], "all_day": best[2]} if best else None


# State + District: server lat/lng ko reverse-geocode karke (OpenStreetMap) state aur district nikalta hai,
# phir naam se match karta hai. Coordinates ka circle sirf tab chalta hai jab geocoder se jawab hi na aaye.
AREARAJ_STATE = "bihar"
AREARAJ_DISTRICTS = ("champaran", "bettiah", "motihari")      # West/East (Purbi/Paschim) Champaran, Bettiah, Motihari
ADMIN_STATE = "punjab"                                         # Punjab, country India
ADMIN_DISTRICTS = ("mohali", "sahibzada ajit singh", "sas nagar", "ajitgarh")   # sirf Mohali district
_GEO = {}


def geo(lat, lng):
    k = (round(lat, 2), round(lng, 2))
    hit = _GEO.get(k)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    q = urllib.parse.urlencode({"format": "jsonv2", "lat": lat, "lon": lng, "zoom": 10,
                                "addressdetails": 1, "accept-language": "en"})
    rq = urllib.request.Request("https://nominatim.openstreetmap.org/reverse?" + q,
                                headers={"User-Agent": "diet-photo-app/1.0"})
    with urllib.request.urlopen(rq, timeout=6) as r:
        a = json.loads(r.read()).get("address", {})
    out = {"cc": str(a.get("country_code", "")).lower(), "state": str(a.get("state", "")).lower(),
           "district": " ".join(str(a.get(x, "")) for x in ("state_district", "county", "district", "city_district",
                                                          "city", "town", "village")).lower()}
    _GEO[k] = (time.time(), out)
    return out


def match_zone(lat, lng):
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    try:
        g = geo(lat, lng)
    except Exception as e:
        print("geocode failed, coordinate fallback:", repr(e))
        return coord_zone(lat, lng)
    if g["cc"] != "in":
        return None
    if g["state"] == AREARAJ_STATE and any(w in g["district"] for w in AREARAJ_DISTRICTS):
        return {"name": "Areraj", "all_day": True}
    if g["state"] == ADMIN_STATE and any(w in g["district"] for w in ADMIN_DISTRICTS):
        return {"name": "Punjab", "all_day": True}
    return None


def today():
    return datetime.now(IST).date()


def is_open(p):
    m = ist_min()
    return (DAY_START <= m <= DAY_END) if p["all"] else any(w["o"] <= m < w["c"] for w in WIN)


def scope(p):
    """Photos kis location ki dekhni/hatani hain: admin (Punjab se) user-zone (Areraj) ki saari photos dekhta hai."""
    return USER_LOC if p["role"] == "admin" else p["loc"]


def ip_key(req):
    ip = (req.headers.get("x-forwarded-for", "") or "x").split(",")[0].strip()
    return hmac.new(SIGN_KEY, ("ip:" + ip).encode(), hashlib.sha256).hexdigest()[:32]


# ---------------------------------------------------------------- storage (MongoDB)
class Mongo:
    kind = "mongodb"

    def __init__(self, url):
        self.cl = MongoClient(url, serverSelectionTimeoutMS=8000, tz_aware=True)
        self.db = self.cl[DB_NAME]

    def init(self):
        self.cl.admin.command("ping")
        have = set(self.db.list_collection_names())
        for name in (COL_UPLOADS, COL_LOGIN):          # collections run time par banti hain
            if name not in have:
                try:
                    self.db.create_collection(name)
                    print("collection created:", DB_NAME + "." + name)
                except CollectionInvalid:
                    pass
        self.up, self.lg = self.db[COL_UPLOADS], self.db[COL_LOGIN]
        self.up.create_index([("loc", ASCENDING), ("day", ASCENDING), ("meal", ASCENDING)])
        self.up.create_index([("at", DESCENDING)])
        self.lg.create_index([("k", ASCENDING), ("at", ASCENDING)])
        self.lg.create_index("at", expireAfterSeconds=86400)      # purani galat tries apne-aap hat jaati hain

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    def add_fail(self, keys):
        self.lg.insert_many([{"k": k, "at": self._now()} for k in keys])

    def fails(self, keys):
        cut = self._now() - timedelta(minutes=LOCK_MIN)
        return max([self.lg.count_documents({"k": k, "at": {"$gt": cut}}) for k in keys] or [0])

    def clear_fails(self, keys):
        self.lg.delete_many({"k": {"$in": keys}})

    def count(self, loc, meal, day):
        return self.up.count_documents({"loc": loc, "meal": meal, "day": str(day)})

    def insert(self, r):
        self.up.insert_one({"_id": r["id"], "meal": r["meal"], "lat": r["lat"], "lng": r["lng"], "owner": r["owner"],
                            "loc": r["loc"], "day": str(r["day"]), "img": Binary(r["img"]), "thumb": Binary(r["thumb"]),
                            "mime": "image/jpeg", "at": self._now()})
        if self.up.count_documents({"_id": r["id"], "img": {"$exists": True}}) != 1:     # sach me save hui?
            raise ApiErr("FAIL")

    def listing(self, loc, day):
        cur = self.up.find({"loc": loc, "day": str(day), "img": {"$exists": True}}, {"meal": 1, "at": 1}) \
                     .sort("at", DESCENDING).limit(300)
        return [(str(d["_id"]), d["meal"], d["at"]) for d in cur]

    def get(self, iid, loc, full):
        f = "img" if full else "thumb"
        d = self.up.find_one({"_id": iid, "loc": loc}, {f: 1})
        return bytes(d[f]) if d and d.get(f) is not None else None

    def history(self, loc, since_day):
        cur = self.up.find({"loc": loc, "day": {"$gte": str(since_day)}, "img": {"$exists": True}},
                           {"meal": 1, "at": 1, "day": 1}).sort("at", DESCENDING).limit(900)
        return [(str(d["_id"]), d["meal"], d["at"], d["day"]) for d in cur]

    def _flt(self, iid, loc, admin):
        f = {"_id": iid, "loc": loc}
        if not admin:                                   # user: sirf 24 ghante ke andar, admin: kabhi bhi
            f["at"] = {"$gt": self._now() - timedelta(hours=24)}
        return f

    def delete(self, iid, loc, admin):
        return self.up.delete_one(self._flt(iid, loc, admin)).deleted_count == 1

    def replace(self, iid, loc, admin, img, th):
        return self.up.update_one(self._flt(iid, loc, admin),
                                  {"$set": {"img": Binary(img), "thumb": Binary(th), "mime": "image/jpeg"}}).modified_count == 1


_store = None
_lock = threading.Lock()
_down = 0


def store():
    """Hamesha MongoDB. DB na mile to DbDown (503) — photo kahin aur save nahi hoti."""
    global _store, _down
    with _lock:
        if _store is None:
            if time.time() < _down:
                raise DbDown()
            try:
                st = Mongo(MONGO_URL)
                st.init()
                _store = st
                print("Storage: MongoDB ->", DB_NAME)
            except Exception as e:
                print("MongoDB init failed:", repr(e))
                _down = time.time() + 20
                raise DbDown()
    return _store


def fails(keys):
    return store().fails(keys)


# ---------------------------------------------------------------- handlers
def h_access(d, req):
    lat, lng, dev = float(d["lat"]), float(d["lng"]), str(d["dev"])[:64]
    dh = dev_hash(dev)
    if fails([ip_key(req), dh]) >= MAX_FAILS:
        return {"closed": True, "blocked": True}
    loc = match_zone(lat, lng)
    if not loc:
        return {"closed": True}
    p = {"loc": loc["name"], "all": bool(loc["all_day"]), "dev": dh}
    if not is_open(p):
        return {"closed": True}
    role = "none"
    old = tok_read(d.get("tok0") or "")
    if old and old["loc"] == p["loc"] and old["dev"] == p["dev"] and ROLE_LOC.get(old["role"]) == p["loc"]:
        role = old["role"]
    return {"closed": False, "role": role, "all": p["all"],
            "tok": tok_make({**p, "role": role}), "tn": tok_make({**p, "role": "none"})}


def h_login(d, req):
    p = need(d, "none")
    code = str(d.get("code", ""))[:100]
    keys = [ip_key(req), p["dev"]]
    st = store()
    if st.fails(keys) >= MAX_FAILS:
        raise ApiErr("LOCKED")
    role = "admin" if code_ok(code, UPLOAD_CODE) else "user" if code_ok(code, USER_CODE) else None
    if role is not None and p["loc"] != ROLE_LOC[role]:
        role = None
    if role is None:
        st.add_fail(keys)
        n = st.fails(keys)
        return {"ok": False, "left": max(0, MAX_FAILS - n), "locked": n >= MAX_FAILS}
    st.clear_fails(keys)
    return {"ok": True, "role": role, "tok": tok_make({"loc": p["loc"], "all": p["all"], "dev": p["dev"], "role": role})}


def h_data(d, req):
    p = need(d, "user")
    if not is_open(p):
        raise ApiErr("CLOSED")
    gal = [{"id": str(i), "meal": m, "t": t.astimezone(IST).strftime("%H:%M")}
           for i, m, t in store().listing(scope(p), today())]
    return {"ok": True, "gal": gal, "win": WIN, "now": ist_min(), "role": p["role"]}


def h_img(d, req):
    p = need(d, "user")
    iid = str(uuid.UUID(str(d["id"])))
    blob = store().get(iid, scope(p), bool(d.get("full")))
    if blob is None:
        raise ApiErr("NOTFOUND")
    try:
        raw = unseal(blob, iid.encode())
    except Exception as e:
        print("IMG DECRYPT FAIL", iid, repr(e))     # APP_SECRET badla ho to purani photos yahin fail hongi
        raise ApiErr("DECRYPT")
    return {"ok": True, "mime": "image/jpeg", "b": b64e(raw)}


def _chk_img(d):
    img, th = b64d(d["img"]), b64d(d["th"])
    if len(img) > MAX_IMG_BYTES or len(th) > 300_000:
        raise ApiErr("TOOBIG")
    if img[:2] != b"\xff\xd8" or th[:2] != b"\xff\xd8":
        raise ApiErr("NOTIMG")
    return img, th


def _chk_loc(d, p):
    lat, lng = float(d["lat"]), float(d["lng"])
    z = match_zone(lat, lng)
    if not z or z["name"] != p["loc"]:
        raise ApiErr("LOCATION")
    return lat, lng


def h_upload(d, req):
    p = need(d, "user")
    if p["role"] != "user":
        raise ApiErr("DENIED")
    img, th = _chk_img(d)
    if not is_open(p):
        raise ApiErr("CLOSED")
    w = next((w for w in WIN if w["meal"] == str(d["meal"])), None)
    if not w:
        raise ApiErr("FAIL")
    lat, lng = _chk_loc(d, p)
    if not (w["o"] <= ist_min() < w["c"]):
        raise ApiErr("TIME")
    st, day = store(), today()
    if st.count(p["loc"], w["meal"], day) >= w["max"]:
        raise ApiErr("MAX")
    uid = str(uuid.uuid4())
    st.insert(dict(id=uid, meal=w["meal"], lat=lat, lng=lng, owner="user:" + p["loc"], loc=p["loc"], day=day,
                   img=seal(img, uid.encode()), thumb=seal(th, uid.encode())))
    return {"ok": True, "id": uid}


def h_replace(d, req):
    p = need(d, "user")                           # user 24 ghante ke andar, admin kabhi bhi
    img, th = _chk_img(d)
    if not is_open(p):
        raise ApiErr("CLOSED")
    _chk_loc(d, p)
    iid = str(uuid.UUID(str(d["id"])))
    if not store().replace(iid, scope(p), p["role"] == "admin", seal(img, iid.encode()), seal(th, iid.encode())):
        raise ApiErr("EXPIRED")
    return {"ok": True}


def h_history(d, req):
    p = need(d, "user")                           # admin aur user dono: pichle 30 din ki hisitory (aaj ko chhodkar)
    if not is_open(p):
        raise ApiErr("CLOSED")
    td = today()
    days = {}
    for i, m, t, day in store().history(scope(p), td - timedelta(days=30)):
        if day != str(td):
            days.setdefault(day, []).append({"id": i, "meal": m, "t": t.astimezone(IST).strftime("%H:%M")})
    for v in days.values():
        v.reverse()
    return {"ok": True, "days": [{"day": k, "items": v} for k, v in sorted(days.items(), reverse=True)]}


def h_delete(d, req):
    p = need(d, "user")                           # user 24 ghante ke andar, admin kabhi bhi
    if not store().delete(str(uuid.UUID(str(d["id"]))), scope(p), p["role"] == "admin"):
        raise ApiErr("EXPIRED")
    return {"ok": True}


ROUTES = {"access": h_access, "login": h_login, "data": h_data, "img": h_img, "upload": h_upload,
          "replace": h_replace, "delete": h_delete, "history": h_history}


# ---------------------------------------------------------------- web
@app.get("/api/pub")
def pub():
    return JSONResponse({"pub": SRV_PUB}, headers={"Cache-Control": "no-store"})


@app.post("/api/x/{route}")
async def api(route: str, request: Request):
    fn = ROUTES.get(route)
    try:
        body = await request.json()
        key = link_key(body["e"])
        data = json.loads(AESGCM(key).decrypt(b64d(body["n"]), b64d(body["c"]), route.encode()))
        if fn is None or abs(time.time() - float(data.get("ts", 0))) > 300:
            raise ValueError
    except Exception:
        return JSONResponse({"err": "bad"}, status_code=400)
    try:
        out = await run_in_threadpool(fn, data, request)
    except ApiErr as e:
        out = {"ok": False, "err": str(e)}
    except DbDown:
        return JSONResponse({"err": "db"}, status_code=503)
    except Exception as e:
        print("ERR", route, repr(e))
        out = {"ok": False, "err": "FAIL"}
        if DEBUG:
            out["dbg"] = repr(e)[:160]
    n = os.urandom(12)
    ct = AESGCM(key).encrypt(n, json.dumps(out).encode(), b"r:" + route.encode())
    return JSONResponse({"n": b64e(n), "c": b64e(ct)}, headers={"Cache-Control": "no-store"})


HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
           "Permissions-Policy": "geolocation=(self)",
           "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data: https:; "
                                      "style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'"}


@app.get("/", response_class=HTMLResponse)
def index():
    cfg = json.dumps({"granted": GRANTED_IMG, "denied": DENIED_IMG, "dayStart": DAY_START, "dayEnd": DAY_END})
    return HTMLResponse(PAGE.replace("__CFG__", cfg), headers=HEADERS)


PAGE = r"""<!DOCTYPE html>
<html lang="hi"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#070b16">
<title>दैनिक आहार फोटो</title>
<style>
:root{--bg:#070b16;--card:#101936cc;--card2:#16214a;--tx:#e8ecff;--mu:#8b97c4;--bd:#25335f;--g:#00e5ff;--g2:#7c4dff;--ok:#00e676;--r:#ff3d71;--warn:#ffb300;--sh:0 12px 40px #0009}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{color-scheme:dark}
body{margin:0;font-family:"Segoe UI",system-ui,-apple-system,"Noto Sans Devanagari",sans-serif;color:var(--tx);min-height:100vh;
 background:radial-gradient(1100px 600px at 8% -10%,#1c2f7a66,transparent 60%),radial-gradient(900px 500px at 100% 0,#7c4dff2e,transparent 55%),var(--bg)}
body:before{content:"";position:fixed;inset:0;z-index:0;pointer-events:none;
 background-image:linear-gradient(#ffffff08 1px,transparent 1px),linear-gradient(90deg,#ffffff08 1px,transparent 1px);background-size:46px 46px;
 -webkit-mask-image:linear-gradient(#000,transparent 85%);mask-image:linear-gradient(#000,transparent 85%)}
#app{position:relative;z-index:1}
.wrap{max-width:800px;margin:auto;padding:0 14px 70px}
.center{display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:100vh;text-align:center;padding:20px}
.hello{font-size:3rem;font-weight:800;background:linear-gradient(90deg,var(--g),var(--g2));-webkit-background-clip:text;background-clip:text;color:transparent}
.mu{color:var(--mu)}
.e404{font-size:7rem;font-weight:900;color:var(--r);text-shadow:0 0 30px var(--r);animation:pulse 1.2s infinite,shake 3s infinite}
@keyframes pulse{50%{transform:scale(1.1);text-shadow:0 0 55px var(--r)}}
@keyframes shake{0%,90%,100%{rotate:0deg}93%{rotate:-4deg}96%{rotate:4deg}}
.e404t{color:var(--r);font-size:1.3rem;animation:blink 1.5s infinite}
@keyframes blink{50%{opacity:.4}}
.spin{width:50px;height:50px;border:4px solid #25335f;border-top-color:var(--g);border-radius:50%;animation:sp 1s linear infinite;box-shadow:0 0 22px #00e5ff55}
@keyframes sp{to{transform:rotate(360deg)}}

/* ===== header ===== */
.top{position:sticky;top:0;z-index:40;margin:0 -14px 16px;padding:14px 18px;
 background:linear-gradient(180deg,#0c1330f2,#0c1330cc);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);
 border-bottom:1px solid var(--bd);box-shadow:0 8px 30px #0008;display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px}
.top:after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;background:linear-gradient(90deg,transparent,var(--g),var(--g2),transparent);opacity:.9}
.top .hi{font-size:1.2rem;font-weight:800;letter-spacing:.2px}
.top .sub{font-size:.8rem;color:var(--mu);margin-top:3px}
.rt{display:flex;align-items:center;gap:8px}
.badge{display:inline-block;background:linear-gradient(135deg,#00e5ff22,#7c4dff33);border:1px solid #00e5ff66;color:var(--g);border-radius:8px;padding:4px 11px;font-size:.74rem;font-weight:800;letter-spacing:.8px;text-transform:uppercase;box-shadow:0 0 14px #00e5ff33}
button.ghost{background:transparent;color:var(--tx);border:1px solid var(--bd);width:auto;margin:0;padding:6px 13px;font-size:.8rem;border-radius:8px;box-shadow:none}
button.ghost:hover{border-color:var(--r);color:var(--r)}
.ref{margin:0 0 6px;padding:10px;font-size:.9rem}

/* ===== stats ===== */
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(112px,1fr));gap:10px;margin:0 0 14px}
.stat{background:var(--card);border:1px solid var(--bd);border-radius:14px;padding:12px;text-align:center;box-shadow:var(--sh);position:relative;overflow:hidden}
.stat:before{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--g),var(--g2))}
.stat b{display:block;font-size:1.8rem;font-weight:900;color:var(--g);text-shadow:0 0 18px #00e5ff77}
.stat span{font-size:.74rem;color:var(--mu)}

/* ===== alerts / toasts ===== */
.alert{background:#2a0f1f;color:#ff8fab;border:1px solid #ff3d7155;border-left:5px solid var(--r);padding:11px 14px;margin:8px 0;border-radius:12px;font-weight:600;font-size:.9rem}
.alert.info{background:#2a2310;color:#ffd666;border-color:#ffb30055;border-left-color:var(--warn)}
.alert.ok{background:#0b2a1d;color:#69f0ae;border-color:#00e67655;border-left-color:var(--ok)}
#toasts{position:fixed;top:10px;left:10px;right:10px;z-index:200;max-width:560px;margin:auto;pointer-events:none}
#toasts .alert{pointer-events:auto;box-shadow:var(--sh);animation:slide .3s;backdrop-filter:blur(8px)}
@keyframes slide{from{transform:translateY(-14px);opacity:0}}

/* ===== meal cards ===== */
.sh{margin:20px 2px 4px;font-size:.78rem;letter-spacing:2px;text-transform:uppercase;color:var(--g);font-weight:800}
.card{background:var(--card);border:1px solid var(--bd);border-radius:18px;padding:16px;margin:14px 0;box-shadow:var(--sh);position:relative;overflow:hidden;backdrop-filter:blur(8px)}
.card:before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:linear-gradient(180deg,var(--g),var(--g2))}
.card:not(.lock):not(.late){border-color:#00e5ff66;box-shadow:var(--sh),0 0 26px #00e5ff22;animation:glow 2.8s ease-in-out infinite}
@keyframes glow{50%{box-shadow:var(--sh),0 0 38px #7c4dff55}}
.card.lock:before{background:#475085}.card.late:before{background:var(--r)}
.card.late{border-color:#ff3d7155}
.ch{display:flex;align-items:center;gap:12px}
.ic{width:48px;height:48px;border-radius:14px;background:linear-gradient(135deg,#00e5ff22,#7c4dff33);border:1px solid #00e5ff44;display:flex;align-items:center;justify-content:center;font-size:1.6rem;flex:none}
.ct{flex:1;min-width:0}.ct h3{margin:0;font-size:1.05rem;font-weight:800}.ct small{color:var(--mu);font-size:.78rem}
.cnt{font-weight:900;font-size:1rem;background:#00e5ff1a;border:1px solid #00e5ff77;color:var(--g);border-radius:10px;padding:5px 12px;text-shadow:0 0 10px #00e5ff88}
.card.lock .cnt{background:#47508522;border-color:#475085;color:var(--mu);text-shadow:none}
.card.late .cnt{background:#ff3d7122;border-color:var(--r);color:var(--r);text-shadow:none}
.pbar{height:8px;background:#0a1030;border:1px solid var(--bd);border-radius:8px;margin:14px 0 10px;overflow:hidden}
.pbar i{display:block;height:100%;background:linear-gradient(90deg,var(--g),var(--g2));border-radius:8px;box-shadow:0 0 14px var(--g);transition:width .6s}
.cd{display:inline-block;margin:0 0 10px;padding:6px 14px;border-radius:8px;font-weight:800;font-size:.85rem;font-variant-numeric:tabular-nums;
 background:#00e6761a;color:var(--ok);border:1px solid #00e67666;text-shadow:0 0 10px #00e67699}
.cd.s0{background:#ffb3001a;color:var(--warn);border-color:#ffb30066;text-shadow:none}
.cd.s2{background:#47508522;color:var(--mu);border-color:#475085;text-shadow:none}
.cd.hot{background:#ff3d7122;color:var(--r);border-color:var(--r);animation:blink 1s infinite;text-shadow:none}
.grid3{display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:6px}
.cell{position:relative;aspect-ratio:1;border-radius:14px;overflow:hidden;background:#0a1030;border:1px solid var(--bd)}
.cell.sk:after{content:"";position:absolute;inset:0;background:linear-gradient(100deg,transparent 30%,#00e5ff22 50%,transparent 70%);animation:sh 1.2s infinite}
@keyframes sh{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
.cell img{width:100%;height:100%;object-fit:cover;display:block;cursor:zoom-in;transition:transform .25s}
.cell img:not([src]){opacity:0}
.cell:hover img{transform:scale(1.05)}
.cell:hover{border-color:var(--g)}
.cell.empty{background:#0a103088;border:2px dashed #475085;display:flex;align-items:center;justify-content:center;color:#475085;font-size:1.8rem}
.cell.empty.go{border-color:var(--g);color:var(--g);cursor:pointer;animation:glow2 2s infinite}
@keyframes glow2{50%{box-shadow:0 0 20px #00e5ff55 inset}}
.cell .tm{position:absolute;top:6px;left:6px;background:#050814cc;border:1px solid #ffffff22;color:var(--g);padding:1px 8px;border-radius:8px;font-size:.7rem;font-weight:700;z-index:2}
.act{position:absolute;bottom:0;left:0;right:0;display:flex;background:#050814ee;z-index:2;border-top:1px solid var(--bd)}
.act button{margin:0;padding:8px 4px;font-size:.78rem;flex:1;border-radius:0;background:transparent;width:auto;box-shadow:none;color:var(--tx)}
.act button.dl{color:var(--r)}
.cell.bad{display:flex;align-items:center;justify-content:center;text-align:center;padding:6px;color:var(--r);font-size:.74rem;font-weight:700}
.cell.bad:before{content:attr(data-msg)}.cell.bad img{display:none}
.mt{margin:6px 0;padding:18px;text-align:center;color:var(--mu);border:2px dashed var(--bd);border-radius:14px}
button{background:linear-gradient(135deg,var(--g),var(--g2));color:#06102a;border:0;padding:13px 14px;border-radius:12px;font-size:.98rem;font-weight:800;cursor:pointer;margin-top:12px;width:100%;
 letter-spacing:.3px;box-shadow:0 8px 24px #7c4dff44,0 0 0 1px #ffffff22 inset;transition:transform .12s,box-shadow .2s,filter .2s}
button:hover{filter:brightness(1.1);box-shadow:0 10px 30px #00e5ff55}
button:active{transform:scale(.97)}
button:disabled{background:#232c52;color:#6a76a8;box-shadow:none;cursor:not-allowed;filter:none}

/* ===== login (corporate + gaming) ===== */
.auth{min-height:100vh;display:grid;grid-template-columns:1.15fr 1fr;align-items:center;gap:36px;max-width:1080px;margin:auto;padding:28px 22px}
@media(max-width:820px){.auth{grid-template-columns:1fr;gap:18px;padding:20px 16px}}
.brand .logo{width:64px;height:64px;border-radius:18px;background:linear-gradient(135deg,var(--g),var(--g2));display:flex;align-items:center;justify-content:center;font-size:2rem;box-shadow:0 0 34px #00e5ff77}
.brand h1{margin:18px 0 4px;font-size:2.3rem;line-height:1.15;font-weight:900}
.brand h1 span{background:linear-gradient(90deg,var(--g),var(--g2));-webkit-background-clip:text;background-clip:text;color:transparent}
.brand .tag{margin:0 0 14px;font-size:.78rem;letter-spacing:3px;text-transform:uppercase;color:var(--g);font-weight:800}
.brand .desc{color:#b4bee6;line-height:1.7;margin:0 0 18px;font-size:.98rem}
.feat{list-style:none;margin:0 0 20px;padding:0;display:grid;gap:9px}
.feat li{background:var(--card);border:1px solid var(--bd);border-radius:12px;padding:10px 14px;font-size:.9rem;display:flex;gap:10px;align-items:center}
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.kpis div{text-align:center;border:1px solid var(--bd);border-radius:12px;padding:10px 4px;background:#0a1030aa}
.kpis b{display:block;font-size:1.3rem;color:var(--g);text-shadow:0 0 14px #00e5ff77}.kpis span{font-size:.7rem;color:var(--mu)}
.lg{background:var(--card);padding:30px 26px;border-radius:22px;box-shadow:var(--sh),0 0 50px #7c4dff22;width:100%;border:1px solid #00e5ff44;position:relative;overflow:hidden;backdrop-filter:blur(14px)}
.lg:before{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--g),var(--g2),var(--g))}
.lg .lo{font-size:.72rem;letter-spacing:3px;color:var(--g);font-weight:800;text-transform:uppercase}
.lg h2{margin:6px 0 4px;font-size:1.5rem;font-weight:900}
.lg label{display:block;text-align:left;margin:18px 0 6px;font-size:.78rem;color:var(--mu);font-weight:700;letter-spacing:1px;text-transform:uppercase}
input.code{width:100%;padding:14px;font-size:1.2rem;text-align:center;border-radius:12px;border:1px solid var(--bd);background:#070b1a;color:var(--tx);letter-spacing:.3em;outline:0;transition:.2s}
input.code:focus{border-color:var(--g);box-shadow:0 0 0 3px #00e5ff33,0 0 24px #00e5ff33}
.lg .note{margin:14px 0 0;font-size:.76rem;color:var(--mu);line-height:1.5}
.lg .secure{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:16px}
.lg .secure span{font-size:.68rem;color:var(--mu);border:1px solid var(--bd);border-radius:20px;padding:3px 10px}

.sab{background:var(--card2);max-width:380px;width:92%;padding:28px 22px;border-radius:22px;border:1px solid var(--g);box-shadow:0 0 60px #00e5ff44;animation:pop .35s}
.sab .big{font-size:3rem;animation:ring 1s infinite}.sab h2{margin:6px 0 6px;font-size:1.3rem}.sab p{color:#b4bee6;margin:0 0 6px;line-height:1.6}
.sab .lt{width:100%;margin-top:10px;padding:11px}
@keyframes ring{0%,100%{rotate:0deg}20%{rotate:-14deg}40%{rotate:14deg}60%{rotate:-8deg}80%{rotate:8deg}}
/* ===== overlays ===== */
.ov{position:fixed;inset:0;background:#030510ee;display:none;flex-direction:column;align-items:center;justify-content:center;z-index:120;color:#fff;text-align:center;padding:20px;backdrop-filter:blur(6px)}
.ov img{max-width:min(80vw,320px);max-height:55vh;border-radius:22px;animation:pop .35s;filter:drop-shadow(0 0 30px #00e5ff77)}
.ov.no img{animation:pop .35s,shk .5s .35s;filter:drop-shadow(0 0 30px #ff3d71aa)}
@keyframes pop{from{transform:scale(.4);opacity:0}}
@keyframes shk{25%{transform:translateX(-12px)}75%{transform:translateX(12px)}}
#zoom{background:#030510f2}#zoom img{max-width:96vw;max-height:84vh;border-radius:14px;box-shadow:0 0 50px #7c4dff55;filter:none}
#zoom .x{position:absolute;top:14px;right:14px;width:42px;height:42px;border-radius:50%;background:#ffffff1a;color:#fff;font-size:1.2rem;margin:0;padding:0;display:flex;align-items:center;justify-content:center;box-shadow:none}
#pop{position:fixed;inset:0;background:#030510e6;display:none;align-items:center;justify-content:center;z-index:99;backdrop-filter:blur(6px)}
#pop>div{background:var(--card2);max-width:390px;margin:16px;padding:26px;border-radius:20px;border:1px solid var(--r);box-shadow:0 0 50px #ff3d7144;text-align:center}
#pop h2{color:var(--r);margin:0 0 8px}
#bar{height:5px;background:linear-gradient(90deg,var(--r),var(--warn));width:100%;margin-top:14px;transform-origin:left;border-radius:4px}
#bar.go{animation:shrink 4s linear forwards}
@keyframes shrink{to{transform:scaleX(0)}}
#up{position:fixed;left:0;right:0;bottom:0;background:linear-gradient(180deg,#101a3ef5,#0a1030);border-top:1px solid var(--g);color:var(--tx);text-align:center;padding:16px;display:none;z-index:150;border-radius:22px 22px 0 0;box-shadow:0 -10px 40px #00e5ff33}
#up .pg{height:7px;background:#0a1030;border:1px solid var(--bd);border-radius:6px;margin:10px auto 0;max-width:420px;overflow:hidden}
#up .pg i{display:block;height:100%;background:linear-gradient(90deg,var(--g),var(--g2));box-shadow:0 0 14px var(--g);width:0;transition:width .3s}
#up .pv{display:flex;gap:8px;justify-content:center;margin-top:10px}
#up .pv img{width:60px;height:60px;object-fit:cover;border-radius:10px;border:2px solid var(--g)}

/* ===== v2: premium look + full mobile responsive ===== */
:root{--gold:#f5c76a}
html,body{overflow-x:hidden;max-width:100%}
body:after{content:"";position:fixed;z-index:0;width:60vmax;height:60vmax;left:-20vmax;top:-30vmax;pointer-events:none;
 background:radial-gradient(circle,#00e5ff22,transparent 60%);filter:blur(40px);animation:aur 18s ease-in-out infinite alternate}
@keyframes aur{to{transform:translate(45vmax,25vmax)}}
.wrap{max-width:1040px;padding:0 16px calc(96px + env(safe-area-inset-bottom))}
.top{margin:0 -16px 16px}
.card{border-radius:20px;box-shadow:var(--sh),inset 0 1px 0 #ffffff14}
.card.day{animation:none!important;border-color:var(--bd)!important;box-shadow:var(--sh),inset 0 1px 0 #ffffff14!important}
.badge.gold{color:var(--gold);border-color:#f5c76a88;background:linear-gradient(135deg,#f5c76a22,#7c4dff22);box-shadow:0 0 14px #f5c76a33}
.meals{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,430px),1fr));gap:16px;align-items:start}
.meals .card{margin:0}
.grid3,.stats,.meals{min-width:0}
.tabs{display:flex;gap:6px;margin:0 0 16px;padding:5px;background:#0a1030cc;border:1px solid var(--bd);border-radius:14px;width:max-content;max-width:100%;backdrop-filter:blur(10px)}
.tabs button{margin:0;width:auto;padding:9px 20px;background:transparent;color:var(--mu);box-shadow:none;font-size:.9rem;display:flex;align-items:center;gap:8px;border-radius:10px}
.tabs button.on{background:linear-gradient(135deg,#00e5ff26,#7c4dff40);color:#fff;box-shadow:0 0 0 1px #00e5ff66 inset,0 0 18px #00e5ff33}
.tabs i{font-style:normal}
.day .dh{display:flex;align-items:center;gap:12px;cursor:pointer;flex-wrap:wrap}
.dd b{display:block;font-size:1rem}.dd small{color:var(--mu)}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}
.chip{font-size:.72rem;font-weight:700;padding:3px 9px;border-radius:20px;border:1px solid}
.chip.ok{color:var(--ok);border-color:#00e67655;background:#00e6761a}
.chip.bad{color:var(--r);border-color:#ff3d7155;background:#ff3d7122}
.arr{color:var(--g);font-size:1.1rem}
.hm{margin-top:14px}.hm h4{margin:0 0 4px;font-size:.88rem;color:#c5cdf0}.hm h4 small{color:var(--g)}
@media(min-width:1100px){.grid3{grid-template-columns:repeat(3,1fr)}}
@media(max-width:820px){.panel{order:-1}.brand h1{font-size:1.8rem}.kpis b{font-size:1.05rem}}
@media(max-width:700px){
 .wrap{padding:0 12px calc(100px + env(safe-area-inset-bottom))}
 .top{margin:0 -12px 14px;padding:12px 14px}
 .top .hi{font-size:1.02rem}
 .tabs{position:fixed;left:12px;right:12px;bottom:calc(10px + env(safe-area-inset-bottom));z-index:70;width:auto;margin:0;padding:6px;border-radius:18px;
  background:#0b1230f2;box-shadow:0 10px 40px #000c,0 0 0 1px #00e5ff33}
 .tabs button{flex:1;flex-direction:column;gap:2px;padding:8px 4px;font-size:.72rem;justify-content:center}
 .tabs i{font-size:1.25rem}
 .grid3{gap:8px}
 .card{padding:14px;border-radius:18px}
 .ic{width:42px;height:42px;font-size:1.4rem}
 .stats{grid-template-columns:repeat(2,minmax(0,1fr))}
 .act button{font-size:.7rem;padding:7px 2px}
 .chips{margin-left:0;width:100%}
 .lg{padding:24px 18px}
 #up{padding-bottom:calc(16px + env(safe-area-inset-bottom))}
 #toasts{left:8px;right:8px}
}
@media(max-width:360px){.cnt{padding:4px 8px;font-size:.9rem}.ct small{font-size:.7rem}.tm{font-size:.62rem}}
</style></head><body>
<div id="toasts"></div>
<div id="app"><div class="center"><div class="spin"></div><p>लोड हो रहा है…</p></div></div>
<input type="file" id="fi" accept="image/*" hidden>
<div id="pop"><div><h2>⚠️ ज़रूरी सूचना</h2>
<p>कृपया <b>सेल्फी या कोई भी निजी फोटो अपलोड न करें</b>।<br>केवल खाने की <b>डिश (थाली / पकवान)</b> की साफ़ फोटो ही अपलोड करें।</p>
<p class="mu" id="cd"></p><button onclick="goPick()">✅ समझ गया — फोटो चुनें</button><div id="bar"></div></div></div>
<div id="up"></div>
<div id="sa" class="ov"><div class="sab"><div class="big">🔔</div><h2 id="sat"></h2><p id="sap"></p>
<button id="sab1">📷 अभी फोटो जोड़ें</button><button class="ghost lt" onclick="closeSA()">बाद में</button></div></div>
<div id="fl" class="ov"><img id="flimg" alt=""><h2 id="fltx"></h2></div>
<div id="zoom" class="ov" onclick="closeZoom()"><button class="x" onclick="closeZoom()">✕</button><img id="zimg" alt=""></div>
<script>window.CFG=__CFG__;</script>
<script>
const CFG=window.CFG,$=id=>document.getElementById(id),app=$("app");
const LBL={breakfast:"नाश्ता",lunch:"दोपहर का खाना",snack:"शाम का नाश्ता",dinner:"रात का खाना"};
const ICO={breakfast:"🥣",lunch:"🍛",snack:"🍪",dinner:"🍽️"};
const ERR={LOCATION:"🚫 यह लोकेशन मान्य नहीं है, फोटो सेव नहीं हुई",TIME:"⏰ अपलोड का समय समाप्त हो चुका है",MAX:"❌ इस भोजन की अधिकतम फोटो पूरी हो चुकी हैं",
 EXPIRED:"❌ 24 घंटे से ज़्यादा हो गए, बदलाव नहीं हो सकता",TOOBIG:"❌ फोटो बहुत बड़ी है",NOTIMG:"❌ सिर्फ फोटो अपलोड करें",CLOSED:"⏰ अभी साइट बंद है",
 SESSION:"🔐 सेशन खत्म, पेज दोबारा खोलें",DENIED:"🔒 यह काम आपके लिए अनुमत नहीं है",FAIL:"❌ सेव नहीं हो सका, फिर कोशिश करें",DECRYPT:"⚠️ फोटो पढ़ी नहीं जा सकी",NOTFOUND:"⚠️ फोटो नहीं मिली",SESSION2:""};
const SVG_OK='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#2e7d32"/><circle cx="100" cy="100" r="78" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="4"/><path d="M56 104l30 30 60-68" fill="none" stroke="#fff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const SVG_NO='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#d32f2f"/><rect x="62" y="92" width="76" height="58" rx="10" fill="#fff"/><path d="M76 92V76a24 24 0 0148 0v16" fill="none" stroke="#fff" stroke-width="12"/><path d="M90 108l20 26M110 108l-20 26" stroke="#d32f2f" stroke-width="9" stroke-linecap="round"/></svg>';
const svgUri=s=>"data:image/svg+xml;utf8,"+encodeURIComponent(s);
const PIC_OK=CFG.granted||svgUri(SVG_OK),PIC_NO=CFG.denied||svgUri(SVG_NO);

/* ---------- ECDH(P-256) + AES-256-GCM ---------- */
const enc=s=>new TextEncoder().encode(s),dec=b=>new TextDecoder().decode(b);
const b64e=u=>{u=new Uint8Array(u);let s="";for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s)};
const b64d=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
let SPUB=null;
async function srvPub(){if(!SPUB){const j=await (await fetch("/api/pub",{cache:"no-store"})).json();
  SPUB=await crypto.subtle.importKey("raw",b64d(j.pub),{name:"ECDH",namedCurve:"P-256"},false,[])}return SPUB}
async function call(route,obj){
  const kp=await crypto.subtle.generateKey({name:"ECDH",namedCurve:"P-256"},true,["deriveBits"]);
  const bits=await crypto.subtle.deriveBits({name:"ECDH",public:await srvPub()},kp.privateKey,256);
  const hk=await crypto.subtle.importKey("raw",bits,"HKDF",false,["deriveKey"]);
  const key=await crypto.subtle.deriveKey({name:"HKDF",hash:"SHA-256",salt:new Uint8Array(0),info:enc("dietphoto-v1")},hk,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  const iv=crypto.getRandomValues(new Uint8Array(12));obj.ts=Math.floor(Date.now()/1000);
  const ct=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:enc(route)},key,enc(JSON.stringify(obj)));
  const epk=await crypto.subtle.exportKey("raw",kp.publicKey);
  const r=await fetch("/api/x/"+route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({e:b64e(epk),n:b64e(iv),c:b64e(ct)})});
  let j;try{j=await r.json()}catch(e){throw new Error("net")}
  if(!j.c)throw new Error(j.err||"bad");
  return JSON.parse(dec(await crypto.subtle.decrypt({name:"AES-GCM",iv:b64d(j.n),additionalData:enc("r:"+route)},key,b64d(j.c))));
}

/* ---------- state / helpers ---------- */
let S={tok:"",tn:"",role:"none",win:[],gal:[],lat:0,lng:0,tab:"today",hist:null,open:new Set(),al:new Set()},act=null,busy=false,timers=[];
const mm=()=>{const p=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",hour12:false}).formatToParts(new Date());return(+p.find(x=>x.type=="hour").value%24)*60+ +p.find(x=>x.type=="minute").value};
const istTime=()=>new Date().toLocaleTimeString("hi-IN",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit"});
const fmt=m=>{const h=Math.floor(m/60),a=h>=12?"PM":"AM";return(h%12||12)+":"+String(m%60).padStart(2,"0")+" "+a};
const inWin=(m,x)=>m>=x.o&&m<x.c;
function dev(){let d=localStorage.getItem("dev");if(!d){d=crypto.randomUUID();localStorage.setItem("dev",d)}return d}
function greet(m){return m<720?"🌅 सुप्रभात":m<1020?"☀️ शुभ दोपहर":m<1260?"🌇 शुभ संध्या":"🌙 शुभ रात्रि"}
function toast(msg,cls){const b=$("toasts"),d=document.createElement("div");d.className="alert "+(cls||"");d.textContent=msg;b.prepend(d);setTimeout(()=>d.remove(),6500)}
const helloWorld=()=>app.innerHTML='<div class="center"><div class="hello">Hello World</div></div>';
const show404=()=>{timers.forEach(clearInterval);app.innerHTML='<div class="center"><div class="e404">404</div><div class="e404t">यह पेज उपलब्ध नहीं है</div><p class="mu">कृपया रिफ्रेश न करें।</p></div>'};
const showBlock=()=>{timers.forEach(clearInterval);document.body.style.background="#2a0808";
  app.innerHTML='<div class="center"><div class="e404">404</div><div class="e404t">यह पेज उपलब्ध नहीं है</div></div>'};
const showErr=t=>app.innerHTML='<div class="center"><h2>⚠️ '+t+'</h2><p class="mu">थोड़ी देर बाद फिर कोशिश करें।</p></div>';
function refreshBlocked(){try{let r=JSON.parse(localStorage.getItem("rc")||"null");
  if(!r||Date.now()>r.exp){const m=mm(),w=m<450?450-m:1440-m+450;r={n:0,exp:Date.now()+w*60000}}
  r.n++;localStorage.setItem("rc",JSON.stringify(r));return r.n>10}catch(e){return false}}
const getPos=()=>new Promise((res,rej)=>navigator.geolocation?navigator.geolocation.getCurrentPosition(res,rej,{enableHighAccuracy:true,timeout:15000}):rej());

/* ---------- login ---------- */
function flash(ok,msg,ms){return new Promise(r=>{const o=$("fl");o.className="ov"+(ok?"":" no");$("flimg").src=ok?PIC_OK:PIC_NO;$("fltx").textContent=msg;o.style.display="flex";setTimeout(()=>{o.style.display="none";r()},ms)})}
function showLogin(){app.innerHTML=`<div class="auth">
 <section class="brand">
  <div class="logo">🥗</div>
  <h1>दैनिक आहार <span>फोटो</span></h1>
  <p class="tag">Daily Diet Tracking Platform</p>
  <p class="desc">स्वस्थ आदतें रोज़ के छोटे-छोटे कदमों से बनती हैं। यह प्लेटफ़ॉर्म आपकी टीम के रोज़ के भोजन का साफ़ और व्यवस्थित रिकॉर्ड रखने में मदद करता है — नाश्ते से लेकर रात के खाने तक। समय पर रिमाइंडर, आसान अपलोड और पिछले दिनों की हिस्ट्री, सब कुछ एक ही जगह।</p>
  <ul class="feat">
   <li>🍽️ <span>चार भोजन की ट्रैकिंग — नाश्ता, दोपहर, शाम और रात</span></li>
   <li>🔔 <span>हर भोजन के समय पर रिमाइंडर और लाइव टाइमर</span></li>
   <li>🗂️ <span>पिछले दिनों की हिस्ट्री और दैनिक प्रगति एक नज़र में</span></li>
   <li>📱 <span>मोबाइल और कंप्यूटर, दोनों पर आसान और तेज़ इस्तेमाल</span></li>
  </ul>
  <div class="kpis"><div><b>4</b><span>भोजन / दिन</span></div><div><b>Live</b><span>टाइमर</span></div><div><b>30</b><span>दिन हिस्ट्री</span></div></div>
 </section>
 <section class="panel"><div class="lg">
  <div class="lo">Login</div><h2>स्वागत है 👋</h2>
  <p class="mu" style="margin:0">आगे बढ़ने के लिए अपना एक्सेस कोड दर्ज करें।</p>
  <label for="cin">एक्सेस कोड</label>
  <input class="code" id="cin" type="password" autocomplete="off" placeholder="••••••" onkeydown="if(event.key==='Enter')doLogin()">
  <button onclick="doLogin()">🔐 लॉगिन करें</button>
  <p class="note">कोड गोपनीय है — कृपया इसे किसी के साथ साझा न करें।</p>
  <div class="secure"><span>🔒 सुरक्षित</span><span>⚡ तेज़</span></div>
 </div></section></div>`;$("cin").focus()}
async function tryCode(code){
  try{const r=await call("login",{tok:S.tok,code});
    if(r.ok){S.tok=r.tok;S.role=r.role;sessionStorage.setItem("tk",r.tok);return true}
    if(r.err==="LOCKED"||r.locked){showBlock();return "blocked"}
    await flash(false,"❌ लॉगिन नहीं हो सका",2500);return false}
  catch(e){await flash(false,"❌ सर्वर से जवाब नहीं मिला",2000);return false}}
async function doLogin(){const v=$("cin").value.trim();if(!v)return;const ok=await tryCode(v);
  if(ok===true){await flash(true,"✅ लॉगिन सफल",1500);enter()}else if(ok===false){$("cin").value="";$("cin").focus()}}
function logout(){S.tok=S.tn;S.role="none";sessionStorage.removeItem("tk");timers.forEach(clearInterval);S.gal=[];S.hist=null;S.tab="today";
  IC.forEach(u=>URL.revokeObjectURL(u));IC.clear();showLogin()}

/* ---------- data / images: SAB DB se fetch hota hai ---------- */
/* Photo sirf DB me rehti hai. Browser me sirf is page ki memory (IC) me thumbnail blob rehta hai (reload/logout par khatam),
   localStorage/sessionStorage/cache me kabhi nahi. */
const IC=new Map();let q=[],run=0;
async function loadData(){const r=await call("data",{tok:S.tok});if(!r.ok)throw new Error(r.err);S.gal=r.gal;S.win=r.win;
  const ids=new Set(r.gal.map(g=>g.id));IC.forEach((u,k)=>{if(!ids.has(k)){URL.revokeObjectURL(u);IC.delete(k)}})}
function setImg(id,u){document.querySelectorAll('img[data-id="'+id+'"]').forEach(i=>{i.onload=()=>i.parentElement.classList.remove("sk");i.src=u})}
function badImg(id,err){console.error("img fail",id,err);document.querySelectorAll('img[data-id="'+id+'"]').forEach(i=>{const c=i.parentElement;c.classList.remove("sk");c.classList.add("bad");c.setAttribute("data-msg",ERR[err]||"⚠️ फोटो लोड नहीं हुई")})}
function pump(){while(run<4&&q.length){const id=q.shift();run++;
  call("img",{tok:S.tok,id}).then(r=>{if(!r.ok)return badImg(id,r.err);const u=URL.createObjectURL(new Blob([b64d(r.b)],{type:r.mime}));IC.set(id,u);setImg(id,u)})
   .catch(e=>{console.error('img',id,e);badImg(id,'FAIL')}).finally(()=>{run--;pump()})}}
function hydrate(){const need=new Set();document.querySelectorAll("img[data-id]").forEach(i=>{const id=i.dataset.id;IC.has(id)?setImg(id,IC.get(id)):need.add(id)});q=[...need];pump()}
async function zoom(id){try{toast("⏳ फोटो खुल रही है…");const r=await call("img",{tok:S.tok,id,full:1});if(!r.ok)return toast(ERR[r.err]||ERR.FAIL);
  const u=URL.createObjectURL(new Blob([b64d(r.b)],{type:r.mime})),z=$("zoom");z.dataset.u=u;$("zimg").src=u;z.style.display="flex"}catch(e){}}
function closeZoom(){const z=$("zoom");z.style.display="none";if(z.dataset.u){URL.revokeObjectURL(z.dataset.u);z.dataset.u=""}$("zimg").removeAttribute("src")}

/* ---------- screens ---------- */
const mine=k=>S.gal.filter(g=>g.meal===k);
const thumb=g=>`<img data-id="${g.id}" alt="" onclick="zoom('${g.id}')">`;
const ss=()=>{const p=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit",hour12:false}).formatToParts(new Date());const g=t=>+p.find(x=>x.type==t).value;return(g("hour")%24)*3600+g("minute")*60+g("second")};
const dur=s=>{const h=Math.floor(s/3600),mi=Math.floor(s%3600/60),se=s%60;return(h?h+" घंटे ":"")+mi+" मिनट "+String(se).padStart(2,"0")+" सेकंड"};
/* har section me live (chalta hua) timer: abhi band / chalu / khatam sab dikhata hai */
function tick(){const t=ss();document.querySelectorAll(".cd").forEach(e=>{const o=+e.dataset.o*60,c=+e.dataset.c*60,st=t<o?0:t<c?1:2;
  if(+e.dataset.st===0&&st===1)startAlert(e.dataset.m);
  if(st===0&&o-t<=300&&o-t>296)toast('⏰ '+LBL[e.dataset.m]+' का समय 5 मिनट में शुरू होगा','info');
  if(st!==+e.dataset.st&&!busy){render();return}
  e.className="cd s"+st+(st===1&&c-t<=300?" hot":"");
  e.textContent=st===1?"⏳ बाकी समय: "+dur(c-t):st===0?"⏰ शुरू होने में: "+dur(o-t):"🔒 समय समाप्त"})}
const dayLbl=d=>new Date(d+"T12:00:00").toLocaleDateString("hi-IN",{weekday:"short",day:"numeric",month:"short",year:"numeric"});
async function loadHist(){try{const r=await call("history",{tok:S.tok});if(r.ok){S.hist=r.days;if(S.open.size===0&&S.hist.length)S.open.add(S.hist[0].day)}else S.hist=S.hist||[]}catch(e){S.hist=S.hist||[]}}
async function go(t){S.tab=t;if(t==="history"){S.hist=null;render();await loadHist()}render();window.scrollTo(0,0)}
function tg(day){S.open.has(day)?S.open.delete(day):S.open.add(day);render()}
function histView(adm){
  if(S.hist===null)return `<h2 class="sh">🗂️ हिस्ट्री</h2><div class="mt">⏳ हिस्ट्री लोड हो रही है…</div>`;
  if(!S.hist.length)return `<h2 class="sh">🗂️ पिछले दिनों की हिस्ट्री</h2><div class="mt">अभी कोई पिछला रिकॉर्ड नहीं है</div>`;
  const tot=S.hist.reduce((a,d)=>a+d.items.length,0);
  const sum=`<div class="stats"><div class="stat"><b>${S.hist.length}</b><span>दिन का रिकॉर्ड</span></div><div class="stat"><b>${tot}</b><span>कुल फोटो</span></div></div>`;
  return `<h2 class="sh">🗂️ पिछले दिनों की हिस्ट्री</h2>`+sum+S.hist.map(d=>{
    const open=S.open.has(d.day),by={};d.items.forEach(i=>(by[i.meal]=by[i.meal]||[]).push(i));
    const chips=S.win.map(w=>{const c=(by[w.meal]||[]).length,ok=c>=w.min;return `<span class="chip ${ok?"ok":"bad"}">${ICO[w.meal]} ${c}/${w.max}${ok?" ✓":" !"}</span>`}).join("");
    const grid=open?S.win.map(w=>{const it=by[w.meal]||[];if(!it.length)return "";
      return `<div class="hm"><h4>${ICO[w.meal]} ${LBL[w.meal]} <small>${it.length}</small></h4><div class="grid3">`+
        it.map(p=>`<div class="cell sk">${thumb(p)}<span class="tm">${p.t}</span>${adm?`<div class="act"><button class="dl" onclick="del('${p.id}')">🗑 हटाएँ</button></div>`:""}</div>`).join("")+`</div></div>`}).join(""):"";
    return `<section class="card day"><div class="dh" onclick="tg('${d.day}')"><div class="dd"><b>${dayLbl(d.day)}</b><small>${d.items.length} फोटो</small></div><div class="chips">${chips}</div><span class="arr">${open?"▾":"▸"}</span></div>${grid}</section>`}).join("");
}
function todayView(adm,usr,m){
  let rem="",top="";
  if(adm){
    top=`<div class="stats"><div class="stat"><b>${S.gal.length}</b><span>कुल फोटो (आज)</span></div>`+
      S.win.map(x=>`<div class="stat"><b>${mine(x.meal).length}</b><span>${ICO[x.meal]} ${LBL[x.meal]}</span></div>`).join("")+`</div>
      <button class="ref" onclick="reload()">🔄 रिफ्रेश करें</button>`;
  }else if(usr){
    S.win.forEach(x=>{const c=mine(x.meal).length,n=LBL[x.meal];
      if(inWin(m,x)&&c<x.min)rem+=`<div class="alert">❗ ${n}: अभी अपलोड का समय है — कम से कम ${x.min} फोटो चाहिए (${c} हुई), ${x.c-m} मिनट बाकी।</div>`;
      else if(m>=x.c&&c<x.min)rem+=`<div class="alert">🚫 ${n}: समय निकल गया, ज़रूरी ${x.min} फोटो अपलोड नहीं हुईं।</div>`});
    const nx=S.win.find(x=>m<x.o);if(nx)rem+=`<div class="alert info">🔔 अगला रिमाइंडर: ${LBL[nx.meal]} — ${fmt(nx.o)} से ${fmt(nx.c)}${nx.o-m<=60?` (${nx.o-m} मिनट में शुरू)`:""}</div>`;
  }
  const cards=S.win.map(x=>{
    const ms=mine(x.meal),c=ms.length,open=inWin(m,x),full=c>=x.max,st=open?1:m<x.o?0:2;
    const cls=open?"":(m>=x.c&&c<x.min?"late":"lock"),pct=Math.min(100,Math.round(c/x.max*100));
    let cells=ms.map(p=>`<div class="cell sk">${thumb(p)}<span class="tm">${p.t}</span><div class="act"><button onclick="rep('${p.id}','${x.meal}')">🔄 बदलें</button><button class="dl" onclick="del('${p.id}')">🗑 हटाएँ</button></div></div>`).join("");
    if(usr)for(let i=c;i<x.max;i++)cells+=`<div class="cell empty ${open?"go":""}" ${open?`onclick="add('${x.meal}')"`:""}>＋</div>`;
    const body=cells?`<div class="grid3">${cells}</div>`:`<div class="mt">अभी कोई फोटो नहीं</div>`;
    const btn=usr?`<button ${(!open||full)?"disabled":""} onclick="add('${x.meal}')">${!open?"🔒 अपलोड बंद":full?"✅ सीमा पूरी":"📷 फोटो जोड़ें"}</button>`:"";
    return `<section class="card ${cls}"><div class="ch"><div class="ic">${ICO[x.meal]}</div><div class="ct"><h3>${LBL[x.meal]}</h3><small>⏰ ${fmt(x.o)} – ${fmt(x.c)} • ${x.min===x.max?`ठीक ${x.min}`:`${x.min}–${x.max}`} फोटो</small></div><div class="cnt">${c}/${x.max}</div></div>
     <div class="pbar"><i style="width:${pct}%"></i></div><span class="cd" data-m="${x.meal}" data-o="${x.o}" data-c="${x.c}" data-st="${st}"></span>${body}${btn}</section>`}).join("");
  return `${top}${rem}<h2 class="sh">${adm?"🖼️ आज की सभी फोटो":"📤 आज के अपलोड"}</h2><div class="meals">${cards}</div>`;
}
function closeSA(){$("sa").style.display="none"}
function startAlert(meal){
  if(S.role!=="user"||S.al.has(meal))return;const w=S.win.find(x=>x.meal===meal);
  if(!w||mine(meal).length>=w.max)return;S.al.add(meal);
  $("sat").textContent=ICO[meal]+" "+LBL[meal]+" का समय शुरू हो गया!";
  $("sap").textContent="अभी से "+fmt(w.c)+" तक कम से कम "+w.min+" फोटो अपलोड करें। सिर्फ खाने की फोटो डालें।";
  $("sab1").onclick=()=>{closeSA();add(meal)};
  $("sa").style.display="flex";
  try{navigator.vibrate&&navigator.vibrate([250,120,250])}catch(e){}
  try{if("Notification" in window&&Notification.permission==="granted")new Notification(LBL[meal]+" का समय शुरू हो गया",{body:"अब फोटो अपलोड करें"})}catch(e){}
}
function initAlert(){const m=mm();S.win.forEach(x=>{if(inWin(m,x)&&mine(x.meal).length<x.min)startAlert(x.meal)})}
function render(){
  if(busy)return;const m=mm();
  if(m<CFG.dayStart||m>CFG.dayEnd)return show404();
  if(!S.all&&!S.win.some(x=>inWin(m,x)))return show404();
  const adm=S.role==="admin",usr=S.role==="user";
  const tabs=`<nav class="tabs"><button class="${S.tab==="today"?"on":""}" onclick="go('today')"><i>🍽️</i><span>आज</span></button><button class="${S.tab==="history"?"on":""}" onclick="go('history')"><i>🗂️</i><span>हिस्ट्री</span></button></nav>`;
  app.innerHTML=`<div class="wrap"><header class="top"><div><div class="hi">${greet(m)}</div><div class="sub">🕒 ${istTime()} • 📍 लोकेशन सत्यापित ✅</div></div>
   <div class="rt"><span class="badge ${adm?"gold":""}">${adm?"👑 Admin":"👤 User"}</span><button class="ghost" onclick="logout()">बाहर</button></div></header>
   ${tabs}${S.tab==="history"?histView(adm):todayView(adm,usr,m)}</div>`;
  hydrate();tick();
}
async function reload(){try{await loadData();render();toast("✅ ताज़ा हो गया","ok")}catch(e){toast(ERR.FAIL)}}

/* ---------- popup ---------- */
let popT=null,cdT=null;
const POP_S=4;
function openPop(){const pop=$("pop"),bar=$("bar");let s=POP_S;pop.style.display="flex";bar.classList.remove("go");void bar.offsetWidth;bar.classList.add("go");
  const tick=()=>$("cd").textContent=`${s} सेकंड में फोटो चुनने की विंडो अपने-आप खुल जाएगी`;tick();clearInterval(cdT);clearTimeout(popT);
  cdT=setInterval(()=>{s--;if(s>0)tick()},1000);popT=setTimeout(goPick,POP_S*1000)}
function closePop(){$("pop").style.display="none";clearInterval(cdT);clearTimeout(popT)}
function goPick(){closePop();const f=$("fi");f.multiple=act&&act.type==="add";f.value="";f.click()}
const add=k=>{act={type:"add",meal:k};openPop()};
const rep=(id,k)=>{act={type:"replace",id,meal:k};openPop()};
async function del(id){if(!confirm("क्या आप यह फोटो हटाना चाहते हैं?"))return;
  let ok=false,er="EXPIRED";try{const r=await call("delete",{tok:S.tok,id});ok=r.ok;if(!ok)er=r.err||"EXPIRED"}catch(e){er="FAIL"}
  if(ok){const u=IC.get(id);if(u){URL.revokeObjectURL(u);IC.delete(id)}}
  await loadData();if(S.tab==="history")await loadHist();render();ok?toast("🗑 फोटो हटा दी गई","ok"):toast(ERR[er]||ERR.FAIL)}

/* ---------- upload: browser me chhoti JPEG -> server -> DB (encrypted) ---------- */
async function shrink(file,max,qlt){const bmp=await createImageBitmap(file);const sc=Math.min(1,max/Math.max(bmp.width,bmp.height));
  const c=document.createElement("canvas");c.width=Math.round(bmp.width*sc);c.height=Math.round(bmp.height*sc);c.getContext("2d").drawImage(bmp,0,0,c.width,c.height);
  return new Promise(r=>c.toBlob(r,"image/jpeg",qlt))}
$("fi").addEventListener("change",async e=>{
  let files=[...e.target.files];const a=act;act=null;if(!files.length||!a||S.role==="none")return;
  const meal=S.win.find(x=>x.meal===a.meal),m=mm(),isRep=a.type==="replace";
  if(!isRep){
    if(S.role!=="user")return;
    if(!inWin(m,meal))return toast("⏰ इस समय अपलोड बंद है");
    const left=meal.max-mine(meal.meal).length;if(left<=0)return toast(`❌ ${LBL[meal.meal]} के लिए अधिकतम ${meal.max} फोटो ही हो सकती हैं`);
    if(files.length>left){toast(`⚠️ ${LBL[meal.meal]} में केवल ${left} फोटो और जोड़ सकते हैं`);files=files.slice(0,left)}
  }else files=files.slice(0,1);
  busy=true;const up=$("up");up.style.display="block";
  const urls=files.map(f=>URL.createObjectURL(f)),pv='<div class="pv">'+urls.map(u=>`<img src="${u}" alt="">`).join("")+"</div>";
  const msgs=[];let ok=0;
  for(let i=0;i<files.length;i++){const f=files[i];
    up.innerHTML=`<div>⏳ सेव हो रही है… ${i+1}/${files.length}</div><div class="pg"><i style="width:${Math.round(i/files.length*100+8)}%"></i></div>`+pv;
    if(!f.type.startsWith("image/")){msgs.push("❌ सिर्फ फोटो अपलोड करें: "+f.name);continue}
    try{let full=await shrink(f,1280,.72);if(full.size>1.2e6)full=await shrink(f,1024,.5);const th=await shrink(f,320,.6);
      const body={tok:S.tok,lat:S.lat,lng:S.lng,img:b64e(await full.arrayBuffer()),th:b64e(await th.arrayBuffer())};
      if(isRep)body.id=a.id;else body.meal=meal.meal;
      const r=await call(isRep?"replace":"upload",body);
      if(r.ok){ok++;if(isRep){const u=IC.get(a.id);if(u){URL.revokeObjectURL(u);IC.delete(a.id)}}}
      else msgs.push((ERR[r.err]||ERR.FAIL)+"")}catch(x){msgs.push("❌ सेव नहीं हो सकी: "+f.name)}}
  up.style.display="none";urls.forEach(u=>URL.revokeObjectURL(u));busy=false;
  try{await loadData()}catch(e){}render();msgs.forEach(t=>toast(t));if(ok)toast(isRep?"✅ फोटो बदल दी गई":`✅ ${ok} फोटो सेव हो गई`,"ok")});

/* ---------- start ---------- */
async function enter(){try{await loadData()}catch(e){return e.message==="CLOSED"?show404():showErr("डेटा लोड नहीं हुआ")}render();initAlert();
  timers.forEach(clearInterval);timers=[setInterval(tick,1000),setInterval(render,30000),setInterval(async()=>{if(!busy&&S.role!=="none"){try{await loadData();render()}catch(e){if(e.message==="CLOSED")show404()}}},60000)]}
(async function init(){
  if(refreshBlocked())return helloWorld();
  const m=mm();if(m<CFG.dayStart||m>CFG.dayEnd)return show404();
  let pos;try{pos=(await getPos()).coords}catch(e){return show404()}
  S.lat=pos.latitude;S.lng=pos.longitude;
  let r;try{r=await call("access",{lat:S.lat,lng:S.lng,dev:dev(),tok0:sessionStorage.getItem("tk")||""})}
  catch(e){return e.message==="db"?showErr("सर्वर से कनेक्ट नहीं हो पा रहा"):show404()}
  if(r.closed)return r.blocked?showBlock():show404();
  S.tok=r.tok;S.tn=r.tn;S.role=r.role;S.all=r.all;
  S.role==="none"?showLogin():enter();
})();
</script></body></html>
"""
