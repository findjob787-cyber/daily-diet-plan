# """
# दैनिक आहार फोटो  —  single-file FastAPI app (Vercel ready)   ·   v4

# v4 me kya naya hai:
#  • Har bhojan (section) me kam se kam 3 aur zyada se zyada 5 photo.
#    Photo device se chunne par turant save NAHI hoti — pehle preview tray me aati hai, live count dikhta hai
#    (kitni chuni / kitni zaroori / kitni aur ja sakti hain). Total 3 se kam ho to submit par error, 5 se zyada kabhi nahi.
#  • Window khatam hone ke baad 30 min "grace" (khoon jaisa laal + 😡): sirf 1 late photo, kaaran zaroori
#    (Hindi ya English, kam se kam 20 shabd, live count; server bhi validate karta hai).
#  • User side: har bhojan se 10 min pehle site khulti hai, grace (30 min) ke baad 404. Admin 24×7.
#  • User sirf Areraj SHAHAR se (district ke dusre shahar/gaon se nahi). Admin sirf Mohali (Punjab) se.
#  • Timer rang: shuru → hara, 30 min baad → peela, aakhri 10 min → laal, grace → gehra khooni laal.
#  • Admin: har photo par tippani (user ko dikhti hai), dashboard, samay par alert (popup + awaaz + notification).
#  • Login 30 din tak yaad rehta hai, uske baad dobara code.
#  • 3 galat code → 30 min lock (IP + device + browser-fingerprint — dusre browser se bhi lock rehta hai).
#  • Poori site ya to Hindi ya English (button se); browser ka auto-translate band (aadha-adhura page nahi banega).
#  • Har baar 52 me se ek random swagat sandesh.
#  • Client ko koi sensitive jaankari nahi jaati (location naam, code, schedule login se pehle, server error) .

# Saari settings neeche SETTINGS me hardcoded hain (env se kuch nahi liya jaata).
# """
# import os, re, json, time, base64, hmac, hashlib, threading, uuid
# import urllib.request, urllib.parse
# from datetime import datetime, timezone, timedelta
# from math import radians, sin, cos, asin, sqrt

# from pymongo import MongoClient, ASCENDING, DESCENDING
# from pymongo.errors import CollectionInvalid
# from bson.binary import Binary
# from fastapi import FastAPI, Request
# from fastapi.responses import HTMLResponse, JSONResponse
# from starlette.concurrency import run_in_threadpool
# from starlette.exceptions import HTTPException as StarletteHTTPException
# from cryptography.exceptions import InvalidTag
# from cryptography.hazmat.primitives import hashes, serialization
# from cryptography.hazmat.primitives.asymmetric import ec
# from cryptography.hazmat.primitives.ciphers.aead import AESGCM
# from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# # ============================================================ SETTINGS
# # Photos SIRF MongoDB me save hoti hain (encrypted). Browser me kuch save nahi hota.
# MONGO_URL = "mongodb+srv://findjob362_db_user:T5tBHIA8QAqWNdHE@cluster0.nekxocc.mongodb.net/"
# DB_NAME = "daily-diet-plan"
# COL_UPLOADS = "uploads"
# COL_LOGIN = "login_attempts"

# USER_CODE = "RP@#123"       # user (photo upload)
# ADMIN_CODE = "PR@#321"      # admin (sab dekhe, tippani, delete)  — code badloge to purane login apne-aap khatam
# APP_SECRET = "diet-photo::rohit@9211#$::secret-key"   # isi se encryption keys bante hain (badlogey to purani photos nahi khulengi)

# GRANTED_IMG = ""            # login safal par dikhne wali image URL (khali = default)
# DENIED_IMG = ""
# DEBUG = False               # True = server error text response me (sirf debugging)

# # Location naam DB me 'loc' field me jaata hai — purani photos isi naam se hain, ise MAT badlo.
# USER_LOC, ADMIN_LOC = "Areraj", "Punjab"
# ROLE_LOC = {"user": USER_LOC, "admin": ADMIN_LOC}

# # ---- User zone: sirf Areraj shahar (Purbi Champaran, Bihar)
# AREARAJ_CENTER = (26.5503, 84.6801)   # Areraj town centre
# AREARAJ_RADIUS_KM = 10.0               # shahar ki seema (isse bahar = 404)
# AREARAJ_CORE_KM = 5   



#               # is core ke andar naam-check ki zaroorat nahi
# AREARAJ_STATE = "bihar"
# AREARAJ_DISTRICTS = ("champaran", "motihari")
# AREARAJ_NAMES = ("areraj", "अरेराज")  # geocoder ka shahar/gaon naam isme se ho (core ke bahar)

# # ---- Admin zone: Mohali district (Punjab) — admin 24×7
# ADMIN_CENTER = (30.7046, 76.7179)
# ADMIN_RADIUS_KM = 25                  # sirf tab jab geocoder jawab na de
# ADMIN_STATE = "punjab"
# ADMIN_DISTRICTS = ("mohali", "sahibzada ajit singh", "sas nagar", "ajitgarh")

# # ---- Bhojan ka samay (IST, 24 ghante)
# MEALS = [("breakfast", "07:30", "09:00"), ("lunch", "10:00", "12:00"),
#          ("snack", "16:00", "18:00"), ("dinner", "20:00", "22:00")]
# PHOTO_MIN, PHOTO_MAX = 3, 5     # har section me
# PRE_OPEN_MIN = 10               # samay se 10 min pehle site live
# GRACE_MIN = 30                  # samay ke baad 30 min extra (sirf 1 late photo + kaaran)
# LATE_MAX = 1
# REASON_MIN_WORDS = 20
# REASON_MAX_CHARS = 1200
# COMMENT_MAX_CHARS = 300
# COMMENTS_PER_PHOTO = 20

# # ---- Security
# MAX_FAILS, LOCK_MIN = 10, 30           # 3 galat code -> 30 min lock (red 404), har browser par
# RELOAD_MAX, RELOAD_WIN_MIN = 50, 100   # 20 min me 13 se zyada reload -> "refresh mat karo" 404 (20 min tak)
# LOGIN_TTL = 30 * 86400                # login 30 din yaad
# SESSION_TTL = 2 * 3600                # andar ka session token (har 10 min location dobara check hoti hai)
# MAX_IMG_BYTES = 700_000               # ek photo (browser khud chhota karta hai) — Vercel body limit 4.5MB
# MAX_THUMB_BYTES = 120_000
# # =====================================================================

# app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# print("APP VERSION v4: 3-5 photos, staged submit, grace+reason, comments, i18n")
# IST = timezone(timedelta(hours=5, minutes=30))
# b64e = lambda b: base64.b64encode(b).decode()
# b64d = lambda s: base64.b64decode(s)


# def ist_min():
#     n = datetime.now(IST)
#     return n.hour * 60 + n.minute


# def now_ms():
#     return int(time.time() * 1000)


# def today():
#     return datetime.now(IST).date()


# # ------------------------------------------------------------------ keys
# def _hk(info: bytes, n=32) -> bytes:
#     return HKDF(hashes.SHA256(), n, None, info).derive(APP_SECRET.encode())


# _P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
# DATA_KEY = _hk(b"data-at-rest")
# SIGN_KEY = _hk(b"token-sign")
# SRV_PRIV = ec.derive_private_key(int.from_bytes(_hk(b"ecdh-p256", 48), "big") % (_P256_N - 1) + 1, ec.SECP256R1())
# SRV_PUB = b64e(SRV_PRIV.public_key().public_bytes(serialization.Encoding.X962,
#                                                   serialization.PublicFormat.UncompressedPoint))

# LEGACY_SECRETS = ("change-me::rohit@9211#$", "change-me-please")   # purani photos padhne ke liye
# LEGACY_KEYS = [HKDF(hashes.SHA256(), 32, None, b"data-at-rest").derive(x.encode()) for x in LEGACY_SECRETS]


# def link_key(epk_b64: str) -> bytes:
#     peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64d(epk_b64))
#     return HKDF(hashes.SHA256(), 32, None, b"dietphoto-v1").derive(SRV_PRIV.exchange(ec.ECDH(), peer))


# def seal(data: bytes, aad: bytes) -> bytes:
#     n = os.urandom(12)
#     return n + AESGCM(DATA_KEY).encrypt(n, data, aad)


# def unseal(blob, aad: bytes) -> bytes:
#     blob = bytes(blob)
#     for k in [DATA_KEY] + LEGACY_KEYS:
#         try:
#             return AESGCM(k).decrypt(blob[:12], blob[12:], aad)
#         except InvalidTag:
#             continue
#     raise InvalidTag()


# def open_txt(blob, aad: str) -> str:
#     try:
#         return unseal(blob, aad.encode()).decode()
#     except Exception:
#         return ""


# def hkey(kind: str, v: str) -> str:
#     return hmac.new(SIGN_KEY, (kind + ":" + v).encode(), hashlib.sha256).hexdigest()[:32]


# def code_ok(a: str, b: str) -> bool:
#     return hmac.compare_digest(hashlib.sha256(a.encode()).digest(), hashlib.sha256(b.encode()).digest())


# ROLE_VER = {"user": hkey("cv", USER_CODE)[:10], "admin": hkey("cv", ADMIN_CODE)[:10]}


# # ------------------------------------------------------------------ token
# def tok_make(p: dict, ttl: int) -> str:
#     p = {**p, "exp": int(time.time()) + ttl}
#     raw = b64e(json.dumps(p, separators=(",", ":")).encode())
#     return raw + "." + hmac.new(SIGN_KEY, raw.encode(), hashlib.sha256).hexdigest()


# def tok_read(t):
#     try:
#         raw, sig = str(t).split(".")
#         if not hmac.compare_digest(sig, hmac.new(SIGN_KEY, raw.encode(), hashlib.sha256).hexdigest()):
#             return None
#         p = json.loads(b64d(raw))
#         return p if p["exp"] > time.time() else None
#     except Exception:
#         return None


# class ApiErr(Exception):
#     pass


# class DbDown(Exception):
#     pass


# RANK = {"none": 0, "user": 1, "admin": 2}


# def need(d, role):
#     p = tok_read(d.get("tok", ""))
#     if not p or p.get("k") != "s":
#         raise ApiErr("SESSION")
#     r = p.get("role", "none")
#     if r not in RANK:
#         raise ApiErr("SESSION")
#     if r != "none" and (p.get("loc") != ROLE_LOC.get(r) or p.get("cv") != ROLE_VER.get(r)):
#         raise ApiErr("SESSION")
#     if RANK[r] < RANK[role]:
#         raise ApiErr("DENIED")
#     return p


# # ------------------------------------------------------------------ meals / time
# def _m(s):
#     h, m = s.split(":")
#     return int(h) * 60 + int(m)


# WIN = [dict(meal=n, o=_m(a), c=_m(b), min=PHOTO_MIN, max=PHOTO_MAX, pre=PRE_OPEN_MIN, grace=GRACE_MIN,
#             late=LATE_MAX, words=REASON_MIN_WORDS) for n, a, b in MEALS]
# WIN_BY = {w["meal"]: w for w in WIN}


# def phase(m, w):
#     if w["o"] - w["pre"] <= m < w["o"]:
#         return "pre"
#     if w["o"] <= m < w["c"]:
#         return "live"
#     if w["c"] <= m < w["c"] + w["grace"]:
#         return "grace"
#     return "off"


# def is_open(p):
#     if p.get("all"):
#         return True                                   # admin zone: 24×7
#     m = ist_min()
#     return any(phase(m, w) != "off" for w in WIN)     # user zone: 10 min pehle se grace khatam tak


# # ------------------------------------------------------------------ location
# def hav(la1, lo1, la2, lo2):
#     a = sin(radians(la2 - la1) / 2) ** 2 + cos(radians(la1)) * cos(radians(la2)) * sin(radians(lo2 - lo1) / 2) ** 2
#     return 6371 * 2 * asin(sqrt(a))


# _GEO = {}


# def geo(lat, lng):
#     k = (round(lat, 3), round(lng, 3))
#     hit = _GEO.get(k)
#     if hit and time.time() - hit[0] < 6 * 3600:
#         return hit[1]
#     q = urllib.parse.urlencode({"format": "jsonv2", "lat": lat, "lon": lng, "zoom": 16,
#                                 "addressdetails": 1, "accept-language": "en"})
#     rq = urllib.request.Request("https://nominatim.openstreetmap.org/reverse?" + q,
#                                 headers={"User-Agent": "diet-photo-app/4.0"})
#     with urllib.request.urlopen(rq, timeout=6) as r:
#         a = json.loads(r.read()).get("address", {})
#     j = lambda keys: " ".join(str(a.get(x, "")) for x in keys).lower().strip()
#     out = {"cc": str(a.get("country_code", "")).lower(), "state": str(a.get("state", "")).lower(),
#            "district": j(("state_district", "county", "district", "city_district")),
#            "place": j(("city", "town", "village", "municipality", "suburb", "hamlet", "neighbourhood"))}
#     if len(_GEO) > 2000:
#         _GEO.clear()
#     _GEO[k] = (time.time(), out)
#     return out


# USER_ZONE = {"name": USER_LOC, "all": False}
# ADMIN_ZONE = {"name": ADMIN_LOC, "all": True}


# def match_zone(lat, lng):
#     if not (-90 <= lat <= 90 and -180 <= lng <= 180):
#         return None
#     du = hav(AREARAJ_CENTER[0], AREARAJ_CENTER[1], lat, lng)
#     da = hav(ADMIN_CENTER[0], ADMIN_CENTER[1], lat, lng)
#     if du > AREARAJ_RADIUS_KM and da > 80:
#         return None                                    # dono zone se door: geocoder ki zaroorat hi nahi
#     try:
#         g = geo(lat, lng)
#     except Exception as e:
#         print("geocode failed, circle fallback:", repr(e))
#         g = None
#     if du <= AREARAJ_RADIUS_KM:                        # ---- user: sirf Areraj shahar
#         if g is None:
#             return USER_ZONE
#         if g["cc"] == "in" and g["state"] == AREARAJ_STATE and any(w in g["district"] for w in AREARAJ_DISTRICTS):
#             if du <= AREARAJ_CORE_KM or not g["place"] or any(n in g["place"] for n in AREARAJ_NAMES):
#                 return USER_ZONE
#         return None                                    # same district, alag shahar/gaon -> band
#     if g is None:                                      # ---- admin
#         return ADMIN_ZONE if da <= ADMIN_RADIUS_KM else None
#     if g["cc"] == "in" and g["state"] == ADMIN_STATE and any(w in g["district"] for w in ADMIN_DISTRICTS):
#         return ADMIN_ZONE
#     return None


# def scope(p):
#     """Admin (Punjab se) user-zone (Areraj) ki saari photos dekhta hai."""
#     return USER_LOC if p["role"] == "admin" else p["loc"]


# def client_ip(req):
#     ip = req.headers.get("x-real-ip") or req.headers.get("x-forwarded-for", "").split(",")[0]
#     if not ip and req.client:
#         ip = req.client.host
#     return (ip or "x").strip()


# # ------------------------------------------------------------------ reason / text validation
# _LETTER = re.compile(r"[A-Za-zऀ-ॿ]")
# _NOTWORD = re.compile(r"[^a-z0-9ऀ-ॿ]")
# _CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


# def clean_txt(t, limit):
#     t = _CTRL.sub("", str(t or ""))
#     return " ".join(t.split())[:limit * 2]


# def reason_check(t):
#     """None = theek, warna error code. Client par bhi yahi niyam (live count)."""
#     t = clean_txt(t, REASON_MAX_CHARS)
#     if len(t) > REASON_MAX_CHARS:
#         return "RLONG"
#     ws = [w for w in t.split() if _LETTER.search(w)]
#     if len(ws) < REASON_MIN_WORDS:
#         return "RSHORT"
#     lw = [_NOTWORD.sub("", w.lower()) for w in ws]
#     cnt = {}
#     for w in lw:
#         cnt[w] = cnt.get(w, 0) + 1
#     if len(cnt) < max(8, REASON_MIN_WORDS // 2) or max(cnt.values()) > max(4, len(lw) * 0.3):
#         return "RSPAM"
#     bad = sum(1 for w in lw if (re.fullmatch(r"[a-z]+", w) and len(w) >= 5 and not re.search(r"[aeiouy]", w))
#               or len(w) > 25)
#     if bad and bad > len(lw) * 0.2:
#         return "RSPAM"
#     return None


# # ------------------------------------------------------------------ storage (MongoDB)
# PROJ = {"meal": 1, "at": 1, "day": 1, "late": 1, "reason": 1, "comments": 1}


# class Mongo:
#     def __init__(self, url):
#         self.cl = MongoClient(url, serverSelectionTimeoutMS=8000, tz_aware=True)
#         self.db = self.cl[DB_NAME]

#     def init(self):
#         self.cl.admin.command("ping")
#         have = set(self.db.list_collection_names())
#         for name in (COL_UPLOADS, COL_LOGIN):
#             if name not in have:
#                 try:
#                     self.db.create_collection(name)
#                 except CollectionInvalid:
#                     pass
#         self.up, self.lg = self.db[COL_UPLOADS], self.db[COL_LOGIN]
#         self.up.create_index([("loc", ASCENDING), ("day", ASCENDING), ("meal", ASCENDING)])
#         self.up.create_index([("at", DESCENDING)])
#         self.lg.create_index([("k", ASCENDING), ("at", ASCENDING)])
#         self.lg.create_index("at", expireAfterSeconds=86400)

#     @staticmethod
#     def _now():
#         return datetime.now(timezone.utc)

#     # ---- login lock (IP + device + fingerprint, sab browser par)
#     def locked(self, keys):
#         return self.lg.find_one({"k": {"$in": keys}, "until": {"$gt": self._now()}}) is not None

#     def add_fail(self, keys):
#         now = self._now()
#         self.lg.insert_many([{"k": k, "at": now, "f": 1} for k in keys])
#         cut = now - timedelta(minutes=LOCK_MIN)
#         n = max(self.lg.count_documents({"k": k, "f": 1, "at": {"$gt": cut}}) for k in keys)
#         if n >= MAX_FAILS:
#             until = now + timedelta(minutes=LOCK_MIN)
#             self.lg.insert_many([{"k": k, "at": now, "until": until} for k in keys])
#         return n

#     def clear_fails(self, keys):
#         self.lg.delete_many({"k": {"$in": keys}, "f": 1})

#     # ---- uploads
#     def counts(self, loc, meal, day):
#         q = {"loc": loc, "meal": meal, "day": str(day)}
#         return self.up.count_documents(q), self.up.count_documents({**q, "late": True})

#     def insert_many(self, docs):
#         r = self.up.insert_many(docs, ordered=True)
#         if not r.acknowledged or len(r.inserted_ids) != len(docs):
#             raise ApiErr("FAIL")

#     def listing(self, loc, day):
#         return list(self.up.find({"loc": loc, "day": str(day), "img": {"$exists": True}}, PROJ)
#                     .sort("at", ASCENDING).limit(300))

#     def history(self, loc, since_day):
#         return list(self.up.find({"loc": loc, "day": {"$gte": str(since_day)}, "img": {"$exists": True}}, PROJ)
#                     .sort("at", DESCENDING).limit(1000))

#     def get(self, iid, loc, full):
#         f = "img" if full else "thumb"
#         d = self.up.find_one({"_id": iid, "loc": loc}, {f: 1})
#         return bytes(d[f]) if d and d.get(f) is not None else None

#     def meta(self, iid, loc):
#         return self.up.find_one({"_id": iid, "loc": loc}, {"meal": 1, "day": 1, "late": 1})

#     def delete(self, iid, loc):
#         return self.up.delete_one({"_id": iid, "loc": loc}).deleted_count == 1

#     def replace(self, iid, loc, img, th):
#         return self.up.update_one({"_id": iid, "loc": loc},
#                                   {"$set": {"img": Binary(img), "thumb": Binary(th), "mime": "image/jpeg"}}
#                                   ).matched_count == 1

#     def add_comment(self, iid, loc, c):
#         return self.up.update_one({"_id": iid, "loc": loc},
#                                   {"$push": {"comments": {"$each": [c], "$slice": -COMMENTS_PER_PHOTO}}}
#                                   ).matched_count == 1

#     def del_comment(self, iid, loc, cid):
#         return self.up.update_one({"_id": iid, "loc": loc}, {"$pull": {"comments": {"id": cid}}}).modified_count == 1


# _store = None
# _lock = threading.Lock()
# _down = 0


# def store():
#     global _store, _down
#     with _lock:
#         if _store is None:
#             if time.time() < _down:
#                 raise DbDown()
#             try:
#                 st = Mongo(MONGO_URL)
#                 st.init()
#                 _store = st
#                 print("Storage: MongoDB ->", DB_NAME)
#             except Exception as e:
#                 print("MongoDB init failed:", repr(e))
#                 _down = time.time() + 20
#                 raise DbDown()
#     return _store


# def hm(at):
#     return at.astimezone(IST).strftime("%H:%M")


# def item(d):
#     iid = str(d["_id"])
#     out = {"id": iid, "meal": d.get("meal"), "t": hm(d["at"]), "day": d.get("day"), "late": bool(d.get("late"))}
#     if d.get("reason") is not None:
#         out["reason"] = open_txt(d["reason"], iid + ":r")
#     out["cm"] = [{"id": c.get("id"), "x": open_txt(c.get("x", b""), iid + ":c:" + str(c.get("id"))), "t": hm(c["at"])}
#                  for c in (d.get("comments") or []) if c.get("at")]
#     return out


# # ------------------------------------------------------------------ handlers
# def _keys(req, dev, fp):
#     return [hkey("ip", client_ip(req)), dev, fp]


# def _sess(p):
#     return {"k": "s", "loc": p["loc"], "all": p["all"], "dev": p["dev"], "fp": p["fp"]}


# def h_access(d, req):
#     lat, lng = float(d["lat"]), float(d["lng"])
#     dk = hkey("dev", str(d.get("dev", ""))[:64])
#     fk = hkey("fp", str(d.get("fp", ""))[:200])
#     st = store()
#     if st.locked(_keys(req, dk, fk)):
#         return {"closed": True, "blocked": True, "ts": now_ms()}
#     z = match_zone(lat, lng)
#     if not z:
#         return {"closed": True, "ts": now_ms()}
#     p = {"loc": z["name"], "all": z["all"], "dev": dk, "fp": fk}
#     if not is_open(p):
#         return {"closed": True, "ts": now_ms()}
#     role, cv = "none", ""
#     lt = tok_read(d.get("ltok") or "")
#     if (lt and lt.get("k") == "l" and lt.get("dev") == dk and lt.get("role") in ROLE_LOC
#             and ROLE_LOC[lt["role"]] == p["loc"] and lt.get("cv") == ROLE_VER[lt["role"]]):
#         role, cv = lt["role"], lt["cv"]
#     base = _sess(p)
#     return {"closed": False, "role": role, "all": p["all"], "ts": now_ms(),
#             "tok": tok_make({**base, "role": role, "cv": cv}, SESSION_TTL),
#             "tn": tok_make({**base, "role": "none", "cv": ""}, SESSION_TTL)}


# def h_login(d, req):
#     p = need(d, "none")
#     if not is_open(p):
#         raise ApiErr("CLOSED")
#     code = str(d.get("code", ""))[:100]
#     keys = _keys(req, p["dev"], p["fp"])
#     st = store()
#     if st.locked(keys):
#         raise ApiErr("LOCKED")
#     role = "admin" if code_ok(code, ADMIN_CODE) else "user" if code_ok(code, USER_CODE) else None
#     if role is not None and p["loc"] != ROLE_LOC[role]:
#         role = None
#     if role is None:
#         n = st.add_fail(keys)
#         return {"ok": False, "left": max(0, MAX_FAILS - n), "locked": n >= MAX_FAILS}
#     st.clear_fails(keys)
#     cv = ROLE_VER[role]
#     return {"ok": True, "role": role,
#             "tok": tok_make({**_sess(p), "role": role, "cv": cv}, SESSION_TTL),
#             "ltok": tok_make({"k": "l", "role": role, "dev": p["dev"], "cv": cv}, LOGIN_TTL)}


# def h_data(d, req):
#     p = need(d, "user")
#     if not is_open(p):
#         raise ApiErr("CLOSED")
#     gal = [item(x) for x in store().listing(scope(p), today())]
#     return {"ok": True, "gal": gal, "win": WIN, "role": p["role"], "day": str(today()), "ts": now_ms()}


# def h_img(d, req):
#     p = need(d, "user")
#     if not is_open(p):
#         raise ApiErr("CLOSED")
#     iid = str(uuid.UUID(str(d["id"])))
#     blob = store().get(iid, scope(p), bool(d.get("full")))
#     if blob is None:
#         raise ApiErr("NOTFOUND")
#     try:
#         raw = unseal(blob, iid.encode())
#     except Exception as e:
#         print("IMG DECRYPT FAIL", iid, repr(e))
#         raise ApiErr("DECRYPT")
#     return {"ok": True, "mime": "image/jpeg", "b": b64e(raw)}


# def _chk_pair(img_b64, th_b64):
#     img, th = b64d(img_b64), b64d(th_b64)
#     if len(img) > MAX_IMG_BYTES or len(th) > MAX_THUMB_BYTES:
#         raise ApiErr("TOOBIG")
#     if img[:2] != b"\xff\xd8" or th[:2] != b"\xff\xd8":
#         raise ApiErr("NOTIMG")
#     return img, th


# def _chk_loc(d, p):
#     lat, lng = float(d["lat"]), float(d["lng"])
#     z = match_zone(lat, lng)
#     if not z or z["name"] != p["loc"]:
#         raise ApiErr("LOCATION")
#     return lat, lng


# def _user_only(d):
#     p = need(d, "user")
#     if p["role"] != "user":
#         raise ApiErr("DENIED")
#     if not is_open(p):
#         raise ApiErr("CLOSED")
#     return p


# def h_submit(d, req):
#     """Ek saath saari chuni hui photo. Samay me: (pehle se + nayi) >= 3 aur <= 5. Grace me: sirf 1 + kaaran."""
#     p = _user_only(d)
#     w = WIN_BY.get(str(d.get("meal")))
#     if not w:
#         raise ApiErr("FAIL")
#     pics = d.get("pics") or []
#     if not isinstance(pics, list) or not pics:
#         raise ApiErr("NOPIC")
#     if len(pics) > w["max"]:
#         raise ApiErr("MAX")
#     pairs = [_chk_pair(x["img"], x["th"]) for x in pics]
#     ph = phase(ist_min(), w)
#     if ph not in ("live", "grace"):
#         raise ApiErr("TIME")
#     lat, lng = _chk_loc(d, p)
#     st, day = store(), today()
#     n, nlate = st.counts(p["loc"], w["meal"], day)
#     late, reason = False, None
#     if ph == "live":
#         if n + len(pairs) > w["max"]:
#             raise ApiErr("MAX")
#         if n + len(pairs) < w["min"]:
#             raise ApiErr("MINREQ")
#     else:
#         if len(pairs) != 1 or nlate >= LATE_MAX:
#             raise ApiErr("LATEUSED")
#         if n + 1 > w["max"]:
#             raise ApiErr("MAX")
#         err = reason_check(d.get("reason", ""))
#         if err:
#             raise ApiErr(err)
#         late, reason = True, clean_txt(d.get("reason", ""), REASON_MAX_CHARS)
#     now, docs = datetime.now(timezone.utc), []
#     for img, th in pairs:
#         uid = str(uuid.uuid4())
#         doc = {"_id": uid, "meal": w["meal"], "lat": lat, "lng": lng, "owner": "user:" + p["loc"], "loc": p["loc"],
#                "day": str(day), "img": Binary(seal(img, uid.encode())), "thumb": Binary(seal(th, uid.encode())),
#                "mime": "image/jpeg", "at": now, "late": late, "comments": []}
#         if late:
#             doc["reason"] = Binary(seal(reason.encode(), (uid + ":r").encode()))
#         docs.append(doc)
#     st.insert_many(docs)
#     return {"ok": True, "n": len(docs)}


# def _can_edit(meta):
#     """User apni photo sirf usi daur me badal/hata sakta hai jisme daali thi."""
#     if not meta or meta.get("day") != str(today()):
#         return False
#     w = WIN_BY.get(meta.get("meal"))
#     if not w:
#         return False
#     ph = phase(ist_min(), w)
#     return ph == "grace" if meta.get("late") else ph == "live"


# def h_replace(d, req):
#     p = _user_only(d)
#     img, th = _chk_pair(d["img"], d["th"])
#     _chk_loc(d, p)
#     iid = str(uuid.UUID(str(d["id"])))
#     st = store()
#     if not _can_edit(st.meta(iid, p["loc"])):
#         raise ApiErr("EXPIRED")
#     if not st.replace(iid, p["loc"], seal(img, iid.encode()), seal(th, iid.encode())):
#         raise ApiErr("NOTFOUND")
#     return {"ok": True}


# def h_delete(d, req):
#     p = need(d, "user")
#     iid = str(uuid.UUID(str(d["id"])))
#     st = store()
#     if p["role"] != "admin":
#         if not is_open(p):
#             raise ApiErr("CLOSED")
#         if not _can_edit(st.meta(iid, p["loc"])):
#             raise ApiErr("EXPIRED")
#     if not st.delete(iid, scope(p)):
#         raise ApiErr("NOTFOUND")
#     return {"ok": True}


# def h_comment(d, req):
#     p = need(d, "admin")
#     iid = str(uuid.UUID(str(d["id"])))
#     text = clean_txt(d.get("text", ""), COMMENT_MAX_CHARS)[:COMMENT_MAX_CHARS]
#     if not text:
#         raise ApiErr("CEMPTY")
#     cid = uuid.uuid4().hex[:12]
#     c = {"id": cid, "x": Binary(seal(text.encode(), (iid + ":c:" + cid).encode())), "at": datetime.now(timezone.utc)}
#     if not store().add_comment(iid, scope(p), c):
#         raise ApiErr("NOTFOUND")
#     return {"ok": True}


# def h_uncomment(d, req):
#     p = need(d, "admin")
#     iid = str(uuid.UUID(str(d["id"])))
#     if not store().del_comment(iid, scope(p), str(d.get("cid", ""))[:20]):
#         raise ApiErr("NOTFOUND")
#     return {"ok": True}


# def h_history(d, req):
#     p = need(d, "user")                       # pichle 30 din (aaj chhodkar)
#     if not is_open(p):
#         raise ApiErr("CLOSED")
#     td = str(today())
#     days = {}
#     for x in store().history(scope(p), today() - timedelta(days=30)):
#         if x.get("day") != td:
#             days.setdefault(x["day"], []).append(item(x))
#     for v in days.values():
#         v.reverse()
#     return {"ok": True, "days": [{"day": k, "items": v} for k, v in sorted(days.items(), reverse=True)]}


# ROUTES = {"access": h_access, "login": h_login, "data": h_data, "img": h_img, "submit": h_submit,
#           "replace": h_replace, "delete": h_delete, "history": h_history, "comment": h_comment,
#           "uncomment": h_uncomment}


# # ------------------------------------------------------------------ web
# @app.get("/api/pub")
# def pub():
#     return JSONResponse({"pub": SRV_PUB, "ts": now_ms()}, headers={"Cache-Control": "no-store"})


# @app.post("/api/x/{route}")
# async def api(route: str, request: Request):
#     fn = ROUTES.get(route)
#     try:
#         body = await request.json()
#         key = link_key(body["e"])
#         data = json.loads(AESGCM(key).decrypt(b64d(body["n"]), b64d(body["c"]), route.encode()))
#         if fn is None or abs(time.time() - float(data.get("ts", 0))) > 300:
#             raise ValueError
#     except Exception:
#         return JSONResponse({"err": "bad"}, status_code=400)
#     try:
#         out = await run_in_threadpool(fn, data, request)
#     except ApiErr as e:
#         out = {"ok": False, "err": str(e)}
#     except DbDown:
#         return JSONResponse({"err": "db"}, status_code=503)
#     except Exception as e:
#         print("ERR", route, repr(e))
#         out = {"ok": False, "err": "FAIL"}
#         if DEBUG:
#             out["dbg"] = repr(e)[:160]
#     n = os.urandom(12)
#     ct = AESGCM(key).encrypt(n, json.dumps(out).encode(), b"r:" + route.encode())
#     return JSONResponse({"n": b64e(n), "c": b64e(ct)}, headers={"Cache-Control": "no-store"})


# HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
#            "X-Frame-Options": "DENY", "Strict-Transport-Security": "max-age=31536000",
#            "Permissions-Policy": "geolocation=(self), camera=(), microphone=()",
#            "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data: https:; "
#                                       "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
#                                       "font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; "
#                                       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}


# def page(nf=False, status=200):
#     cfg = json.dumps({"granted": GRANTED_IMG, "denied": DENIED_IMG, "nf": nf, "rmax": RELOAD_MAX,
#                       "rwin": RELOAD_WIN_MIN, "cmax": COMMENT_MAX_CHARS})
#     return HTMLResponse(PAGE.replace("__CFG__", cfg), status_code=status, headers=HEADERS)


# @app.get("/", response_class=HTMLResponse)
# def index():
#     return page()


# @app.exception_handler(StarletteHTTPException)
# async def http_err(request, exc):
#     if exc.status_code == 404:
#         return page(nf=True, status=404)              # koi bhi galat URL -> Hindi 404
#     return JSONResponse({"err": "bad"}, status_code=exc.status_code)


# PAGE = r"""<!DOCTYPE html>
# <html lang="hi" translate="no" class="notranslate"><head><meta charset="UTF-8">
# <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
# <meta name="google" content="notranslate"><meta name="robots" content="noindex,nofollow">
# <meta name="theme-color" content="#090c15"><title>दैनिक आहार फोटो</title>
# <link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
# <link href="https://fonts.googleapis.com/css2?family=Mukta:wght@400;500;600;700;800&display=swap" rel="stylesheet">
# <style>
# :root{--bg:#090c15;--card:#121828e8;--card2:#161e33;--line:#222c47;--line2:#2f3b5e;--tx:#eef1fa;--mu:#8e98b8;
#  --acc:#ff9f1c;--acc2:#ffd166;--mint:#2ee6a6;--blue:#5b8cff;--g:#22c55e;--y:#facc15;--r:#ef4444;--bl:#8b0000;--rad:20px;--sh:0 14px 40px #0009}
# *{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
# html{color-scheme:dark;-webkit-text-size-adjust:100%}
# html,body{margin:0;overflow-x:hidden;max-width:100%}
# body{font-family:"Mukta","Noto Sans Devanagari",system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--tx);min-height:100vh;min-height:100dvh;line-height:1.45;
#  background:radial-gradient(900px 520px at -5% -10%,#ff9f1c1c,transparent 60%),radial-gradient(800px 500px at 105% 0%,#5b8cff20,transparent 55%),radial-gradient(700px 500px at 50% 115%,#2ee6a612,transparent 60%),var(--bg);background-attachment:fixed}
# body:before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;background-image:radial-gradient(#ffffff0a 1px,transparent 1px);background-size:22px 22px;-webkit-mask-image:linear-gradient(#000,transparent 80%);mask-image:linear-gradient(#000,transparent 80%)}
# body.blk{background:radial-gradient(800px 600px at 50% 30%,#5a0000,#140000 75%) fixed}
# #app{position:relative;z-index:1}
# .mu{color:var(--mu)}
# h1,h2,h3,h4{line-height:1.2}
# button{font:inherit;cursor:pointer;border:0;border-radius:14px;padding:12px 16px;font-weight:800;color:#1b1204;background:linear-gradient(135deg,var(--acc),var(--acc2));
#  box-shadow:0 8px 22px #ff9f1c33;transition:transform .12s,filter .2s,box-shadow .2s;width:100%;margin-top:12px;letter-spacing:.2px}
# button:hover{filter:brightness(1.07)}button:active{transform:scale(.97)}
# button:disabled{background:#1c2438;color:#69739a;box-shadow:none;cursor:not-allowed;filter:none}
# button.soft{background:#1c2540;color:#c7cfeb;box-shadow:0 0 0 1px var(--line2) inset}
# button.ghost{background:transparent;color:var(--tx);border:1px solid var(--line2);box-shadow:none;width:auto;margin:0;padding:7px 12px;font-size:.85rem;border-radius:11px}
# button.ghost:hover{border-color:var(--acc);color:var(--acc)}
# button.bloodb{background:linear-gradient(135deg,#6d0000,#c00000);color:#fff;box-shadow:0 0 0 1px #ff4d4d66 inset,0 10px 30px #ff000040;animation:hb 1.5s infinite}
# button.okb{background:linear-gradient(135deg,#16a34a,#2ee6a6);color:#03140b}
# button.xs{padding:4px 9px;font-size:.75rem}
# @keyframes hb{0%,100%{transform:scale(1)}12%{transform:scale(1.025)}24%{transform:scale(1)}36%{transform:scale(1.02)}}
# .center{display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:100vh;min-height:100dvh;text-align:center;padding:24px}
# .spin{width:52px;height:52px;border:4px solid var(--line2);border-top-color:var(--acc);border-radius:50%;animation:sp 1s linear infinite;box-shadow:0 0 22px #ff9f1c44;margin-bottom:14px}
# @keyframes sp{to{transform:rotate(360deg)}}
# #lb{position:fixed;top:12px;right:12px;z-index:300;width:auto;margin:0;padding:7px 13px;font-size:.85rem;border-radius:999px;background:#151d33ee;color:var(--tx);box-shadow:0 0 0 1px var(--line2) inset,0 6px 20px #0008;backdrop-filter:blur(8px)}
# /* ---- 404 ---- */
# .nf .nfg{font-size:1.15rem;font-weight:700;padding:10px 18px;border-radius:999px;background:#ffffff0d;border:1px solid var(--line2);margin-bottom:18px;max-width:92vw}
# .e404{font-size:clamp(5rem,22vw,8.5rem);font-weight:800;line-height:1;background:linear-gradient(135deg,var(--acc),#ff5e5e);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 0 26px #ff9f1c55);animation:fl 3s ease-in-out infinite}
# @keyframes fl{50%{transform:translateY(-8px)}}
# .nf h2{margin:8px 0 4px;font-size:1.5rem}
# .nr{margin-top:18px;padding:10px 16px;border-radius:14px;background:#ff3b3b14;border:1px solid #ff3b3b55;color:#ffb3b3;font-weight:700;animation:bk 1.8s infinite}
# @keyframes bk{50%{opacity:.55}}
# body.blk .e404{background:none;color:#ff2a2a;-webkit-text-fill-color:#ff2a2a;text-shadow:0 0 40px #ff0000;animation:pulse 1.2s infinite}
# @keyframes pulse{50%{transform:scale(1.08)}}
# /* ---- layout ---- */
# .wrap{max-width:1120px;margin:auto;padding:0 16px calc(100px + env(safe-area-inset-bottom))}
# .top{position:sticky;top:0;z-index:50;margin:0 -16px 14px;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;
#  background:linear-gradient(180deg,#0b0f1cf5,#0b0f1cd9);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}
# .top:after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;background:linear-gradient(90deg,transparent,var(--acc),var(--mint),transparent);opacity:.7}
# .bm{display:flex;align-items:center;gap:10px;min-width:0}
# .lgo{width:42px;height:42px;border-radius:13px;display:flex;align-items:center;justify-content:center;font-size:1.4rem;background:linear-gradient(135deg,var(--acc),#ff6b6b);box-shadow:0 0 22px #ff9f1c55;flex:none}
# .bm b{display:block;font-size:1.05rem;font-weight:800}.bm small{color:var(--mu);font-size:.8rem;font-variant-numeric:tabular-nums}
# .rt{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
# .badge{display:inline-block;border-radius:999px;padding:5px 11px;font-size:.75rem;font-weight:800;background:#5b8cff1f;color:#a9c1ff;border:1px solid #5b8cff55}
# .badge.gold{background:#ffd16620;color:var(--acc2);border-color:#ffd16677}
# .tabs{display:flex;gap:6px;margin:0 0 16px;padding:5px;background:#0e1424d9;border:1px solid var(--line);border-radius:16px;width:max-content;max-width:100%;backdrop-filter:blur(10px)}
# .tabs button{margin:0;width:auto;padding:9px 18px;background:transparent;color:var(--mu);box-shadow:none;font-size:.92rem;display:flex;align-items:center;gap:8px;border-radius:12px}
# .tabs button.on{background:linear-gradient(135deg,#ff9f1c2e,#ffd16624);color:#fff;box-shadow:0 0 0 1px #ff9f1c77 inset}
# .tabs i{font-style:normal}
# .sh{margin:22px 2px 10px;font-size:.8rem;letter-spacing:2px;text-transform:uppercase;color:var(--acc);font-weight:800;display:flex;align-items:center;justify-content:space-between;gap:8px}
# .sh button{font-size:.75rem;letter-spacing:0;text-transform:none}
# .hero{position:relative;overflow:hidden;border-radius:24px;padding:20px 20px 18px;border:1px solid #ff9f1c44;
#  background:linear-gradient(135deg,#2a1a05cc,#141b30e6 55%,#0f2a25cc);box-shadow:var(--sh)}
# .hero:after{content:"🥗";position:absolute;right:-6px;bottom:-22px;font-size:7rem;opacity:.1;transform:rotate(-12deg)}
# .hg{font-size:clamp(1.25rem,4.4vw,1.75rem);font-weight:800}
# .hd{color:#c9cfe6;margin-top:4px;font-size:.9rem}
# .hn{margin-top:12px;display:inline-flex;gap:8px;align-items:center;padding:7px 12px;border-radius:12px;background:#00000033;border:1px solid #ffffff1a;font-size:.88rem;font-weight:600}
# .stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:14px 0 4px}
# .stat{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px;position:relative;overflow:hidden;box-shadow:var(--sh)}
# .stat:before{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--acc),var(--mint))}
# .stat .si{font-size:1.2rem}.stat b{display:block;font-size:1.75rem;font-weight:800;font-variant-numeric:tabular-nums;margin-top:2px}
# .stat span{font-size:.78rem;color:var(--mu)}
# .alert{background:#2a0f17;color:#ffa3b5;border:1px solid #ff3d7144;border-left:5px solid var(--r);padding:11px 14px;margin:8px 0;border-radius:14px;font-weight:600;font-size:.92rem}
# .alert.info{background:#241f0e;color:#ffe08a;border-color:#facc1544;border-left-color:var(--y)}
# .alert.ok{background:#0b2a1d;color:#7df0b4;border-color:#22c55e44;border-left-color:var(--g)}
# #toasts{position:fixed;top:10px;left:10px;right:10px;z-index:400;max-width:560px;margin:auto;pointer-events:none}
# #toasts .alert{pointer-events:auto;box-shadow:var(--sh);animation:sl .3s;backdrop-filter:blur(8px)}
# @keyframes sl{from{transform:translateY(-14px);opacity:0}}
# /* ---- meal cards ---- */
# .meals{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:16px;align-items:start}
# .meal{position:relative;background:var(--card);border:1px solid var(--line);border-radius:var(--rad);padding:16px;box-shadow:var(--sh);overflow:hidden;transition:border-color .4s,background .4s}
# .meal:before{content:"";position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--line2);transition:background .4s}
# .meal.t-g{border-color:#22c55e66}.meal.t-g:before{background:var(--g)}
# .meal.t-y{border-color:#facc1566}.meal.t-y:before{background:var(--y)}
# .meal.t-r{border-color:#ef4444aa;box-shadow:var(--sh),0 0 28px #ef444433}.meal.t-r:before{background:var(--r)}
# .meal.t-b{border-color:#5b8cff66}.meal.t-b:before{background:var(--blue)}
# .meal.t-x,.meal.t-up{opacity:.86}
# .meal.t-blood{background:linear-gradient(160deg,#2b0000,#4d0000 55%,#1a0000);border-color:#c00000;box-shadow:0 0 0 1px #ff000033 inset,0 0 40px #ff000033,var(--sh);animation:bp 2.2s infinite}
# .meal.t-blood:before{background:linear-gradient(#ff1a1a,#7a0000)}
# @keyframes bp{50%{box-shadow:0 0 0 1px #ff000055 inset,0 0 60px #ff000055,var(--sh)}}
# .mh{display:flex;align-items:center;gap:12px}
# .ic{width:48px;height:48px;border-radius:15px;background:#ffffff0d;border:1px solid var(--line2);display:flex;align-items:center;justify-content:center;font-size:1.6rem;flex:none}
# .mt{flex:1;min-width:0}.mt h3{margin:0;font-size:1.08rem;font-weight:800}.mt small{color:var(--mu);font-size:.8rem}
# .cnt{font-weight:800;font-size:1.05rem;border-radius:12px;padding:5px 12px;background:#ffffff0d;border:1px solid var(--line2);font-variant-numeric:tabular-nums;white-space:nowrap}
# .cnt.ok{color:var(--g);border-color:#22c55e77;background:#22c55e14}
# .cd{display:inline-flex;align-items:center;gap:6px;margin:12px 0 4px;padding:7px 13px;border-radius:11px;font-weight:800;font-size:.88rem;font-variant-numeric:tabular-nums;border:1px solid;transition:all .4s}
# .cd.g{background:#22c55e1a;color:#4ade80;border-color:#22c55e66}
# .cd.y{background:#facc151a;color:var(--y);border-color:#facc1577}
# .cd.r{background:#ef44441f;color:#ff6b6b;border-color:var(--r);animation:bk 1s infinite}
# .cd.b{background:#5b8cff1a;color:#9db8ff;border-color:#5b8cff66}
# .cd.up,.cd.x{background:#ffffff08;color:var(--mu);border-color:var(--line2)}
# .cd.blood{background:#5a0000;color:#ffd0d0;border-color:#ff2a2a;box-shadow:0 0 18px #ff000066;animation:bk 1.2s infinite}
# .segs{display:flex;gap:5px;margin:12px 0 4px}
# .segs i{flex:1;height:9px;border-radius:6px;background:#0a0f1e;border:1px solid var(--line2);position:relative}
# .segs i.on{background:linear-gradient(90deg,var(--acc),var(--acc2));border-color:transparent;box-shadow:0 0 10px #ff9f1c66}
# .segs i.st{background:repeating-linear-gradient(45deg,#5b8cff,#5b8cff 4px,#3a5bc0 4px,#3a5bc0 8px);border-color:transparent}
# .segs i.mk:after{content:"";position:absolute;right:-4px;top:-5px;bottom:-5px;width:2px;background:var(--mint);border-radius:2px}
# .segl{display:flex;justify-content:space-between;font-size:.74rem;color:var(--mu)}
# .grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin-top:12px}
# .cell{position:relative;aspect-ratio:1;border-radius:14px;overflow:hidden;background:#0a0f1e;border:1px solid var(--line2)}
# .cell.sk:after{content:"";position:absolute;inset:0;background:linear-gradient(100deg,transparent 30%,#ff9f1c1f 50%,transparent 70%);animation:shm 1.2s infinite}
# @keyframes shm{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
# .cell img{width:100%;height:100%;object-fit:cover;display:block;cursor:zoom-in;transition:transform .25s}
# .cell img:not([src]){opacity:0}
# .cell:hover img{transform:scale(1.05)}
# .cell.lt{border:2px solid #ff2a2a;box-shadow:0 0 14px #ff000055}
# .cell.stg{border:2px dashed #5b8cff;box-shadow:0 0 14px #5b8cff44}
# .cell.stg img{cursor:default;opacity:.92}
# .cell.empty{background:#0a0f1e88;border:2px dashed #39456b;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#58648c;font-size:1.6rem;gap:2px}
# .cell.empty small{font-size:.66rem;font-weight:700;letter-spacing:.5px}
# .cell.empty.req{border-color:#ff9f1c77;color:#ffb44d}
# .cell.empty.go{cursor:pointer;border-color:var(--acc);color:var(--acc);animation:gl 2s infinite}
# .cell.empty.go.late{border-color:#ff2a2a;color:#ff6b6b}
# @keyframes gl{50%{box-shadow:0 0 18px #ff9f1c44 inset}}
# .cell .tm{position:absolute;top:6px;left:6px;background:#050814cc;border:1px solid #ffffff22;color:#ffe2b3;padding:0 7px;border-radius:8px;font-size:.7rem;font-weight:700;z-index:2}
# .ltag{position:absolute;top:6px;right:6px;background:#a00000;color:#fff;padding:0 6px;border-radius:8px;font-size:.66rem;font-weight:800;z-index:2}
# .ltag.in{position:static;display:inline-block;margin-left:6px}
# .stag{position:absolute;top:6px;left:6px;background:#2a3f8f;color:#fff;padding:0 7px;border-radius:8px;font-size:.66rem;font-weight:800;z-index:2}
# .rmx{position:absolute;top:5px;right:5px;width:28px;height:28px;border-radius:50%;margin:0;padding:0;background:#000000b0;color:#fff;font-size:.85rem;box-shadow:0 0 0 1px #ffffff33 inset;z-index:3}
# .cmb{position:absolute;bottom:38px;right:6px;background:#2ee6a6;color:#032016;padding:0 7px;border-radius:8px;font-size:.7rem;font-weight:800;z-index:2;cursor:pointer}
# .act{position:absolute;bottom:0;left:0;right:0;display:flex;background:#050814e6;z-index:2;border-top:1px solid var(--line2)}
# .act button{margin:0;padding:7px 2px;font-size:.78rem;flex:1;border-radius:0;background:transparent;width:auto;box-shadow:none;color:var(--tx)}
# .act button.dl{color:#ff8080}
# .cell.bad{display:flex;align-items:center;justify-content:center;text-align:center;padding:6px;color:#ff8080;font-size:.72rem;font-weight:700}
# .cell.bad:before{content:attr(data-msg)}.cell.bad img{display:none}
# .empty-msg{margin:12px 0 0;padding:18px;text-align:center;color:var(--mu);border:2px dashed var(--line2);border-radius:14px}
# .tray{margin-top:12px;padding:12px;border-radius:16px;background:#5b8cff12;border:1px solid #5b8cff55}
# .tray .tc{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;text-align:center}
# .tray .tc div{background:#0a0f1e;border:1px solid var(--line2);border-radius:11px;padding:6px 2px}
# .tray .tc b{display:block;font-size:1.2rem;font-variant-numeric:tabular-nums}.tray .tc span{font-size:.68rem;color:var(--mu)}
# .tray .tc .ok b{color:var(--g)}.tray .tc .bad b{color:#ff7070}
# .tray .tmsg{margin-top:8px;font-size:.85rem;font-weight:700;text-align:center}
# .tray .tmsg.bad{color:#ffb4b4}.tray .tmsg.ok{color:#7df0b4}
# .tray .tb{display:flex;gap:8px}.tray .tb button{margin-top:10px}
# .tray .tb .soft{flex:0 0 38%}
# .blood-ban{margin-top:12px;padding:12px 14px;border-radius:14px;background:linear-gradient(135deg,#7a0000,#3a0000);border:1px solid #ff2a2a;color:#ffe0e0;font-weight:700;font-size:.9rem;display:flex;gap:10px;align-items:flex-start}
# .blood-ban .em{font-size:1.8rem;line-height:1;animation:sh2 .9s infinite}
# @keyframes sh2{0%,100%{transform:rotate(0)}25%{transform:rotate(-12deg)}75%{transform:rotate(12deg)}}
# .notes{margin-top:12px;display:grid;gap:6px}
# .note{padding:9px 12px;border-radius:12px;background:#2ee6a612;border:1px solid #2ee6a655;font-size:.86rem}
# .note b{color:var(--mint);margin-right:4px}
# /* ---- admin dashboard ---- */
# .dgrid{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;margin-top:16px;align-items:start}
# .panel{background:var(--card);border:1px solid var(--line);border-radius:var(--rad);padding:16px;box-shadow:var(--sh)}
# .panel h3{margin:0 0 12px;font-size:1rem}
# .srow{display:grid;grid-template-columns:44px 1fr auto;gap:10px;align-items:center;padding:10px;border-radius:14px;background:#0a0f1e;border:1px solid var(--line);margin-bottom:8px;border-left:4px solid var(--line2)}
# .srow.t-g{border-left-color:var(--g)}.srow.t-y{border-left-color:var(--y)}.srow.t-r{border-left-color:var(--r)}.srow.t-b{border-left-color:var(--blue)}
# .srow.t-blood{border-left-color:#ff1a1a;background:linear-gradient(135deg,#3a0000,#0a0f1e)}
# .srow .ic{width:44px;height:44px;font-size:1.35rem}
# .srow b{display:block}.srow small{color:var(--mu);font-size:.76rem}
# .srow .cd{margin:4px 0 0;padding:3px 9px;font-size:.76rem}
# .srow .sc{text-align:right}.srow .sc b{font-size:1.1rem;font-variant-numeric:tabular-nums}
# .pill{display:inline-block;font-size:.7rem;font-weight:800;padding:2px 9px;border-radius:999px;border:1px solid var(--line2);color:var(--mu);margin-top:3px}
# .pill.ok{color:var(--g);border-color:#22c55e66;background:#22c55e14}.pill.bad{color:#ff7070;border-color:#ef444466;background:#ef444414}
# .pill.live{color:var(--acc);border-color:#ff9f1c77;background:#ff9f1c14}.pill.blood{color:#fff;background:#8b0000;border-color:#ff2a2a}
# .d7{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px}
# .d7 div{text-align:center;border-radius:12px;padding:8px 2px;border:1px solid var(--line2);background:#0a0f1e}
# .d7 b{display:block;font-size:1rem}.d7 span{font-size:.66rem;color:var(--mu)}
# .d7 .l4{background:#22c55e22;border-color:#22c55e77}.d7 .l4 b{color:var(--g)}
# .d7 .l2,.d7 .l3{background:#facc1514;border-color:#facc1555}.d7 .l2 b,.d7 .l3 b{color:var(--y)}
# .d7 .l0,.d7 .l1{background:#ef444414;border-color:#ef444455}.d7 .l0 b,.d7 .l1 b{color:#ff7070}
# .alog{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:6px;max-height:320px;overflow:auto}
# .alog li{font-size:.85rem;padding:8px 10px;border-radius:10px;background:#0a0f1e;border:1px solid var(--line)}
# .alog time{color:var(--acc);font-weight:800;margin-right:6px;font-variant-numeric:tabular-nums}
# /* ---- history ---- */
# .day{background:var(--card);border:1px solid var(--line);border-radius:var(--rad);padding:14px;margin:0 0 12px;box-shadow:var(--sh)}
# .dh{display:flex;align-items:center;gap:10px;cursor:pointer;flex-wrap:wrap}
# .dd b{display:block}.dd small{color:var(--mu)}
# .chips{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}
# .chip{font-size:.72rem;font-weight:700;padding:3px 9px;border-radius:999px;border:1px solid}
# .chip.ok{color:var(--g);border-color:#22c55e55;background:#22c55e14}.chip.bad{color:#ff7070;border-color:#ef444455;background:#ef444414}
# .arr{color:var(--acc);font-size:1.1rem}
# .hm{margin-top:14px}.hm h4{margin:0 0 4px;font-size:.9rem;color:#c5cdf0}.hm h4 small{color:var(--acc)}
# /* ---- login ---- */
# .auth{min-height:100vh;min-height:100dvh;display:grid;grid-template-columns:1.15fr 1fr;align-items:center;gap:36px;max-width:1080px;margin:auto;padding:56px 22px 28px}
# .brand .logo{width:64px;height:64px;border-radius:20px;background:linear-gradient(135deg,var(--acc),#ff6b6b);display:flex;align-items:center;justify-content:center;font-size:2rem;box-shadow:0 0 34px #ff9f1c66}
# .brand .gr{display:inline-block;margin-top:16px;padding:6px 14px;border-radius:999px;background:#ffffff0d;border:1px solid var(--line2);font-weight:700}
# .brand h1{margin:12px 0 4px;font-size:2.3rem;font-weight:800}
# .brand h1 span{background:linear-gradient(90deg,var(--acc),var(--mint));-webkit-background-clip:text;background-clip:text;color:transparent}
# .brand .tag{margin:0 0 14px;font-size:.78rem;letter-spacing:3px;text-transform:uppercase;color:var(--acc);font-weight:800}
# .brand .desc{color:#b9c1de;line-height:1.75;margin:0 0 18px}
# .feat{list-style:none;margin:0 0 20px;padding:0;display:grid;gap:9px}
# .feat li{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 14px;font-size:.92rem;display:flex;gap:10px;align-items:center}
# .kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
# .kpis div{text-align:center;border:1px solid var(--line);border-radius:14px;padding:10px 4px;background:#0a0f1eaa}
# .kpis b{display:block;font-size:1.3rem;color:var(--acc)}.kpis span{font-size:.72rem;color:var(--mu)}
# .lg{background:var(--card);padding:30px 26px;border-radius:24px;box-shadow:var(--sh),0 0 50px #ff9f1c18;border:1px solid #ff9f1c44;position:relative;overflow:hidden;backdrop-filter:blur(14px)}
# .lg:before{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--acc),var(--mint),var(--acc))}
# .lg .lo{font-size:.72rem;letter-spacing:3px;color:var(--acc);font-weight:800;text-transform:uppercase}
# .lg h2{margin:6px 0 4px;font-size:1.5rem}
# .lg label{display:block;margin:18px 0 6px;font-size:.78rem;color:var(--mu);font-weight:700;letter-spacing:1px;text-transform:uppercase}
# input.code{width:100%;padding:14px;font-size:1.2rem;text-align:center;border-radius:14px;border:1px solid var(--line2);background:#070b16;color:var(--tx);letter-spacing:.3em;outline:0;font-family:inherit}
# input.code:focus{border-color:var(--acc);box-shadow:0 0 0 3px #ff9f1c33}
# .lg .note2{margin:14px 0 0;font-size:.8rem;color:var(--mu);line-height:1.5}
# .secure{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:16px}
# .secure span{font-size:.72rem;color:var(--mu);border:1px solid var(--line2);border-radius:20px;padding:3px 10px}
# /* ---- overlays / sheets ---- */
# .ov{position:fixed;inset:0;background:#03050fe6;display:none;align-items:center;justify-content:center;z-index:200;padding:16px;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
# .sheet{background:var(--card2);width:100%;max-width:440px;max-height:92vh;max-height:92dvh;overflow:auto;padding:22px;border-radius:24px;border:1px solid var(--line2);box-shadow:0 0 60px #0009;animation:pop .3s;text-align:center}
# @keyframes pop{from{transform:scale(.9);opacity:0}}
# .sheet .big{font-size:3rem;animation:ring 1s infinite}
# @keyframes ring{0%,100%{rotate:0deg}20%{rotate:-14deg}40%{rotate:14deg}60%{rotate:-8deg}80%{rotate:8deg}}
# .sheet h2{margin:6px 0 6px;font-size:1.3rem}.sheet p{color:#c3cae4;margin:0 0 6px;line-height:1.6}
# .sheet.blood{background:linear-gradient(170deg,#3a0000,#1a0000);border-color:#ff2a2a;box-shadow:0 0 70px #ff000044}
# .sheet.blood h2{color:#ff6b6b}
# .sheet .wide{width:100%;margin-top:10px;padding:11px}
# #pop .sheet{border-color:#ef4444}
# #pop h2{color:#ff7a7a}
# textarea{width:100%;min-height:130px;margin-top:10px;padding:12px;border-radius:14px;border:1px solid #ff2a2a88;background:#0d0003;color:#fff;font:inherit;font-size:1rem;resize:vertical;outline:0}
# textarea:focus{box-shadow:0 0 0 3px #ff2a2a33}
# .wcbar{display:flex;justify-content:space-between;gap:8px;margin-top:8px;font-size:.85rem;font-weight:700;text-align:left}
# .wcn{padding:3px 10px;border-radius:999px;font-variant-numeric:tabular-nums;white-space:nowrap}
# .wcn.bad{background:#ff000026;color:#ff8a8a;border:1px solid #ff2a2a}.wcn.ok{background:#22c55e22;color:#7df0b4;border:1px solid #22c55e}
# .bad{color:#ff9a9a}.ok{color:#7df0b4}
# .rpic{display:flex;gap:10px;align-items:center;margin-top:12px}
# .rpic img{width:72px;height:72px;object-fit:cover;border-radius:12px;border:2px solid #ff2a2a}
# .rpic button{margin:0}
# .brow{display:flex;gap:8px}.brow button{flex:1}
# #vw{padding:0}
# #vw .vbox{width:100%;max-width:980px;max-height:100dvh;display:grid;grid-template-columns:1.4fr 1fr;background:var(--card2);border-radius:22px;overflow:hidden;border:1px solid var(--line2);position:relative;animation:pop .3s}
# #vw .vimg{background:#000;display:flex;align-items:center;justify-content:center;min-height:300px}
# #vw .vimg img{max-width:100%;max-height:86dvh;display:block}
# #vw .vimg img.ld{filter:blur(6px);opacity:.7}
# #vw .vp{padding:18px;overflow:auto;max-height:86dvh;text-align:left}
# #vw .x{position:absolute;top:10px;right:10px;width:40px;height:40px;border-radius:50%;margin:0;padding:0;background:#000000aa;color:#fff;z-index:5;box-shadow:0 0 0 1px #ffffff33 inset}
# .vh{font-size:1rem;margin-bottom:10px}
# .vr{padding:12px;border-radius:14px;background:#4a0000;border:1px solid #ff2a2a;margin-bottom:12px}
# .vr h4{margin:0 0 4px;color:#ff9a9a}.vr p{margin:0;white-space:pre-wrap;word-break:break-word}
# .cml{display:grid;gap:8px}
# .cmi{position:relative;padding:10px 12px;border-radius:12px;background:#2ee6a612;border:1px solid #2ee6a644}
# .cmi div{display:flex;justify-content:space-between;font-size:.78rem}.cmi div b{color:var(--mint)}.cmi time{color:var(--mu)}
# .cmi p{margin:4px 0 0;white-space:pre-wrap;word-break:break-word}
# .cmi button{position:absolute;bottom:6px;right:6px}
# .cmf textarea{min-height:80px;border-color:var(--line2);background:#0a0f1e}
# #up{position:fixed;left:0;right:0;bottom:0;background:linear-gradient(180deg,#121a33f5,#0a0f1e);border-top:1px solid var(--acc);text-align:center;padding:16px 16px calc(16px + env(safe-area-inset-bottom));display:none;z-index:350;border-radius:22px 22px 0 0;box-shadow:0 -10px 40px #ff9f1c33;font-weight:700}
# #up .pg{height:8px;background:#0a0f1e;border:1px solid var(--line2);border-radius:6px;margin:10px auto 0;max-width:420px;overflow:hidden}
# #up .pg i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),var(--mint));width:0;transition:width .3s}
# #fl{z-index:380}
# #fl img{width:min(60vw,240px);animation:pop .35s;filter:drop-shadow(0 0 30px #ff9f1c66)}
# #fl.no img{filter:drop-shadow(0 0 30px #ff3d71aa);animation:pop .35s,shk .5s .35s}
# #fl h2{color:#fff}
# @keyframes shk{25%{transform:translateX(-12px)}75%{transform:translateX(12px)}}
# /* ---- responsive ---- */
# @media(max-width:900px){.dgrid{grid-template-columns:1fr}}
# @media(max-width:820px){.auth{grid-template-columns:1fr;gap:18px;padding:56px 16px 24px}.panelL{order:-1}.brand h1{font-size:1.8rem}}
# @media(max-width:700px){
#  .wrap{padding:0 12px calc(104px + env(safe-area-inset-bottom))}
#  .top{margin:0 -12px 12px;padding:10px 12px}
#  .bm b{font-size:.98rem}.lgo{width:38px;height:38px}
#  .rt button.ghost{padding:6px 9px;font-size:.78rem}
#  .tabs{position:fixed;left:10px;right:10px;bottom:calc(10px + env(safe-area-inset-bottom));z-index:70;width:auto;margin:0;padding:6px;border-radius:20px;background:#0c1224f5;box-shadow:0 10px 40px #000c,0 0 0 1px #ff9f1c33}
#  .tabs button{flex:1;flex-direction:column;gap:1px;padding:7px 4px;font-size:.74rem;justify-content:center}
#  .tabs i{font-size:1.3rem}
#  .stats{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
#  .stat b{font-size:1.45rem}
#  .meal{padding:14px;border-radius:18px}
#  .ic{width:42px;height:42px;font-size:1.4rem}
#  .grid3{gap:7px}
#  .act button{font-size:.7rem;padding:6px 1px}
#  .chips{margin-left:0;width:100%}
#  .lg{padding:24px 18px}
#  .ov{align-items:flex-end;padding:0}
#  .sheet{max-width:none;border-radius:24px 24px 0 0;padding:20px 18px calc(20px + env(safe-area-inset-bottom));animation:up .3s}
#  @keyframes up{from{transform:translateY(40px);opacity:0}}
#  #vw .vbox{grid-template-columns:1fr;border-radius:22px 22px 0 0;max-height:96dvh;overflow:auto}
#  #vw .vimg img{max-height:55dvh}#vw .vp{max-height:none}
#  .d7 span{font-size:.6rem}
#  #lb{top:10px;right:10px}
# }
# @media(max-width:380px){.cnt{padding:4px 8px;font-size:.92rem}.mt small{font-size:.72rem}.tray .tc b{font-size:1rem}.cell .tm{font-size:.62rem}}
# </style></head><body class="notranslate" translate="no">
# <div id="toasts"></div>
# <button id="lb" onclick="toggleLang()" hidden>EN</button>
# <div id="app"><div class="center"><div class="spin"></div></div></div>
# <input type="file" id="fi" accept="image/*" hidden>
# <input type="file" id="fl1" accept="image/*" hidden>
# <div id="pop" class="ov"><div class="sheet"><div class="big">⚠️</div><h2 data-t="popT"></h2><p data-t="popB"></p>
#  <button id="popb" onclick="goPick()"></button><button class="ghost wide" onclick="closePop()" data-t="cancel"></button></div></div>
# <div id="sa" class="ov"><div class="sheet" id="sas"><div class="big" id="sai">🔔</div><h2 id="sat"></h2><p id="sap"></p>
#  <button id="sab1"></button><button class="ghost wide" id="sab2" onclick="closeSA()"></button></div></div>
# <div id="rm" class="ov"><div class="sheet blood"><div class="big">😡</div><h2 id="rmt"></h2><p id="rmp"></p>
#  <textarea id="rmx" maxlength="1200" oninput="rmCheck()" data-tp="rmPh"></textarea>
#  <div class="wcbar"><span id="rmc" class="wcn bad"></span><span id="rmh"></span></div>
#  <div class="rpic"><img id="rmi" alt="" hidden><button id="rmf" class="soft" onclick="$('fl1').click()"></button></div>
#  <div class="brow"><button class="soft" onclick="closeRM()" data-t="cancel"></button><button id="rms" class="bloodb" onclick="submitLate()" data-t="rmSend"></button></div></div></div>
# <div id="vw" class="ov" onclick="if(event.target===this)closeView()"><div class="vbox"><button class="x" onclick="closeView()">✕</button>
#  <div class="vimg"><img id="vimg" alt=""></div><div class="vp" id="vp"></div></div></div>
# <div id="up"></div>
# <div id="fl" class="ov" style="flex-direction:column;text-align:center"><img id="flimg" alt=""><h2 id="fltx"></h2></div>
# <script>window.CFG=__CFG__;</script>
# <script>
# "use strict";
# const CFG=window.CFG,$=id=>document.getElementById(id),app=$("app");
# const ls={g:k=>{try{return localStorage.getItem(k)}catch(e){return null}},s:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}},d:k=>{try{localStorage.removeItem(k)}catch(e){}}};
# let LANG=ls.g("lang")==="en"?"en":"hi";

# /* ---------- 52 random swagat sandesh ---------- */
# const GREET=[["🌸 नमस्ते! आज का दिन शानदार हो","🌸 Namaste! Have a wonderful day"],["🙏 स्वागत है! सेहत ही असली दौलत है","🙏 Welcome! Health is the real wealth"],
# ["🥗 अच्छा खाओ, खुश रहो!","🥗 Eat well, stay happy!"],["☀️ नई सुबह, नई ऊर्जा — चलिए शुरू करें","☀️ New morning, new energy — let's begin"],
# ["💪 हर थाली सेहत की ओर एक कदम","💪 Every plate is a step towards health"],["🍛 घर का खाना, सबसे प्यारा खाना","🍛 Home food is the best food"],
# ["🌿 हरी सब्ज़ियाँ, खुशहाल ज़िंदगी","🌿 Green veggies, happy life"],["😊 मुस्कुराइए, आप सही राह पर हैं","😊 Smile, you are on the right track"],
# ["🌼 स्वागत है! आज भी समय पर फोटो डालें","🌼 Welcome! Upload on time today too"],["🍎 रोज़ एक फल, सेहत हर पल","🍎 A fruit a day keeps you healthy all the way"],
# ["🔥 आपकी मेहनत रंग ला रही है","🔥 Your effort is paying off"],["💧 पानी पिएँ, ताज़गी पाएँ","💧 Drink water, stay fresh"],
# ["🌞 सुप्रभात! नाश्ता मत छोड़िए","🌞 Good morning! Don't skip breakfast"],["🍲 संतुलित आहार, स्वस्थ परिवार","🍲 Balanced diet, healthy family"],
# ["✨ छोटी आदतें, बड़े बदलाव","✨ Small habits, big changes"],["🏆 आज भी चैंपियन बनिए!","🏆 Be a champion today too!"],
# ["🌈 खुश मन, स्वस्थ तन","🌈 Happy mind, healthy body"],["🥕 रंग-बिरंगी थाली, सेहत निराली","🥕 Colourful plate, great health"],
# ["🙌 फिर से स्वागत है!","🙌 Welcome back!"],["🍵 एक कप सुकून और ढेर सारी ऊर्जा","🍵 A cup of calm and lots of energy"],
# ["🌻 आपका दिन मंगलमय हो","🌻 Wishing you a blessed day"],["🥦 सेहत से बड़ा कोई धन नहीं","🥦 No wealth is greater than health"],
# ["⭐ आप शानदार कर रहे हैं, जारी रखिए","⭐ You're doing great, keep going"],["🍚 समय पर खाना, सेहत का खज़ाना","🍚 Eating on time is a treasure of health"],
# ["🎯 आज का लक्ष्य: चारों भोजन पूरे","🎯 Today's goal: all four meals done"],["🌙 शुभ संध्या! दिन की थकान भूलिए","🌙 Good evening! Leave the day's tiredness behind"],
# ["💚 अपने शरीर से प्यार कीजिए","💚 Love your body"],["🍋 ताज़गी भरा स्वागत!","🍋 A refreshing welcome!"],
# ["🧘 धीरे खाइए, अच्छे से चबाइए","🧘 Eat slowly, chew well"],["🎉 स्वागत है! आज का दिन आपका है","🎉 Welcome! Today is your day"],
# ["🌾 अन्न का सम्मान, सेहत का वरदान","🌾 Respect food, be blessed with health"],["🫶 आपकी सेहत हमारी प्राथमिकता","🫶 Your health is our priority"],
# ["🍇 मीठा कम, फल ज़्यादा","🍇 Less sugar, more fruit"],["🚀 चलिए, आज भी रिकॉर्ड बनाते हैं","🚀 Let's set a record today too"],
# ["🌺 नमस्कार! सब कुशल मंगल?","🌺 Hello! Hope all is well"],["🥣 अच्छी शुरुआत, आधी जीत","🥣 A good start is half the win"],
# ["💫 हर दिन बेहतर, हर थाली बेहतर","💫 Better every day, better every plate"],["🍅 ताज़ा खाइए, तंदुरुस्त रहिए","🍅 Eat fresh, stay fit"],
# ["🌤️ आज का मौसम भी आपकी तरह खुशनुमा","🌤️ The weather is as cheerful as you"],["👏 नियमितता ही सफलता की कुंजी है","👏 Consistency is the key to success"],
# ["🥜 थोड़ा खाइए, पर सही खाइए","🥜 Eat a little, but eat right"],["🌱 आज एक अच्छी आदत और जोड़िए","🌱 Add one more good habit today"],
# ["😇 सुकून भरा भोजन, सुकून भरा मन","😇 Peaceful meal, peaceful mind"],["🍽️ आपकी थाली का इंतज़ार है!","🍽️ We're waiting for your plate!"],
# ["🌄 हर सुबह एक नया मौका","🌄 Every morning is a new chance"],["💐 स्वागत है — खुश रहिए, स्वस्थ रहिए","💐 Welcome — stay happy, stay healthy"],
# ["🥇 अनुशासन ही असली ताकत है","🥇 Discipline is the real strength"],["🍊 विटामिन भरपूर, थकान दूर","🍊 Full of vitamins, no more tiredness"],
# ["🤗 आपको देखकर अच्छा लगा!","🤗 Good to see you!"],["🪔 शुभ दिन! सेहत और खुशियाँ साथ रहें","🪔 Have a good day! Health and happiness to you"],
# ["🥥 सादा खाना, ऊँचे विचार","🥥 Simple food, high thinking"],["🌟 आज भी समय पर, हमेशा की तरह!","🌟 On time today, as always!"]];
# const GI=Math.floor(Math.random()*GREET.length),greetTxt=()=>GREET[GI][LANG==="hi"?0:1];

# /* ---------- poori site: Hindi ya English ---------- */
# const T={hi:{app:"दैनिक आहार फोटो",loading:"लोड हो रहा है…",locating:"लोकेशन जाँची जा रही है…",
#  nfTitle:"पेज नहीं मिला",nfSub:"यह पेज अभी उपलब्ध नहीं है।",noRefresh:"कृपया बार-बार रिफ्रेश करने की कोशिश न करें",
#  srvErr:"सर्वर से कनेक्ट नहीं हो पा रहा",dataErr:"डेटा लोड नहीं हुआ",tryLater:"थोड़ी देर बाद फिर कोशिश करें।",
#  tag:"दैनिक भोजन ट्रैकिंग प्लेटफ़ॉर्म",desc:"स्वस्थ आदतें रोज़ के छोटे-छोटे कदमों से बनती हैं। नाश्ते से रात के खाने तक, हर भोजन का साफ़ और सुरक्षित रिकॉर्ड — समय पर रिमाइंडर, आसान अपलोड और पिछले 30 दिनों की हिस्ट्री, सब एक जगह।",
#  f1:"चार भोजन की ट्रैकिंग — नाश्ता, दोपहर, शाम और रात",f2:"हर भोजन पर लाइव टाइमर और रिमाइंडर",f3:"हर फोटो पर एडमिन की टिप्पणी",f4:"मोबाइल और कंप्यूटर, दोनों पर तेज़",
#  k1:"भोजन / दिन",k2:"फोटो / भोजन",k3:"दिन हिस्ट्री",lgHead:"लॉगिन",welcome:"स्वागत है 👋",lgSub:"आगे बढ़ने के लिए अपना एक्सेस कोड दर्ज करें।",
#  codeLbl:"एक्सेस कोड",lgBtn:"🔐 लॉगिन करें",lgNote:"कोड गोपनीय है — किसी के साथ साझा न करें। लॉगिन 30 दिन तक याद रहेगा।",
#  sec1:"🔒 एन्क्रिप्टेड",sec2:"📍 लोकेशन सुरक्षित",sec3:"⚡ तेज़",lgOk:"✅ लॉगिन सफल",lgFail:"❌ गलत कोड",left:n=>`${n} कोशिश बाकी`,noResp:"❌ सर्वर से जवाब नहीं मिला",
#  user:"👤 यूज़र",admin:"👑 एडमिन",adminShort:"एडमिन",logout:"बाहर",locOk:"लोकेशन सत्यापित ✅",
#  tToday:"आज",tHist:"हिस्ट्री",tDash:"डैशबोर्ड",tPhotos:"फोटो",
#  breakfast:"नाश्ता",lunch:"दोपहर का खाना",snack:"शाम का नाश्ता",dinner:"रात का खाना",
#  range:(a,b)=>`${a}–${b} फोटो`,minLbl:n=>`न्यूनतम ${n}`,startsIn:"⏰ शुरू होने में",left2:"⏳ बाकी समय",graceLeft:"😡 अतिरिक्त समय बाकी",ended:"🔒 समय समाप्त",
#  noPhoto:"अभी कोई फोटो नहीं",addBtn:n=>`📷 फोटो चुनें (${n} और जा सकती हैं)`,full:"✅ सीमा पूरी (5/5)",soon:"⏳ अपलोड जल्द शुरू होगा",closed:"🔒 अपलोड बंद",
#  lateBtn:"😡 देर से 1 फोटो जोड़ें (कारण ज़रूरी)",lateUsed:"😡 देर वाली फोटो जमा हो चुकी",need:"ज़रूरी",opt:"वैकल्पिक",late:"देर से",staged:"सेव नहीं",
#  replace:"🔄",del:"🗑",cmt:"💬",graceBan:(g,w)=>`समय खत्म! अब सिर्फ ${g} मिनट का अतिरिक्त समय — केवल 1 फोटो, कारण के साथ (कम से कम ${w} शब्द)।`,
#  notes:"💬 एडमिन की टिप्पणी",
#  trSel:"चुनी गई",trSaved:"सेव हुई",trNeed:"और ज़रूरी",trCan:"और जा सकती",
#  trMsgNeed:(k,mn)=>`❗ कम से कम ${mn} फोटो ज़रूरी — ${k} और चुनें, तभी सबमिट होगा`,trMsgOk:n=>`✅ तैयार! ${n} फोटो सबमिट करें`,
#  trMore:"➕ और चुनें",trSubmit:n=>`✅ ${n} फोटो सबमिट करें`,trClear:"सब हटाएँ",maxMsg:n=>`❌ अधिकतम ${n} फोटो ही हो सकती हैं`,
#  minMsg:(k,mn)=>`❌ कम से कम ${mn} फोटो ज़रूरी हैं — अभी ${k} और चुनें`,trimMsg:n=>`⚠️ सिर्फ ${n} फोटो और जोड़ सकते हैं — बाकी हटा दी गईं`,
#  remNeed:(n,mn,c,mins)=>`❗ ${n}: अपलोड का समय चालू है — कम से कम ${mn} फोटो चाहिए (${c} हुईं), ${mins} मिनट बाकी।`,
#  remMiss:(n,mn)=>`🚫 ${n}: समय निकल गया, ज़रूरी ${mn} फोटो पूरी नहीं हुईं।`,remNext:(n,a,b)=>`🔔 अगला भोजन: ${n} — ${a} से ${b}`,
#  sToday:"आज की फोटो",sMeals:"पूरे भोजन",sStreak:"लगातार दिन",sLate:"देर से",sCmt:"टिप्पणियाँ",
#  popT:"ज़रूरी सूचना",popB:"कृपया सेल्फी या कोई भी निजी फोटो अपलोड न करें। केवल खाने की थाली / डिश की साफ़ फोटो चुनें। फोटो पहले प्रीव्यू में आएँगी — सबमिट करने पर ही सेव होंगी।",
#  popBtn:"✅ समझ गया — फोटो चुनें",popWait:n=>`⏳ ${n} सेकंड…`,cancel:"रद्द करें",
#  saStart:n=>`${n} का समय शुरू हो गया!`,saStartP:(c,mn,mx)=>`${c} तक कम से कम ${mn} और अधिकतम ${mx} फोटो सबमिट करें। सिर्फ खाने की फोटो डालें।`,
#  saGrace:n=>`${n} का समय खत्म!`,saGraceP:(g,w)=>`अब ${g} मिनट का अतिरिक्त समय है — सिर्फ 1 फोटो, कम से कम ${w} शब्दों के कारण के साथ।`,
#  saAdd:"📷 अभी फोटो चुनें",saLater:"बाद में",saOk:"ठीक है",
#  rmT:n=>`${n} — देर से फोटो`,rmP:w=>`देर होने का कारण हिंदी या English में लिखें (कम से कम ${w} शब्द)। सही कारण के बिना फोटो सेव नहीं होगी।`,
#  rmPh:"यहाँ कारण लिखें… / Write your reason here…",wc:(n,w)=>`${n}/${w} शब्द`,wMore:k=>`${k} शब्द और लिखें`,wRep:"एक ही शब्द बार-बार न लिखें",
#  wJunk:"सही शब्दों में कारण लिखें",wLong:"कारण बहुत लंबा है",wOk:"✅ कारण मान्य है",wPic:"📷 अब फोटो चुनें",rmPick:"📷 फोटो चुनें",rmChange:"🔄 दूसरी फोटो",rmSend:"😡 कारण सहित भेजें",
#  saving:(i,n)=>`⏳ ${n} फोटो सेव हो रही हैं… (${i}/${n} तैयार)`,saved:n=>`✅ ${n} फोटो सेव हो गई`,replaced:"✅ फोटो बदल दी गई",deleted:"🗑 फोटो हटा दी गई",
#  delQ:"क्या आप यह फोटो हटाना चाहते हैं?",onlyImg:"❌ सिर्फ फोटो चुनें",uploadOff:"⏰ इस समय अपलोड बंद है",prepFail:"❌ यह फोटो पढ़ी नहीं जा सकी",
#  vReason:"😡 देर का कारण",vCm:"💬 टिप्पणियाँ",vNoCm:"अभी कोई टिप्पणी नहीं",vPh:"टिप्पणी लिखें… (यूज़र को दिखेगी)",vSend:"भेजें",
#  cAdded:"💬 टिप्पणी जोड़ दी गई",cDel:"टिप्पणी हटा दी गई",newCm:n=>`💬 एडमिन ने ${n} नई टिप्पणी की है`,
#  hTitle:"🗂️ पिछले 30 दिनों की हिस्ट्री",hLoad:"⏳ हिस्ट्री लोड हो रही है…",hEmpty:"अभी कोई पिछला रिकॉर्ड नहीं है",hDays:"दिन का रिकॉर्ड",hTot:"कुल फोटो",photos:n=>`${n} फोटो`,
#  dToday:"🖼️ आज की सभी फोटो",uToday:"📤 आज के भोजन",schT:"⏰ आज का शेड्यूल",d7:"📅 पिछले 7 दिन (पूरे भोजन)",alogT:"🔔 अलर्ट (आज)",alogE:"अभी कोई अलर्ट नहीं",
#  notifOn:"🔔 नोटिफिकेशन चालू करें",refresh:"🔄 रिफ्रेश",refreshed:"✅ ताज़ा हो गया",
#  stUp:"आने वाला",stPre:"जल्द शुरू",stLive:"चालू",stGrace:"😡 अतिरिक्त समय",stOk:"✅ पूरा",stMiss:"❌ अधूरा",
#  aPre:n=>`⏰ ${n} 10 मिनट में शुरू होगा`,aStart:(n,mn,mx)=>`🔔 ${n} का समय शुरू — यूज़र को ${mn}–${mx} फोटो डालनी हैं`,
#  aEnd:(n,c,mn,g)=>`⌛ ${n} का समय खत्म — ${c}/${mn} फोटो। ${g} मिनट का अतिरिक्त समय शुरू`,aFinal:(n,c,ok)=>`${ok?"✅":"❌"} ${n} बंद — कुल ${c} फोटो${ok?"":" (अधूरा)"}`,
#  aLive:(n,c,mn)=>`🟢 ${n} अभी चालू है — ${c}/${mn} फोटो`,newPhoto:n=>`📸 नई फोटो आई: ${n}`,aTitle:"📢 एडमिन अलर्ट",
#  E_LOCATION:"🚫 यह लोकेशन मान्य नहीं है, फोटो सेव नहीं हुई",E_TIME:"⏰ अपलोड का समय समाप्त हो चुका है",E_MAX:"❌ इस भोजन में अधिकतम 5 फोटो ही हो सकती हैं",
#  E_MINREQ:"❌ कम से कम 3 फोटो एक साथ सबमिट करें",E_NOPIC:"❌ पहले फोटो चुनें",E_EXPIRED:"❌ अब इस फोटो में बदलाव नहीं हो सकता",E_TOOBIG:"❌ फोटो बहुत बड़ी है",
#  E_NOTIMG:"❌ सिर्फ फोटो अपलोड करें",E_CLOSED:"⏰ अभी साइट बंद है",E_SESSION:"🔐 सेशन खत्म, पेज दोबारा खोलें",E_DENIED:"🔒 यह काम आपके लिए अनुमत नहीं है",
#  E_FAIL:"❌ सेव नहीं हो सका, फिर कोशिश करें",E_DECRYPT:"⚠️ फोटो पढ़ी नहीं जा सकी",E_NOTFOUND:"⚠️ फोटो नहीं मिली",E_RSHORT:"❌ कारण कम से कम 20 शब्दों का होना चाहिए",
#  E_RSPAM:"❌ कारण सही शब्दों में लिखें (एक ही शब्द बार-बार नहीं)",E_RLONG:"❌ कारण बहुत लंबा है",E_LATEUSED:"❌ देर से सिर्फ 1 फोटो डाल सकते हैं",E_CEMPTY:"❌ टिप्पणी खाली है",E_LOCKED:"🔒 लॉक"},
# en:{app:"Daily Diet Photo",loading:"Loading…",locating:"Checking location…",
#  nfTitle:"Page not found",nfSub:"This page is not available right now.",noRefresh:"Please don't try to refresh again and again",
#  srvErr:"Can't connect to the server",dataErr:"Couldn't load data",tryLater:"Please try again in a little while.",
#  tag:"Daily Meal Tracking Platform",desc:"Healthy habits are built with small daily steps. A clean, secure record of every meal from breakfast to dinner — on-time reminders, easy uploads and 30 days of history, all in one place.",
#  f1:"Four meals tracked — breakfast, lunch, snack and dinner",f2:"Live timer and reminder for every meal",f3:"Admin comments on every photo",f4:"Fast on both mobile and computer",
#  k1:"meals / day",k2:"photos / meal",k3:"days history",lgHead:"Login",welcome:"Welcome 👋",lgSub:"Enter your access code to continue.",
#  codeLbl:"Access code",lgBtn:"🔐 Log in",lgNote:"Your code is private — never share it. Login is remembered for 30 days.",
#  sec1:"🔒 Encrypted",sec2:"📍 Location locked",sec3:"⚡ Fast",lgOk:"✅ Login successful",lgFail:"❌ Wrong code",left:n=>`${n} attempts left`,noResp:"❌ No response from server",
#  user:"👤 User",admin:"👑 Admin",adminShort:"Admin",logout:"Logout",locOk:"Location verified ✅",
#  tToday:"Today",tHist:"History",tDash:"Dashboard",tPhotos:"Photos",
#  breakfast:"Breakfast",lunch:"Lunch",snack:"Evening snack",dinner:"Dinner",
#  range:(a,b)=>`${a}–${b} photos`,minLbl:n=>`min ${n}`,startsIn:"⏰ Starts in",left2:"⏳ Time left",graceLeft:"😡 Extra time left",ended:"🔒 Time over",
#  noPhoto:"No photos yet",addBtn:n=>`📷 Choose photos (${n} more allowed)`,full:"✅ Limit reached (5/5)",soon:"⏳ Upload opens soon",closed:"🔒 Upload closed",
#  lateBtn:"😡 Add 1 late photo (reason required)",lateUsed:"😡 Late photo already submitted",need:"Required",opt:"Optional",late:"Late",staged:"Not saved",
#  replace:"🔄",del:"🗑",cmt:"💬",graceBan:(g,w)=>`Time is over! Only ${g} minutes of extra time — just 1 photo, with a reason (at least ${w} words).`,
#  notes:"💬 Admin comments",
#  trSel:"Selected",trSaved:"Saved",trNeed:"Still needed",trCan:"Can add",
#  trMsgNeed:(k,mn)=>`❗ At least ${mn} photos required — choose ${k} more to submit`,trMsgOk:n=>`✅ Ready! Submit ${n} photos`,
#  trMore:"➕ Add more",trSubmit:n=>`✅ Submit ${n} photos`,trClear:"Clear all",maxMsg:n=>`❌ Maximum ${n} photos allowed`,
#  minMsg:(k,mn)=>`❌ At least ${mn} photos are required — choose ${k} more`,trimMsg:n=>`⚠️ Only ${n} more photos allowed — extra ones removed`,
#  remNeed:(n,mn,c,mins)=>`❗ ${n}: upload time is on — at least ${mn} photos needed (${c} done), ${mins} min left.`,
#  remMiss:(n,mn)=>`🚫 ${n}: time passed, the required ${mn} photos were not completed.`,remNext:(n,a,b)=>`🔔 Next meal: ${n} — ${a} to ${b}`,
#  sToday:"Photos today",sMeals:"Meals done",sStreak:"Day streak",sLate:"Late",sCmt:"Comments",
#  popT:"Important",popB:"Please don't upload selfies or any personal photo. Choose only a clear photo of the food plate / dish. Photos first appear in a preview — they are saved only when you submit.",
#  popBtn:"✅ Got it — choose photos",popWait:n=>`⏳ ${n}s…`,cancel:"Cancel",
#  saStart:n=>`${n} time has started!`,saStartP:(c,mn,mx)=>`Submit at least ${mn} and at most ${mx} photos before ${c}. Food photos only.`,
#  saGrace:n=>`${n} time is over!`,saGraceP:(g,w)=>`You now have ${g} minutes of extra time — only 1 photo, with a reason of at least ${w} words.`,
#  saAdd:"📷 Choose photos now",saLater:"Later",saOk:"OK",
#  rmT:n=>`${n} — late photo`,rmP:w=>`Write the reason for the delay in Hindi or English (at least ${w} words). Without a proper reason the photo won't be saved.`,
#  rmPh:"यहाँ कारण लिखें… / Write your reason here…",wc:(n,w)=>`${n}/${w} words`,wMore:k=>`write ${k} more words`,wRep:"Don't repeat the same words",
#  wJunk:"Write the reason in real words",wLong:"Reason is too long",wOk:"✅ Reason is valid",wPic:"📷 Now choose a photo",rmPick:"📷 Choose photo",rmChange:"🔄 Change photo",rmSend:"😡 Submit with reason",
#  saving:(i,n)=>`⏳ Saving ${n} photos… (${i}/${n} ready)`,saved:n=>`✅ ${n} photos saved`,replaced:"✅ Photo replaced",deleted:"🗑 Photo deleted",
#  delQ:"Do you want to delete this photo?",onlyImg:"❌ Please choose photos only",uploadOff:"⏰ Upload is closed right now",prepFail:"❌ This photo could not be read",
#  vReason:"😡 Late reason",vCm:"💬 Comments",vNoCm:"No comments yet",vPh:"Write a comment… (visible to the user)",vSend:"Send",
#  cAdded:"💬 Comment added",cDel:"Comment deleted",newCm:n=>`💬 Admin added ${n} new comment(s)`,
#  hTitle:"🗂️ Last 30 days history",hLoad:"⏳ Loading history…",hEmpty:"No past records yet",hDays:"days recorded",hTot:"total photos",photos:n=>`${n} photos`,
#  dToday:"🖼️ All photos today",uToday:"📤 Today's meals",schT:"⏰ Today's schedule",d7:"📅 Last 7 days (meals done)",alogT:"🔔 Alerts (today)",alogE:"No alerts yet",
#  notifOn:"🔔 Turn on notifications",refresh:"🔄 Refresh",refreshed:"✅ Refreshed",
#  stUp:"Upcoming",stPre:"Opening soon",stLive:"Live",stGrace:"😡 Extra time",stOk:"✅ Done",stMiss:"❌ Missed",
#  aPre:n=>`⏰ ${n} starts in 10 minutes`,aStart:(n,mn,mx)=>`🔔 ${n} time started — user must upload ${mn}–${mx} photos`,
#  aEnd:(n,c,mn,g)=>`⌛ ${n} time over — ${c}/${mn} photos. ${g} min extra time started`,aFinal:(n,c,ok)=>`${ok?"✅":"❌"} ${n} closed — ${c} photos total${ok?"":" (incomplete)"}`,
#  aLive:(n,c,mn)=>`🟢 ${n} is live now — ${c}/${mn} photos`,newPhoto:n=>`📸 New photo: ${n}`,aTitle:"📢 Admin alert",
#  E_LOCATION:"🚫 This location is not allowed, photo not saved",E_TIME:"⏰ Upload time is over",E_MAX:"❌ Maximum 5 photos allowed for this meal",
#  E_MINREQ:"❌ Submit at least 3 photos together",E_NOPIC:"❌ Choose photos first",E_EXPIRED:"❌ This photo can't be changed anymore",E_TOOBIG:"❌ Photo is too large",
#  E_NOTIMG:"❌ Upload photos only",E_CLOSED:"⏰ Site is closed right now",E_SESSION:"🔐 Session over, please reopen the page",E_DENIED:"🔒 Not allowed for you",
#  E_FAIL:"❌ Couldn't save, please try again",E_DECRYPT:"⚠️ Photo could not be read",E_NOTFOUND:"⚠️ Photo not found",E_RSHORT:"❌ Reason must be at least 20 words",
#  E_RSPAM:"❌ Write the reason in proper words (no repeating)",E_RLONG:"❌ Reason is too long",E_LATEUSED:"❌ Only 1 late photo allowed",E_CEMPTY:"❌ Comment is empty",E_LOCKED:"🔒 Locked"}};
# function t(k,...a){const v=(T[LANG]&&T[LANG][k]!==undefined)?T[LANG][k]:T.hi[k];return typeof v==="function"?v(...a):(v===undefined?k:v)}
# const errT=c=>t("E_"+(c&&T.hi["E_"+c]?c:"FAIL"));
# const ICO={breakfast:"🥣",lunch:"🍛",snack:"🍪",dinner:"🍽️"};
# const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
# const SVG_OK='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#16a34a"/><circle cx="100" cy="100" r="78" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="4"/><path d="M56 104l30 30 60-68" fill="none" stroke="#fff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/></svg>';
# const SVG_NO='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#d32f2f"/><rect x="62" y="92" width="76" height="58" rx="10" fill="#fff"/><path d="M76 92V76a24 24 0 0148 0v16" fill="none" stroke="#fff" stroke-width="12"/><path d="M90 108l20 26M110 108l-20 26" stroke="#d32f2f" stroke-width="9" stroke-linecap="round"/></svg>';
# const svgUri=s=>"data:image/svg+xml;utf8,"+encodeURIComponent(s);
# const PIC_OK=CFG.granted||svgUri(SVG_OK),PIC_NO=CFG.denied||svgUri(SVG_NO);

# /* ---------- server time (phone ki galat ghadi ka asar nahi) ---------- */
# let OFF=0;const now=()=>Date.now()+OFF;const setOff=ts=>{if(ts)OFF=ts-Date.now()};
# const IFMT=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
# function ss(){const p=IFMT.formatToParts(new Date(now()));const g=x=>+p.find(q=>q.type===x).value;return(g("hour")%24)*3600+g("minute")*60+g("second")}
# const mm=()=>Math.floor(ss()/60),p2=n=>String(n).padStart(2,"0");
# const dayPart=h=>h<4?"रात":h<12?"सुबह":h<16?"दोपहर":h<19?"शाम":"रात";
# function fmt(m){const h=Math.floor(m/60)%24,h12=h%12||12;return LANG==="hi"?`${dayPart(h)} ${h12}:${p2(m%60)}`:`${h12}:${p2(m%60)} ${h<12?"AM":"PM"}`}
# function clock(){const s=ss(),h=Math.floor(s/3600),h12=h%12||12,r=`${h12}:${p2(Math.floor(s%3600/60))}:${p2(s%60)}`;return LANG==="hi"?`${dayPart(h)} ${r}`:`${r} ${h<12?"AM":"PM"}`}
# const hms=s=>{s=Math.max(0,s);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=s%60;return(h?h+":"+p2(m):m)+":"+p2(x)};
# const sal=m=>LANG==="hi"?(m<720?"🌅 सुप्रभात":m<1020?"☀️ शुभ दोपहर":m<1260?"🌇 शुभ संध्या":"🌙 शुभ रात्रि"):(m<720?"🌅 Good morning":m<1020?"☀️ Good afternoon":m<1260?"🌇 Good evening":"🌙 Good night");
# const LOC=()=>LANG==="hi"?"hi-IN":"en-IN";
# const dateStr=()=>new Date(now()).toLocaleDateString(LOC(),{timeZone:"Asia/Kolkata",weekday:"long",day:"numeric",month:"long",year:"numeric"});
# const dayLbl=d=>new Date(d+"T12:00:00Z").toLocaleDateString(LOC(),{weekday:"short",day:"numeric",month:"short",year:"numeric"});
# const dayShort=d=>d?new Date(d+"T12:00:00Z").toLocaleDateString(LOC(),{day:"numeric",month:"short"}):"";

# /* ---------- ECDH(P-256) + AES-256-GCM ---------- */
# const enc=s=>new TextEncoder().encode(s),dec=b=>new TextDecoder().decode(b);
# const b64e=u=>{u=new Uint8Array(u);let s="";for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s)};
# const b64d=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
# let SPUB=null;
# async function srvPub(){if(!SPUB){const j=await (await fetch("/api/pub",{cache:"no-store"})).json();setOff(j.ts);
#   SPUB=await crypto.subtle.importKey("raw",b64d(j.pub),{name:"ECDH",namedCurve:"P-256"},false,[])}return SPUB}
# async function call(route,obj){
#   const kp=await crypto.subtle.generateKey({name:"ECDH",namedCurve:"P-256"},true,["deriveBits"]);
#   const bits=await crypto.subtle.deriveBits({name:"ECDH",public:await srvPub()},kp.privateKey,256);
#   const hk=await crypto.subtle.importKey("raw",bits,"HKDF",false,["deriveKey"]);
#   const key=await crypto.subtle.deriveKey({name:"HKDF",hash:"SHA-256",salt:new Uint8Array(0),info:enc("dietphoto-v1")},hk,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
#   const iv=crypto.getRandomValues(new Uint8Array(12));obj.ts=Math.floor(now()/1000);
#   const ct=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:enc(route)},key,enc(JSON.stringify(obj)));
#   const epk=await crypto.subtle.exportKey("raw",kp.publicKey);
#   const r=await fetch("/api/x/"+route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({e:b64e(epk),n:b64e(iv),c:b64e(ct)})});
#   let j;try{j=await r.json()}catch(e){throw new Error("net")}
#   if(!j.c)throw new Error(j.err||"bad");
#   return JSON.parse(dec(await crypto.subtle.decrypt({name:"AES-GCM",iv:b64d(j.n),additionalData:enc("r:"+route)},key,b64d(j.c))));
# }

# /* ---------- state ---------- */
# const S={tok:"",tn:"",role:"none",all:false,win:[],gal:[],day:"",lat:0,lng:0,tab:"today",hist:null,open:new Set(),al:new Set(),
#   lastPh:{},alog:[],ids:null,stage:{},screen:"load",vid:null};
# let act=null,busy=false,timers=[],RA=null;
# function dev(){let d=ls.g("dev");if(!d){d=(crypto.randomUUID?crypto.randomUUID():String(Math.random()).slice(2)+Date.now());ls.s("dev",d)}return d}
# function fp(){try{const s=screen;return[Math.min(s.width,s.height),Math.max(s.width,s.height),s.colorDepth,Math.round((window.devicePixelRatio||1)*100),
#   Intl.DateTimeFormat().resolvedOptions().timeZone,navigator.hardwareConcurrency||0,navigator.maxTouchPoints||0,navigator.platform||""].join("|")}catch(e){return "x"}}
# const getPos=(to)=>new Promise((res,rej)=>navigator.geolocation?navigator.geolocation.getCurrentPosition(res,rej,{enableHighAccuracy:true,timeout:to||15000,maximumAge:30000}):rej(new Error("nogeo")));
# function toast(msg,cls){const b=$("toasts"),d=document.createElement("div");d.className="alert "+(cls||"");d.textContent=msg;b.prepend(d);setTimeout(()=>d.remove(),6500);while(b.children.length>4)b.lastChild.remove()}
# function reloadGuard(){try{const n=Date.now();let r=JSON.parse(ls.g("rg")||"null");if(!r||n>r.exp)r={n:0,exp:n+CFG.rwin*60000};r.n++;ls.s("rg",JSON.stringify(r));return r.n>CFG.rmax}catch(e){return false}}
# function phaseOf(m,w){if(m>=w.o-w.pre&&m<w.o)return"pre";if(m>=w.o&&m<w.c)return"live";if(m>=w.c&&m<w.c+w.grace)return"grace";return m<w.o?"up":"done"}
# const siteOpen=m=>S.all||S.win.some(w=>{const p=phaseOf(m,w);return p==="pre"||p==="live"||p==="grace"});
# function cdInfo(w,s){const m=Math.floor(s/60),ph=phaseOf(m,w),o=w.o*60,c=w.c*60;
#   if(ph==="up"||ph==="pre")return{tone:ph==="pre"?"b":"up",txt:t("startsIn")+" "+hms(o-s),ph};
#   if(ph==="live")return{tone:s<o+1800?"g":(c-s<=600?"r":"y"),txt:t("left2")+" "+hms(c-s),ph};   // 30 min baad peela, aakhri 10 min laal
#   if(ph==="grace")return{tone:"blood",txt:t("graceLeft")+" "+hms(c+w.grace*60-s),ph};
#   return{tone:"x",txt:t("ended"),ph}}
# const mine=k=>S.gal.filter(g=>g.meal===k);
# const W=k=>S.win.find(x=>x.meal===k);

# /* ---------- language ---------- */
# function applyLang(){document.documentElement.lang=LANG;document.title=t("app");$("lb").textContent=LANG==="hi"?"EN":"हिं";
#   document.querySelectorAll("[data-t]").forEach(e=>e.textContent=t(e.dataset.t));
#   document.querySelectorAll("[data-tp]").forEach(e=>e.placeholder=t(e.dataset.tp))}
# function toggleLang(){LANG=LANG==="hi"?"en":"hi";ls.s("lang",LANG);applyLang();
#   if(S.screen==="404")show404(S.nfR);else if(S.screen==="block")showBlock();else if(S.screen==="login")showLogin(true);
#   else if(S.screen==="main")render();else if(S.screen==="err")showErr(S.errK);else if(S.screen==="load")showLoading(S.loadK);
#   if($("rm").style.display==="flex"&&LATE){const w=W(LATE.meal);$("rmt").textContent=t("rmT",t(LATE.meal));$("rmp").textContent=t("rmP",w.words);rmCheck()}
#   if(S.vid){const it=findItem(S.vid);if(it)renderVP(it)}}
# new MutationObserver(()=>{const c=document.documentElement.className;if(/translated-(ltr|rtl)/.test(c)){document.documentElement.classList.remove("translated-ltr","translated-rtl");toast(LANG==="hi"?"🌐 भाषा बदलने के लिए ऊपर EN / हिं बटन दबाएँ":"🌐 Use the EN / हिं button to change language","info")}}).observe(document.documentElement,{attributes:true,attributeFilter:["class"]});

# /* ---------- simple screens ---------- */
# function closeAll(){["pop","sa","rm","vw","fl"].forEach(i=>$(i).style.display="none");$("up").style.display="none"}
# function stopAll(){timers.forEach(clearInterval);timers=[];closeAll()}
# function showLoading(k){S.screen="load";S.loadK=k;$("lb").hidden=false;app.innerHTML=`<div class="center"><div class="spin"></div><p class="mu">${t(k||"loading")}</p></div>`}
# function show404(refresh){stopAll();S.screen="404";S.nfR=!!refresh;document.body.classList.remove("blk");$("lb").hidden=false;
#   app.innerHTML=`<div class="center nf"><div class="nfg">${esc(greetTxt())}</div><div class="e404">404</div><h2>${t("nfTitle")}</h2><p class="mu">${t("nfSub")}</p><div class="nr">🙏 ${t("noRefresh")}</div></div>`}
# function showBlock(){stopAll();S.screen="block";document.body.classList.add("blk");$("lb").hidden=false;
#   app.innerHTML=`<div class="center nf"><div class="e404">404</div><h2>${t("nfTitle")}</h2><p class="mu">${t("nfSub")}</p><div class="nr">🙏 ${t("noRefresh")}</div></div>`}
# function showErr(k){stopAll();S.screen="err";S.errK=k;$("lb").hidden=false;app.innerHTML=`<div class="center"><h2>⚠️ ${t(k)}</h2><p class="mu">${t("tryLater")}</p></div>`}
# function flash(ok,msg,ms){return new Promise(r=>{const o=$("fl");o.className="ov"+(ok?"":" no");$("flimg").src=ok?PIC_OK:PIC_NO;$("fltx").textContent=msg;o.style.display="flex";setTimeout(()=>{o.style.display="none";r()},ms)})}

# /* ---------- access / session ---------- */
# async function doAccess(){const r=await call("access",{lat:S.lat,lng:S.lng,dev:dev(),fp:fp(),ltok:ls.g("lt")||""});setOff(r.ts);return r}
# function reauth(){if(RA)return RA;RA=(async()=>{try{
#     const pos=(await getPos()).coords;S.lat=pos.latitude;S.lng=pos.longitude;const r=await doAccess();
#     if(r.closed){r.blocked?showBlock():show404();return false}
#     S.tok=r.tok;S.tn=r.tn;S.all=r.all;
#     if(r.role!==S.role){if(r.role==="none"){ls.d("lt");S.role="none";showLogin();return false}S.role=r.role}
#     return true}catch(e){if(e&&(e.message==="db"||e.message==="net"))return false;show404();return false}
#   finally{setTimeout(()=>{RA=null},0)}})();return RA}
# async function api(route,obj){let r=await call(route,{...obj,tok:S.tok});
#   if(r&&r.ok===false&&r.err==="SESSION"&&await reauth())r=await call(route,{...obj,tok:S.tok});
#   if(r&&r.ts)setOff(r.ts);return r}

# /* ---------- login ---------- */
# function showLogin(keep){const v=keep&&$("cin")?$("cin").value:"";S.screen="login";document.body.classList.remove("blk");$("lb").hidden=false;
#   if(!keep){stopAll();timers=[setInterval(()=>{if(S.screen==="login")reauth()},60000)]}
#   app.innerHTML=`<div class="auth"><section class="brand">
#    <div class="logo">🥗</div><div class="gr">${esc(greetTxt())}</div>
#    <h1>${LANG==="hi"?`दैनिक आहार <span>फोटो</span>`:`Daily Diet <span>Photo</span>`}</h1><p class="tag">${t("tag")}</p><p class="desc">${t("desc")}</p>
#    <ul class="feat"><li>🍽️ <span>${t("f1")}</span></li><li>⏱️ <span>${t("f2")}</span></li><li>💬 <span>${t("f3")}</span></li><li>📱 <span>${t("f4")}</span></li></ul>
#    <div class="kpis"><div><b>4</b><span>${t("k1")}</span></div><div><b>3–5</b><span>${t("k2")}</span></div><div><b>30</b><span>${t("k3")}</span></div></div></section>
#    <section class="panelL"><div class="lg"><div class="lo">${t("lgHead")}</div><h2>${t("welcome")}</h2><p class="mu" style="margin:0">${t("lgSub")}</p>
#     <label for="cin">${t("codeLbl")}</label><input class="code" id="cin" type="password" autocomplete="off" placeholder="••••••" onkeydown="if(event.key==='Enter')doLogin()">
#     <button id="lbtn" onclick="doLogin()">${t("lgBtn")}</button><p class="note2">${t("lgNote")}</p>
#     <div class="secure"><span>${t("sec1")}</span><span>${t("sec2")}</span><span>${t("sec3")}</span></div></div></section></div>`;
#   $("cin").value=v;if(!keep)$("cin").focus()}
# async function doLogin(){const v=$("cin").value.trim();if(!v)return;const b=$("lbtn");b.disabled=true;let r;
#   try{r=await call("login",{tok:S.tok,code:v})}catch(e){b.disabled=false;return flash(false,t("noResp"),1800)}
#   if(r.ok){S.tok=r.tok;S.role=r.role;ls.s("lt",r.ltok);await flash(true,t("lgOk"),1300);return enter()}
#   if(r.err==="LOCKED"||r.locked)return showBlock();
#   if(r.err==="CLOSED")return show404();
#   if(r.err==="SESSION"){await reauth();if($("lbtn"))$("lbtn").disabled=false;return}
#   await flash(false,t("lgFail")+(r.left!=null?" · "+t("left",r.left):""),2200);
#   if($("cin")){b.disabled=false;$("cin").value="";$("cin").focus()}}
# function logout(){ls.d("lt");S.tok=S.tn;S.role="none";S.gal=[];S.hist=null;S.ids=null;S.alog=[];clearStage();IC.forEach(u=>URL.revokeObjectURL(u));IC.clear();showLogin()}

# /* ---------- data / images (sab DB se) ---------- */
# const IC=new Map();let q=[],run=0;
# const histIds=()=>S.hist?S.hist.flatMap(d=>d.items.map(i=>i.id)):[];
# function findItem(id){return S.gal.find(g=>g.id===id)||(S.hist||[]).flatMap(d=>d.items).find(i=>i.id===id)}
# async function loadData(first){const r=await api("data",{});if(!r||!r.ok)throw new Error((r&&r.err)||"FAIL");
#   const prev=S.ids;S.gal=r.gal;S.win=r.win;S.day=r.day;S.ids=new Set(r.gal.map(g=>g.id));
#   if(prev&&S.role==="admin")r.gal.filter(g=>!prev.has(g.id)).forEach(g=>{const x=t("newPhoto",t(g.meal));toast(x,"ok");logAlert(x)});
#   if(S.role==="user")checkNewComments(r.gal);
#   const keep=new Set([...S.ids,...histIds()]);IC.forEach((u,k)=>{if(!keep.has(k)){URL.revokeObjectURL(u);IC.delete(k)}})}
# async function loadHist(){try{const r=await api("history",{});if(r&&r.ok){S.hist=r.days;if(S.open.size===0&&S.hist.length)S.open.add(S.hist[0].day)}else S.hist=S.hist||[]}catch(e){S.hist=S.hist||[]}}
# function checkNewComments(items){let seen;try{seen=new Set(JSON.parse(ls.g("sc")||"[]"))}catch(e){seen=new Set()}
#   const ids=items.flatMap(i=>(i.cm||[]).map(c=>c.id));const nw=ids.filter(i=>!seen.has(i));
#   if(nw.length){toast(t("newCm",nw.length),"ok");nw.forEach(i=>seen.add(i));ls.s("sc",JSON.stringify([...seen].slice(-300)))}}
# function setImg(id,u){document.querySelectorAll('img[data-id="'+id+'"]').forEach(i=>{i.onload=()=>i.parentElement.classList.remove("sk");i.src=u})}
# function badImg(id,err){document.querySelectorAll('img[data-id="'+id+'"]').forEach(i=>{const c=i.parentElement;c.classList.remove("sk");c.classList.add("bad");c.setAttribute("data-msg",errT(err))})}
# function pump(){while(run<4&&q.length){const id=q.shift();run++;
#   api("img",{id}).then(r=>{if(!r.ok)return badImg(id,r.err);const u=URL.createObjectURL(new Blob([b64d(r.b)],{type:r.mime}));IC.set(id,u);setImg(id,u)})
#    .catch(()=>badImg(id,"FAIL")).finally(()=>{run--;pump()})}}
# function hydrate(){const need=new Set();document.querySelectorAll("img[data-id]").forEach(i=>{const id=i.dataset.id;IC.has(id)?setImg(id,IC.get(id)):need.add(id)});q=[...need];pump()}

# /* ---------- viewer (badi photo + kaaran + tippani) ---------- */
# async function view(id){const it=findItem(id);if(!it)return;S.vid=id;const v=$("vw"),im=$("vimg");
#   if(IC.has(id))im.src=IC.get(id);else im.removeAttribute("src");im.classList.add("ld");renderVP(it);v.style.display="flex";
#   try{const r=await api("img",{id,full:1});if(S.vid!==id)return;if(!r.ok)return toast(errT(r.err));
#     const u=URL.createObjectURL(new Blob([b64d(r.b)],{type:r.mime}));if(v.dataset.u)URL.revokeObjectURL(v.dataset.u);v.dataset.u=u;im.src=u;im.classList.remove("ld")}catch(e){}}
# function renderVP(it){const adm=S.role==="admin",cm=it.cm||[];
#   const list=cm.map(c=>`<div class="cmi"><div><b>👑 ${t("adminShort")}</b><time>${esc(c.t)}</time></div><p>${esc(c.x)}</p>${adm?`<button class="ghost xs" onclick="uncomment('${it.id}','${esc(c.id)}')">🗑</button>`:""}</div>`).join("")||`<p class="mu">${t("vNoCm")}</p>`;
#   $("vp").innerHTML=`<div class="vh">${ICO[it.meal]||""} <b>${t(it.meal)}</b> · ${dayShort(it.day)} · ${esc(it.t)}${it.late?`<span class="ltag in">😡 ${t("late")}</span>`:""}</div>
#    ${it.reason?`<div class="vr"><h4>${t("vReason")}</h4><p>${esc(it.reason)}</p></div>`:""}
#    <h4 style="margin:6px 0 8px">${t("vCm")} (${cm.length})</h4><div class="cml">${list}</div>
#    ${adm?`<div class="cmf"><textarea id="vc" maxlength="${CFG.cmax}" placeholder="${esc(t("vPh"))}"></textarea><button onclick="sendComment('${it.id}')">💬 ${t("vSend")}</button></div>`:""}`}
# function closeView(){const v=$("vw");v.style.display="none";if(v.dataset.u){URL.revokeObjectURL(v.dataset.u);v.dataset.u=""}$("vimg").removeAttribute("src");S.vid=null}
# async function refreshAll(){try{await loadData();if(S.hist)await loadHist()}catch(e){}if(!busy)render();if(S.vid){const it=findItem(S.vid);if(it)renderVP(it)}}
# async function sendComment(id){const x=$("vc").value.trim();if(!x)return toast(errT("CEMPTY"));
#   try{const r=await api("comment",{id,text:x});if(!r.ok)return toast(errT(r.err));toast(t("cAdded"),"ok");await refreshAll()}catch(e){toast(errT("FAIL"))}}
# async function uncomment(id,cid){try{const r=await api("uncomment",{id,cid});if(!r.ok)return toast(errT(r.err));toast(t("cDel"),"ok");await refreshAll()}catch(e){toast(errT("FAIL"))}}

# /* ---------- alerts ---------- */
# let AC=null;document.addEventListener("pointerdown",()=>{if(!AC)try{AC=new (window.AudioContext||window.webkitAudioContext)()}catch(e){}},{once:true});
# function beep(){try{if(!AC)return;const o=AC.createOscillator(),g=AC.createGain();o.frequency.value=880;g.gain.setValueAtTime(.0001,AC.currentTime);
#   g.gain.exponentialRampToValueAtTime(.3,AC.currentTime+.02);g.gain.exponentialRampToValueAtTime(.0001,AC.currentTime+.7);o.connect(g).connect(AC.destination);o.start();o.stop(AC.currentTime+.75)}catch(e){}}
# function notify(msg){try{if("Notification" in window&&Notification.permission==="granted")new Notification(t("app"),{body:msg})}catch(e){}}
# function vib(){try{navigator.vibrate&&navigator.vibrate([250,120,250])}catch(e){}}
# function askNotif(){try{Notification.requestPermission().then(()=>render())}catch(e){}}
# function logAlert(x){const s=ss();S.alog.push({t:`${p2(Math.floor(s/3600))}:${p2(Math.floor(s%3600/60))}`,x});if(S.alog.length>60)S.alog.shift()}
# function showSA(o){$("sas").className="sheet"+(o.blood?" blood":"");$("sai").textContent=o.icon||"🔔";$("sat").textContent=o.title;$("sap").textContent=o.text;
#   const b1=$("sab1");b1.className=o.blood?"bloodb":"";b1.textContent=o.act?o.act[0]:t("saOk");b1.onclick=()=>{closeSA();o.act&&o.act[1]()};
#   $("sab2").hidden=!o.act;$("sab2").textContent=t("saLater");$("sa").style.display="flex";vib();beep()}
# function closeSA(){$("sa").style.display="none"}
# function adminAlert(msg,blood){logAlert(msg);showSA({icon:blood?"😡":"📢",title:t("aTitle"),text:msg,blood});notify(msg);if(S.screen==="main"&&S.tab==="dash"&&!busy)render()}
# function userStart(w){const c=mine(w.meal).length;if(S.al.has(w.meal)||c>=w.max)return;S.al.add(w.meal);
#   showSA({icon:ICO[w.meal],title:t("saStart",t(w.meal)),text:t("saStartP",fmt(w.c),w.min,w.max),act:[t("saAdd"),()=>add(w.meal)]});notify(t("saStart",t(w.meal)))}
# function userGrace(w){const ms=mine(w.meal);if(S.al.has(w.meal+"g")||ms.length>=w.max||ms.some(x=>x.late))return;S.al.add(w.meal+"g");
#   showSA({blood:true,icon:"😡",title:t("saGrace",t(w.meal)),text:t("saGraceP",w.grace,w.words),act:[t("lateBtn"),()=>lateAdd(w.meal)]});notify(t("saGrace",t(w.meal)))}
# function onPhase(w,prev,ph){const n=t(w.meal),c=mine(w.meal).length;
#   if(S.role==="admin"){
#     if(ph==="pre")adminAlert(t("aPre",n));else if(ph==="live")adminAlert(t("aStart",n,w.min,w.max));
#     else if(ph==="grace")adminAlert(t("aEnd",n,c,w.min,w.grace),c<w.min);
#     else if(ph==="done"&&prev==="grace")adminAlert(t("aFinal",n,c,c>=w.min),c<w.min);
#   }else if(S.role==="user"){if(ph==="live")userStart(w);else if(ph==="grace"){clearStage(w.meal);userGrace(w)}else if(ph==="done")clearStage(w.meal)}}
# function initAlerts(){const m=mm();
#   if(S.role==="admin"){const lv=S.win.filter(w=>["live","grace"].includes(phaseOf(m,w)));lv.forEach(w=>logAlert(t("aLive",t(w.meal),mine(w.meal).length,w.min)));
#     if(lv.length)showSA({icon:"📢",title:t("aTitle"),text:lv.map(w=>t("aLive",t(w.meal),mine(w.meal).length,w.min)).join("\n")})}
#   else S.win.forEach(w=>{const ph=phaseOf(m,w);if(ph==="live"&&mine(w.meal).length<w.min)userStart(w);else if(ph==="grace")userGrace(w)})}

# /* ---------- tick: har second timer + rang + phase badlav ---------- */
# function tick(){if(S.screen!=="main")return;const s=ss(),m=Math.floor(s/60);
#   const ck=$("clk");if(ck)ck.textContent=clock();
#   if(!siteOpen(m))return show404();
#   let ch=false;S.win.forEach(w=>{const ph=phaseOf(m,w),pv=S.lastPh[w.meal];if(pv!==undefined&&pv!==ph){ch=true;onPhase(w,pv,ph)}S.lastPh[w.meal]=ph});
#   if(ch&&!busy)return render();
#   document.querySelectorAll(".cd[data-m]").forEach(e=>{const w=W(e.dataset.m);if(!w)return;const ci=cdInfo(w,s);e.className="cd "+ci.tone;e.textContent=ci.txt;
#     const card=e.closest("[data-card]");if(card)card.className=card.dataset.card+" t-"+ci.tone})}

# /* ---------- render ---------- */
# function header(m,adm){return `<header class="top"><div class="bm"><div class="lgo">🥗</div><div><b>${t("app")}</b><small>${sal(m)} · <span id="clk">${clock()}</span></small></div></div>
#   <div class="rt"><button class="ghost" onclick="toggleLang()">${LANG==="hi"?"EN":"हिं"}</button><span class="badge ${adm?"gold":""}">${adm?t("admin"):t("user")}</span><button class="ghost" onclick="logout()">${t("logout")}</button></div></header>`}
# function hero(m){const nx=S.win.find(w=>phaseOf(m,w)==="up");
#   return `<section class="hero"><div class="hg">${esc(greetTxt())}</div><div class="hd">📅 ${dateStr()} · 📍 ${t("locOk")}</div>${nx?`<div class="hn">${t("remNext",t(nx.meal),fmt(nx.o),fmt(nx.c))}</div>`:""}</section>`}
# const statBox=(i,v,l)=>`<div class="stat"><div class="si">${i}</div><b>${v}</b><span>${l}</span></div>`;
# function streak(){if(!S.hist||!S.day)return 0;const by={};S.hist.forEach(d=>{const c={};d.items.forEach(i=>c[i.meal]=(c[i.meal]||0)+1);by[d.day]=c});
#   const ok=c=>S.win.every(w=>(c[w.meal]||0)>=w.min);let n=0;const base=Date.parse(S.day+"T00:00:00Z");
#   for(let i=1;i<=30;i++){const d=new Date(base-i*864e5).toISOString().slice(0,10);if(by[d]&&ok(by[d]))n++;else break}
#   const tc={};S.gal.forEach(g=>tc[g.meal]=(tc[g.meal]||0)+1);return n+(ok(tc)?1:0)}
# const doneMeals=()=>S.win.filter(w=>mine(w.meal).length>=w.min).length;
# function render(){if(busy)return;const m=mm();if(!siteOpen(m))return show404();S.screen="main";$("lb").hidden=true;
#   const adm=S.role==="admin";
#   const tabs=adm?[["dash","📊",t("tDash")],["photos","🖼️",t("tPhotos")],["hist","🗂️",t("tHist")]]:[["today","🍽️",t("tToday")],["hist","🗂️",t("tHist")]];
#   const nav=`<nav class="tabs">${tabs.map(([k,i,l])=>`<button class="${S.tab===k?"on":""}" onclick="go('${k}')"><i>${i}</i><span>${l}</span></button>`).join("")}</nav>`;
#   const body=S.tab==="hist"?histView(adm):adm?(S.tab==="dash"?dashView(m):photosView(m)):userView(m);
#   app.innerHTML=`<div class="wrap">${header(m,adm)}${nav}<main>${body}</main></div>`;hydrate();tick()}
# function go(k){S.tab=k;render();window.scrollTo(0,0);if(k==="hist"||k==="dash")loadHist().then(()=>{if(S.screen==="main"&&S.tab===k&&!busy)render()})}
# function tg(day){S.open.has(day)?S.open.delete(day):S.open.add(day);render()}

# function userView(m){let rem="";
#   S.win.forEach(w=>{const c=mine(w.meal).length,n=t(w.meal),ph=phaseOf(m,w);
#     if(ph==="live"&&c<w.min)rem+=`<div class="alert">${t("remNeed",n,w.min,c,w.c-m)}</div>`;
#     else if(ph==="done"&&c<w.min)rem+=`<div class="alert">${t("remMiss",n,w.min)}</div>`});
#   return hero(m)+`<div class="stats">${statBox("📸",S.gal.length,t("sToday"))}${statBox("🍽️",doneMeals()+"/"+S.win.length,t("sMeals"))}${statBox("🔥",S.hist?streak():"…",t("sStreak"))}${statBox("😡",S.gal.filter(g=>g.late).length,t("sLate"))}</div>`+
#     rem+`<h2 class="sh">${t("uToday")}</h2><div class="meals">${S.win.map(w=>mealCard(w,m,false)).join("")}</div>`}
# function photosView(m){return `<h2 class="sh"><span>${t("dToday")}</span><button class="ghost" onclick="reload()">${t("refresh")}</button></h2><div class="meals">${S.win.map(w=>mealCard(w,m,true)).join("")}</div>`}
# async function reload(){try{await loadData();if(S.hist)await loadHist();render();toast(t("refreshed"),"ok")}catch(e){toast(errT("FAIL"))}}

# function cell(p,w,m,adm){const ph=phaseOf(m,w),edit=!adm&&(p.late?ph==="grace":ph==="live");
#   const acts=adm?`<div class="act"><button onclick="view('${p.id}')">💬</button><button class="dl" onclick="del('${p.id}')">🗑</button></div>`
#     :edit?`<div class="act"><button onclick="rep('${p.id}','${w.meal}')">🔄</button><button class="dl" onclick="del('${p.id}')">🗑</button></div>`:"";
#   return `<div class="cell sk${p.late?" lt":""}"><img data-id="${p.id}" alt="" onclick="view('${p.id}')"><span class="tm">${esc(p.t)}</span>${p.late?`<span class="ltag">😡 ${t("late")}</span>`:""}${(p.cm||[]).length?`<span class="cmb" onclick="view('${p.id}')">💬 ${p.cm.length}</span>`:""}${acts}</div>`}

# function mealCard(w,m,adm){const ms=mine(w.meal),c=ms.length,ph=phaseOf(m,w),ci=cdInfo(w,ss()),usr=!adm;
#   const stg=usr&&ph==="live"?(S.stage[w.meal]||[]):[],k=stg.length,late=ms.filter(x=>x.late).length;
#   const segs=Array.from({length:w.max},(_,i)=>`<i class="${i<c?"on":i<c+k?"st":""}${i===w.min-1?" mk":""}"></i>`).join("");
#   let cells=ms.map(p=>cell(p,w,m,adm)).join("");
#   cells+=stg.map((s,i)=>`<div class="cell stg"><img src="${s.url}" alt=""><span class="stag">${t("staged")}</span><button class="rmx" onclick="unstage('${w.meal}',${i})">✕</button></div>`).join("");
#   for(let i=c+k;i<w.max;i++){const req=i<w.min;
#     let go="",on="";if(usr&&ph==="live"){go=" go";on=`onclick="add('${w.meal}')"`}else if(usr&&ph==="grace"&&i===c&&!late){go=" go late";on=`onclick="lateAdd('${w.meal}')"`}
#     if(adm&&!req)continue;
#     cells+=`<div class="cell empty${req?" req":""}${go}" ${on}>＋<small>${req?t("need"):t("opt")}</small></div>`}
#   let foot="";
#   if(usr){
#     if(ph==="live"){
#       if(k){const tot=c+k,needK=Math.max(0,w.min-tot),canK=w.max-tot;
#         foot=`<div class="tray"><div class="tc"><div><b>${k}</b><span>${t("trSel")}</span></div><div><b>${c}</b><span>${t("trSaved")}</span></div>
#           <div class="${needK?"bad":"ok"}"><b>${needK}</b><span>${t("trNeed")}</span></div><div><b>${canK}</b><span>${t("trCan")}</span></div></div>
#           <div class="tmsg ${needK?"bad":"ok"}">${needK?t("trMsgNeed",needK,w.min):t("trMsgOk",k)}</div>
#           <div class="tb">${canK>0?`<button class="soft" onclick="add('${w.meal}')">${t("trMore")}</button>`:`<button class="soft" onclick="clearStage('${w.meal}');render()">${t("trClear")}</button>`}
#           <button class="${needK?"soft":"okb"}" onclick="submitStage('${w.meal}')">${t("trSubmit",k)}</button></div></div>`}
#       else foot=`<button ${c>=w.max?"disabled":""} onclick="add('${w.meal}')">${c>=w.max?t("full"):t("addBtn",w.max-c)}</button>`}
#     else if(ph==="grace")foot=`<div class="blood-ban"><span class="em">😡</span><span>${t("graceBan",w.grace,w.words)}</span></div>`+
#       (late||c>=w.max?`<button disabled>${c>=w.max?t("full"):t("lateUsed")}</button>`:`<button class="bloodb" onclick="lateAdd('${w.meal}')">${t("lateBtn")}</button>`);
#     else foot=`<button disabled>${ph==="pre"||ph==="up"?t("soon"):t("closed")}</button>`}
#   else if(ph==="grace")foot=`<div class="blood-ban"><span class="em">😡</span><span>${t("graceBan",w.grace,w.words)}</span></div>`;
#   const notes=ms.flatMap(p=>(p.cm||[]).map(x=>({p,x}))).slice(-4).map(o=>`<div class="note"><b>💬 ${esc(o.p.t)}</b>${esc(o.x.x)}</div>`).join("");
#   const body=cells?`<div class="grid3">${cells}</div>`:`<div class="empty-msg">${t("noPhoto")}</div>`;
#   return `<section class="meal t-${ci.tone}" data-card="meal"><div class="mh"><div class="ic">${ICO[w.meal]}</div><div class="mt"><h3>${t(w.meal)}</h3><small>⏰ ${fmt(w.o)} – ${fmt(w.c)} · ${t("range",w.min,w.max)}</small></div>
#     <div class="cnt ${c>=w.min?"ok":""}">${c}/${w.max}</div></div><div class="cd ${ci.tone}" data-m="${w.meal}">${ci.txt}</div>
#     <div class="segs">${segs}</div><div class="segl"><span>${c+k}/${w.max}</span><span>${t("minLbl",w.min)}</span></div>
#     ${body}${notes?`<div class="notes"><div class="mu" style="font-size:.8rem">${t("notes")}</div>${notes}</div>`:""}${foot}</section>`}

# function dashView(m){const s=ss();
#   const rows=S.win.map(w=>{const c=mine(w.meal).length,ci=cdInfo(w,s),ph=ci.ph;
#     const st=ph==="up"?["",t("stUp")]:ph==="pre"?["live",t("stPre")]:ph==="live"?["live",t("stLive")]:ph==="grace"?["blood",t("stGrace")]:c>=w.min?["ok",t("stOk")]:["bad",t("stMiss")];
#     return `<div class="srow t-${ci.tone}" data-card="srow"><div class="ic">${ICO[w.meal]}</div><div><b>${t(w.meal)}</b><small>${fmt(w.o)} – ${fmt(w.c)}</small><br><span class="cd ${ci.tone}" data-m="${w.meal}">${ci.txt}</span></div>
#      <div class="sc"><b>${c}/${w.max}</b><br><span class="pill ${st[0]}">${st[1]}</span></div></div>`}).join("");
#   let d7="";if(S.hist&&S.day){const by={};S.hist.forEach(d=>{const c={};d.items.forEach(i=>c[i.meal]=(c[i.meal]||0)+1);by[d.day]=c});
#     const tc={};S.gal.forEach(g=>tc[g.meal]=(tc[g.meal]||0)+1);by[S.day]=tc;const base=Date.parse(S.day+"T00:00:00Z");
#     for(let i=6;i>=0;i--){const d=new Date(base-i*864e5).toISOString().slice(0,10),c=by[d]||{},n=S.win.filter(w=>(c[w.meal]||0)>=w.min).length;
#       d7+=`<div class="l${n}"><span>${new Date(d+"T12:00:00Z").toLocaleDateString(LOC(),{weekday:"short"})}</span><b>${n}/4</b><span>${dayShort(d)}</span></div>`}}
#   else d7=`<p class="mu">${t("hLoad")}</p>`;
#   const al=S.alog.slice().reverse().map(a=>`<li><time>${a.t}</time>${esc(a.x)}</li>`).join("")||`<li class="mu">${t("alogE")}</li>`;
#   const nb=("Notification" in window)&&Notification.permission==="default"?`<button class="soft" onclick="askNotif()">${t("notifOn")}</button>`:"";
#   const cms=S.gal.reduce((a,g)=>a+(g.cm||[]).length,0);
#   return hero(m)+`<div class="stats">${statBox("📸",S.gal.length,t("sToday"))}${statBox("🍽️",doneMeals()+"/"+S.win.length,t("sMeals"))}${statBox("😡",S.gal.filter(g=>g.late).length,t("sLate"))}${statBox("💬",cms,t("sCmt"))}</div>
#    <div class="dgrid"><section class="panel"><h3>${t("schT")}</h3>${rows}</section>
#    <div style="display:grid;gap:16px"><section class="panel"><h3>${t("d7")}</h3><div class="d7">${d7}</div></section>
#    <section class="panel"><h3>${t("alogT")}</h3>${nb}<ul class="alog">${al}</ul></section></div></div>`}

# function histView(adm){
#   if(S.hist===null)return `<h2 class="sh">${t("hTitle")}</h2><div class="empty-msg">${t("hLoad")}</div>`;
#   if(!S.hist.length)return `<h2 class="sh">${t("hTitle")}</h2><div class="empty-msg">${t("hEmpty")}</div>`;
#   const tot=S.hist.reduce((a,d)=>a+d.items.length,0);
#   return `<h2 class="sh">${t("hTitle")}</h2><div class="stats">${statBox("📅",S.hist.length,t("hDays"))}${statBox("📸",tot,t("hTot"))}</div>`+S.hist.map(d=>{
#     const open=S.open.has(d.day),by={};d.items.forEach(i=>(by[i.meal]=by[i.meal]||[]).push(i));
#     const chips=S.win.map(w=>{const c=(by[w.meal]||[]).length,ok=c>=w.min,lt=(by[w.meal]||[]).some(i=>i.late);return `<span class="chip ${ok?"ok":"bad"}">${ICO[w.meal]} ${c}/${w.max}${ok?" ✓":" !"}${lt?" 😡":""}</span>`}).join("");
#     const grid=open?S.win.map(w=>{const it=by[w.meal]||[];if(!it.length)return "";
#       return `<div class="hm"><h4>${ICO[w.meal]} ${t(w.meal)} <small>${it.length}</small></h4><div class="grid3">`+it.map(p=>`<div class="cell sk${p.late?" lt":""}"><img data-id="${p.id}" alt="" onclick="view('${p.id}')"><span class="tm">${esc(p.t)}</span>${p.late?`<span class="ltag">😡</span>`:""}${(p.cm||[]).length?`<span class="cmb" onclick="view('${p.id}')">💬 ${p.cm.length}</span>`:""}${adm?`<div class="act"><button onclick="view('${p.id}')">💬</button><button class="dl" onclick="del('${p.id}')">🗑</button></div>`:""}</div>`).join("")+`</div></div>`}).join(""):"";
#     return `<section class="day"><div class="dh" onclick="tg('${d.day}')"><div class="dd"><b>${dayLbl(d.day)}</b><small>${t("photos",d.items.length)}</small></div><div class="chips">${chips}</div><span class="arr">${open?"▾":"▸"}</span></div>${grid}</section>`}).join("")}

# /* ---------- photo chunna: pehle tray (save nahi), submit par hi DB ---------- */
# let cdT=null;
# function openPop(){const b=$("popb");let s=2;b.disabled=true;b.textContent=t("popWait",s);$("pop").style.display="flex";clearInterval(cdT);
#   cdT=setInterval(()=>{s--;if(s<=0){clearInterval(cdT);b.disabled=false;b.textContent=t("popBtn")}else b.textContent=t("popWait",s)},1000)}
# function closePop(){$("pop").style.display="none";clearInterval(cdT)}
# function goPick(){closePop();const f=$("fi");f.multiple=!!act&&act.type==="add";f.value="";f.click()}
# function add(k){const w=W(k);if(!w||phaseOf(mm(),w)!=="live")return toast(t("uploadOff"));
#   const left=w.max-mine(k).length-(S.stage[k]||[]).length;if(left<=0)return toast(t("maxMsg",w.max));act={type:"add",meal:k};openPop()}
# const rep=(id,k)=>{act={type:"replace",id,meal:k};openPop()};
# function clearStage(k){(k?[k]:Object.keys(S.stage)).forEach(x=>{(S.stage[x]||[]).forEach(s=>URL.revokeObjectURL(s.url));delete S.stage[x]})}
# function unstage(k,i){const a=S.stage[k]||[];const s=a.splice(i,1)[0];if(s)URL.revokeObjectURL(s.url);if(!a.length)delete S.stage[k];render()}
# $("fi").addEventListener("change",async e=>{let files=[...e.target.files];const a=act;act=null;if(!files.length||!a||S.role!=="user")return;
#   const w=W(a.meal);if(!w)return;
#   if(a.type==="replace"){if(!files[0].type.startsWith("image/"))return toast(t("onlyImg"));return doReplace(a.id,files[0])}
#   if(phaseOf(mm(),w)!=="live")return toast(t("uploadOff"));
#   const img=files.filter(f=>f.type.startsWith("image/"));if(img.length<files.length)toast(t("onlyImg"));
#   const st=S.stage[w.meal]=S.stage[w.meal]||[],left=w.max-mine(w.meal).length-st.length;
#   if(left<=0){toast(t("maxMsg",w.max));return render()}
#   let pick=img;if(pick.length>left){toast(t("trimMsg",left),"info");pick=pick.slice(0,left)}
#   pick.forEach(f=>st.push({file:f,url:URL.createObjectURL(f)}));if(!st.length)delete S.stage[w.meal];render()});
# async function shrink(file,max,qlt){const bmp=await createImageBitmap(file);const sc=Math.min(1,max/Math.max(bmp.width,bmp.height));
#   const c=document.createElement("canvas");c.width=Math.round(bmp.width*sc);c.height=Math.round(bmp.height*sc);c.getContext("2d").drawImage(bmp,0,0,c.width,c.height);
#   try{bmp.close()}catch(e){}return new Promise((r,j)=>c.toBlob(b=>b?r(b):j(new Error("blob")),"image/jpeg",qlt))}
# async function prep(f){let full=await shrink(f,1280,.7);if(full.size>450e3)full=await shrink(f,1024,.6);if(full.size>450e3)full=await shrink(f,860,.55);
#   const th=await shrink(f,320,.6);return{img:b64e(await full.arrayBuffer()),th:b64e(await th.arrayBuffer())}}
# async function freshPos(){try{const p=(await getPos(8000)).coords;S.lat=p.latitude;S.lng=p.longitude}catch(e){}}
# function upShow(txt,pct){const u=$("up");u.style.display="block";u.innerHTML=`<div>${txt}</div><div class="pg"><i style="width:${pct}%"></i></div>`}
# async function afterUpload(){$("up").style.display="none";busy=false;try{await loadData()}catch(e){}render()}
# async function submitStage(k){const w=W(k),st=S.stage[k]||[],c=mine(k).length,tot=c+st.length;
#   if(!st.length)return toast(errT("NOPIC"));
#   if(tot<w.min)return toast(t("minMsg",w.min-tot,w.min));             // 3 se kam -> error, submit nahi
#   if(tot>w.max)return toast(t("maxMsg",w.max));                        // 5 se zyada kabhi nahi
#   if(phaseOf(mm(),w)!=="live")return toast(t("uploadOff"));
#   busy=true;upShow(t("saving",0,st.length),5);const pics=[];
#   try{for(let i=0;i<st.length;i++){pics.push(await prep(st[i].file));upShow(t("saving",i+1,st.length),Math.round((i+1)/st.length*80))}}
#   catch(e){toast(t("prepFail"));return afterUpload()}
#   await freshPos();upShow(t("saving",st.length,st.length),92);
#   try{const r=await api("submit",{meal:k,lat:S.lat,lng:S.lng,pics});
#     if(r.ok){clearStage(k);toast(t("saved",r.n),"ok")}else toast(errT(r.err))}catch(e){toast(errT("FAIL"))}
#   afterUpload()}
# async function doReplace(id,f){busy=true;upShow(t("saving",0,1),20);
#   try{const p=await prep(f);await freshPos();upShow(t("saving",1,1),80);const r=await api("replace",{id,lat:S.lat,lng:S.lng,...p});
#     if(r.ok){const u=IC.get(id);if(u){URL.revokeObjectURL(u);IC.delete(id)}toast(t("replaced"),"ok")}else toast(errT(r.err))}catch(e){toast(errT("FAIL"))}
#   afterUpload()}
# async function del(id){if(!confirm(t("delQ")))return;let ok=false,er="FAIL";
#   try{const r=await api("delete",{id});ok=r.ok;if(!ok)er=r.err||"FAIL"}catch(e){}
#   if(ok){const u=IC.get(id);if(u){URL.revokeObjectURL(u);IC.delete(id)}if(S.vid===id)closeView()}
#   try{await loadData();if(S.hist)await loadHist()}catch(e){}render();ok?toast(t("deleted"),"ok"):toast(errT(er))}

# /* ---------- late photo (grace): kaaran 20+ shabd, live count ---------- */
# let LATE=null;
# function reasonEval(s,need){const ws=s.trim().split(/\s+/).filter(w=>/[A-Za-zऀ-ॿ]/.test(w)),n=ws.length;
#   if(s.length>1200)return{n,err:"wLong"};
#   if(n<need)return{n,err:"wMore",more:need-n};
#   const lw=ws.map(w=>w.toLowerCase().replace(/[^a-z0-9ऀ-ॿ]/g,"")),cnt={};lw.forEach(w=>cnt[w]=(cnt[w]||0)+1);
#   if(Object.keys(cnt).length<Math.max(8,Math.floor(need/2))||Math.max(...Object.values(cnt))>Math.max(4,n*.3))return{n,err:"wRep"};
#   const bad=lw.filter(w=>(/^[a-z]+$/.test(w)&&w.length>=5&&!/[aeiouy]/.test(w))||w.length>25).length;
#   if(bad&&bad>n*.2)return{n,err:"wJunk"};return{n,err:null}}
# function lateAdd(k){const w=W(k);if(!w||phaseOf(mm(),w)!=="grace")return toast(errT("TIME"));
#   const ms=mine(k);if(ms.some(x=>x.late))return toast(errT("LATEUSED"));if(ms.length>=w.max)return toast(t("maxMsg",w.max));
#   LATE={meal:k,file:null};$("rmt").textContent=t("rmT",t(k));$("rmp").textContent=t("rmP",w.words);$("rmx").value="";
#   const im=$("rmi");im.hidden=true;im.removeAttribute("src");$("rmf").textContent=t("rmPick");rmCheck();$("rm").style.display="flex"}
# function closeRM(){$("rm").style.display="none";const im=$("rmi");if(im.dataset.u){URL.revokeObjectURL(im.dataset.u);im.dataset.u=""}LATE=null}
# function rmCheck(){const w=LATE&&W(LATE.meal),need=w?w.words:20,v=reasonEval($("rmx").value,need);
#   $("rmc").textContent=t("wc",v.n,need);$("rmc").className="wcn "+(v.n>=need?"ok":"bad");
#   const h=$("rmh");if(v.err){h.textContent=t(v.err,v.more);h.className="bad"}else if(!(LATE&&LATE.file)){h.textContent=t("wPic");h.className="bad"}else{h.textContent=t("wOk");h.className="ok"}
#   $("rms").disabled=!!v.err||!(LATE&&LATE.file)}
# $("fl1").addEventListener("change",e=>{const f=e.target.files[0];e.target.value="";if(!f||!LATE)return;if(!f.type.startsWith("image/"))return toast(t("onlyImg"));
#   LATE.file=f;const im=$("rmi");if(im.dataset.u)URL.revokeObjectURL(im.dataset.u);im.dataset.u=URL.createObjectURL(f);im.src=im.dataset.u;im.hidden=false;$("rmf").textContent=t("rmChange");rmCheck()});
# async function submitLate(){if(!LATE||!LATE.file)return rmCheck();const w=W(LATE.meal),reason=$("rmx").value.trim();if(reasonEval(reason,w.words).err)return rmCheck();
#   const f=LATE.file,k=LATE.meal;closeRM();busy=true;upShow(t("saving",0,1),20);
#   try{const p=await prep(f);await freshPos();upShow(t("saving",1,1),80);const r=await api("submit",{meal:k,lat:S.lat,lng:S.lng,pics:[p],reason});
#     r.ok?toast(t("saved",1),"ok"):toast(errT(r.err))}catch(e){toast(errT("FAIL"))}
#   afterUpload()}

# /* ---------- start ---------- */
# async function enter(){stopAll();S.tab=S.role==="admin"?"dash":"today";S.alog=[];S.ids=null;document.body.classList.remove("blk");showLoading("loading");
#   try{await loadData()}catch(e){return e.message==="CLOSED"?show404():showErr("dataErr")}
#   const m=mm();S.lastPh={};S.win.forEach(w=>S.lastPh[w.meal]=phaseOf(m,w));
#   render();initAlerts();loadHist().then(()=>{if(S.screen==="main"&&!busy)render()});
#   timers=[setInterval(tick,1000),
#     setInterval(async()=>{if(busy||S.screen!=="main")return;try{await loadData();if(!busy)render()}catch(e){if(e.message==="CLOSED")show404()}},S.role==="admin"?30000:45000),
#     setInterval(()=>{if(S.screen==="main"&&!busy)reauth()},600000)]}
# (async function init(){applyLang();
#   if(CFG.nf)return show404();
#   if(reloadGuard())return show404(true);
#   if(!window.crypto||!crypto.subtle)return show404();
#   showLoading("locating");
#   try{const p=(await getPos()).coords;S.lat=p.latitude;S.lng=p.longitude}catch(e){return show404()}
#   let r;try{r=await doAccess()}catch(e){return e.message==="db"?showErr("srvErr"):show404()}
#   if(r.closed)return r.blocked?showBlock():show404();
#   S.tok=r.tok;S.tn=r.tn;S.role=r.role;S.all=r.all;
#   if(r.role==="none"){ls.d("lt");showLogin()}else enter()})();
# </script></body></html>
# """





"""
दैनिक आहार फोटो  —  single-file FastAPI app (Vercel ready)   ·   v4

v4 me kya naya hai:
 • Har bhojan (section) me kam se kam 3 aur zyada se zyada 5 photo.
   Photo device se chunne par turant save NAHI hoti — pehle preview tray me aati hai, live count dikhta hai
   (kitni chuni / kitni zaroori / kitni aur ja sakti hain). Total 3 se kam ho to submit par error, 5 se zyada kabhi nahi.
 • Window khatam hone ke baad 30 min "grace" (khoon jaisa laal + 😡): sirf 1 late photo, kaaran zaroori
   (Hindi ya English, kam se kam 20 shabd, live count; server bhi validate karta hai).
 • User side: har bhojan se 10 min pehle site khulti hai, grace (30 min) ke baad 404. Admin 24×7.
 • User sirf Areraj SHAHAR se (district ke dusre shahar/gaon se nahi). Admin sirf Mohali (Punjab) se.
 • Timer rang: shuru → hara, 30 min baad → peela, aakhri 10 min → laal, grace → gehra khooni laal.
 • Admin: har photo par tippani (user ko dikhti hai), dashboard, samay par alert (popup + awaaz + notification).
 • Login 30 din tak yaad rehta hai, uske baad dobara code.
 • 3 galat code → 30 min lock (IP + device + browser-fingerprint — dusre browser se bhi lock rehta hai).
 • Poori site ya to Hindi ya English (button se); browser ka auto-translate band (aadha-adhura page nahi banega).
 • Har baar 52 me se ek random swagat sandesh.
 • Client ko koi sensitive jaankari nahi jaati (location naam, code, schedule login se pehle, server error) .

Saari settings neeche SETTINGS me hardcoded hain (env se kuch nahi liya jaata).
"""
import os, re, json, time, base64, hmac, hashlib, threading, uuid
import urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta
from math import radians, sin, cos, asin, sqrt

from pymongo import MongoClient, ASCENDING, DESCENDING
from pymongo.errors import CollectionInvalid
from bson.binary import Binary
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# ============================================================ SETTINGS
# Photos SIRF MongoDB me save hoti hain (encrypted). Browser me kuch save nahi hota.
MONGO_URL = "mongodb+srv://findjob362_db_user:T5tBHIA8QAqWNdHE@cluster0.nekxocc.mongodb.net/"
DB_NAME = "daily-diet-plan"
COL_UPLOADS = "uploads"
COL_LOGIN = "login_attempts"
COL_NOTICE = "notices"              # admin -> user dashboard ka alert banner

USER_CODE = "RP@#123"       # user (photo upload)
ADMIN_CODE = "PR@#321"      # admin (sab dekhe, tippani, delete)  — code badloge to purane login apne-aap khatam
APP_SECRET = "diet-photo::rohit@9211#$::secret-key"   # isi se encryption keys bante hain (badlogey to purani photos nahi khulengi)

GRANTED_IMG = ""            # login safal par dikhne wali image URL (khali = default)
DENIED_IMG = ""
DEBUG = False               # True = server error text response me (sirf debugging)

# Location naam DB me 'loc' field me jaata hai — purani photos isi naam se hain, ise MAT badlo.
USER_LOC, ADMIN_LOC = "Areraj", "Punjab"
ROLE_LOC = {"user": USER_LOC, "admin": ADMIN_LOC}

# ---- User zone: sirf Areraj shahar (Purbi Champaran, Bihar)
AREARAJ_CENTER = (26.5503, 84.6801)   # Areraj town centre
AREARAJ_RADIUS_KM = 10.0               # shahar ki seema (isse bahar = 404)
AREARAJ_CORE_KM = 7                 # is core ke andar naam-check ki zaroorat nahi
AREARAJ_STATE = "bihar"
AREARAJ_DISTRICTS = ("champaran", "motihari")
AREARAJ_NAMES = ("areraj", "अरेराज")  # geocoder ka shahar/gaon naam isme se ho (core ke bahar)

# ---- Admin zone: Mohali district (Punjab) — admin 24×7
ADMIN_CENTER = (30.7046, 76.7179)
ADMIN_RADIUS_KM = 25                  # sirf tab jab geocoder jawab na de
ADMIN_STATE = "punjab"
ADMIN_DISTRICTS = ("mohali", "sahibzada ajit singh", "sas nagar", "ajitgarh")

# ---- Bhojan ka samay (IST, 24 ghante)
MEALS = [("breakfast", "07:30", "09:00"), ("lunch", "10:00", "12:00"),
         ("snack", "16:00", "18:00"), ("dinner", "20:00", "22:00")]
PHOTO_MIN, PHOTO_MAX = 3, 5     # har section me
PRE_OPEN_MIN = 10               # samay se 10 min pehle site live
GRACE_MIN = 30                  # samay ke baad 30 min extra (sirf 1 late photo + kaaran)
LATE_MAX = 1
REASON_MIN_WORDS = 20
REASON_MAX_CHARS = 1200
COMMENT_MAX_CHARS = 300
COMMENTS_PER_PHOTO = 20
NOTICE_MAX_CHARS = 300              # admin alert banner ka message
NOTICE_LEVELS = ("info", "warn", "urgent")

# ---- Security
MAX_FAILS, LOCK_MIN = 10, 30           # 3 galat code -> 30 min lock (red 404), har browser par
RELOAD_MAX, RELOAD_WIN_MIN = 50, 10   # 10 min me 50 se zyada reload -> "refresh mat karo" 404 (20 min tak)
LOGIN_TTL = 30 * 86400                # login 30 din yaad
SESSION_TTL = 2 * 3600                # andar ka session token (har 10 min location dobara check hoti hai)
MAX_IMG_BYTES = 700_000               # ek photo (browser khud chhota karta hai) — Vercel body limit 4.5MB
MAX_THUMB_BYTES = 120_000
# =====================================================================

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
print("APP VERSION v4: 3-5 photos, staged submit, grace+reason, comments, i18n")
IST = timezone(timedelta(hours=5, minutes=30))
b64e = lambda b: base64.b64encode(b).decode()
b64d = lambda s: base64.b64decode(s)


def ist_min():
    n = datetime.now(IST)
    return n.hour * 60 + n.minute


def now_ms():
    return int(time.time() * 1000)


def today():
    return datetime.now(IST).date()


# ------------------------------------------------------------------ keys
def _hk(info: bytes, n=32) -> bytes:
    return HKDF(hashes.SHA256(), n, None, info).derive(APP_SECRET.encode())


_P256_N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
DATA_KEY = _hk(b"data-at-rest")
SIGN_KEY = _hk(b"token-sign")
SRV_PRIV = ec.derive_private_key(int.from_bytes(_hk(b"ecdh-p256", 48), "big") % (_P256_N - 1) + 1, ec.SECP256R1())
SRV_PUB = b64e(SRV_PRIV.public_key().public_bytes(serialization.Encoding.X962,
                                                  serialization.PublicFormat.UncompressedPoint))

LEGACY_SECRETS = ("change-me::rohit@9211#$", "change-me-please")   # purani photos padhne ke liye
LEGACY_KEYS = [HKDF(hashes.SHA256(), 32, None, b"data-at-rest").derive(x.encode()) for x in LEGACY_SECRETS]


def link_key(epk_b64: str) -> bytes:
    peer = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), b64d(epk_b64))
    return HKDF(hashes.SHA256(), 32, None, b"dietphoto-v1").derive(SRV_PRIV.exchange(ec.ECDH(), peer))


def seal(data: bytes, aad: bytes) -> bytes:
    n = os.urandom(12)
    return n + AESGCM(DATA_KEY).encrypt(n, data, aad)


def unseal(blob, aad: bytes) -> bytes:
    blob = bytes(blob)
    for k in [DATA_KEY] + LEGACY_KEYS:
        try:
            return AESGCM(k).decrypt(blob[:12], blob[12:], aad)
        except InvalidTag:
            continue
    raise InvalidTag()


def open_txt(blob, aad: str) -> str:
    try:
        return unseal(blob, aad.encode()).decode()
    except Exception:
        return ""


def hkey(kind: str, v: str) -> str:
    return hmac.new(SIGN_KEY, (kind + ":" + v).encode(), hashlib.sha256).hexdigest()[:32]


def code_ok(a: str, b: str) -> bool:
    return hmac.compare_digest(hashlib.sha256(a.encode()).digest(), hashlib.sha256(b.encode()).digest())


ROLE_VER = {"user": hkey("cv", USER_CODE)[:10], "admin": hkey("cv", ADMIN_CODE)[:10]}


# ------------------------------------------------------------------ token
def tok_make(p: dict, ttl: int) -> str:
    p = {**p, "exp": int(time.time()) + ttl}
    raw = b64e(json.dumps(p, separators=(",", ":")).encode())
    return raw + "." + hmac.new(SIGN_KEY, raw.encode(), hashlib.sha256).hexdigest()


def tok_read(t):
    try:
        raw, sig = str(t).split(".")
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
    if not p or p.get("k") != "s":
        raise ApiErr("SESSION")
    r = p.get("role", "none")
    if r not in RANK:
        raise ApiErr("SESSION")
    if r != "none" and (p.get("loc") != ROLE_LOC.get(r) or p.get("cv") != ROLE_VER.get(r)):
        raise ApiErr("SESSION")
    if RANK[r] < RANK[role]:
        raise ApiErr("DENIED")
    return p


# ------------------------------------------------------------------ meals / time
def _m(s):
    h, m = s.split(":")
    return int(h) * 60 + int(m)


WIN = [dict(meal=n, o=_m(a), c=_m(b), min=PHOTO_MIN, max=PHOTO_MAX, pre=PRE_OPEN_MIN, grace=GRACE_MIN,
            late=LATE_MAX, words=REASON_MIN_WORDS) for n, a, b in MEALS]
WIN_BY = {w["meal"]: w for w in WIN}


def phase(m, w):
    if w["o"] - w["pre"] <= m < w["o"]:
        return "pre"
    if w["o"] <= m < w["c"]:
        return "live"
    if w["c"] <= m < w["c"] + w["grace"]:
        return "grace"
    return "off"


def is_open(p):
    if p.get("all"):
        return True                                   # admin zone: 24×7
    m = ist_min()
    return any(phase(m, w) != "off" for w in WIN)     # user zone: 10 min pehle se grace khatam tak


# ------------------------------------------------------------------ location
def hav(la1, lo1, la2, lo2):
    a = sin(radians(la2 - la1) / 2) ** 2 + cos(radians(la1)) * cos(radians(la2)) * sin(radians(lo2 - lo1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(a))


_GEO = {}


def geo(lat, lng):
    k = (round(lat, 3), round(lng, 3))
    hit = _GEO.get(k)
    if hit and time.time() - hit[0] < 6 * 3600:
        return hit[1]
    q = urllib.parse.urlencode({"format": "jsonv2", "lat": lat, "lon": lng, "zoom": 16,
                                "addressdetails": 1, "accept-language": "en"})
    rq = urllib.request.Request("https://nominatim.openstreetmap.org/reverse?" + q,
                                headers={"User-Agent": "diet-photo-app/4.0"})
    with urllib.request.urlopen(rq, timeout=6) as r:
        a = json.loads(r.read()).get("address", {})
    j = lambda keys: " ".join(str(a.get(x, "")) for x in keys).lower().strip()
    out = {"cc": str(a.get("country_code", "")).lower(), "state": str(a.get("state", "")).lower(),
           "district": j(("state_district", "county", "district", "city_district")),
           "place": j(("city", "town", "village", "municipality", "suburb", "hamlet", "neighbourhood"))}
    if len(_GEO) > 2000:
        _GEO.clear()
    _GEO[k] = (time.time(), out)
    return out


USER_ZONE = {"name": USER_LOC, "all": False}
ADMIN_ZONE = {"name": ADMIN_LOC, "all": True}


def match_zone(lat, lng):
    if not (-90 <= lat <= 90 and -180 <= lng <= 180):
        return None
    du = hav(AREARAJ_CENTER[0], AREARAJ_CENTER[1], lat, lng)
    da = hav(ADMIN_CENTER[0], ADMIN_CENTER[1], lat, lng)
    if du > AREARAJ_RADIUS_KM and da > 80:
        return None                                    # dono zone se door: geocoder ki zaroorat hi nahi
    try:
        g = geo(lat, lng)
    except Exception as e:
        print("geocode failed, circle fallback:", repr(e))
        g = None
    if du <= AREARAJ_RADIUS_KM:                        # ---- user: sirf Areraj shahar
        if g is None:
            return USER_ZONE
        if g["cc"] == "in" and g["state"] == AREARAJ_STATE and any(w in g["district"] for w in AREARAJ_DISTRICTS):
            if du <= AREARAJ_CORE_KM or not g["place"] or any(n in g["place"] for n in AREARAJ_NAMES):
                return USER_ZONE
        return None                                    # same district, alag shahar/gaon -> band
    if g is None:                                      # ---- admin
        return ADMIN_ZONE if da <= ADMIN_RADIUS_KM else None
    if g["cc"] == "in" and g["state"] == ADMIN_STATE and any(w in g["district"] for w in ADMIN_DISTRICTS):
        return ADMIN_ZONE
    return None


def scope(p):
    """Admin (Punjab se) user-zone (Areraj) ki saari photos dekhta hai."""
    return USER_LOC if p["role"] == "admin" else p["loc"]


def client_ip(req):
    ip = req.headers.get("x-real-ip") or req.headers.get("x-forwarded-for", "").split(",")[0]
    if not ip and req.client:
        ip = req.client.host
    return (ip or "x").strip()


# ------------------------------------------------------------------ reason / text validation
_LETTER = re.compile(r"[A-Za-zऀ-ॿ]")
_NOTWORD = re.compile(r"[^a-z0-9ऀ-ॿ]")
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_txt(t, limit):
    t = _CTRL.sub("", str(t or ""))
    return " ".join(t.split())[:limit * 2]


def reason_check(t):
    """None = theek, warna error code. Client par bhi yahi niyam (live count)."""
    t = clean_txt(t, REASON_MAX_CHARS)
    if len(t) > REASON_MAX_CHARS:
        return "RLONG"
    ws = [w for w in t.split() if _LETTER.search(w)]
    if len(ws) < REASON_MIN_WORDS:
        return "RSHORT"
    lw = [_NOTWORD.sub("", w.lower()) for w in ws]
    cnt = {}
    for w in lw:
        cnt[w] = cnt.get(w, 0) + 1
    if len(cnt) < max(8, REASON_MIN_WORDS // 2) or max(cnt.values()) > max(4, len(lw) * 0.3):
        return "RSPAM"
    bad = sum(1 for w in lw if (re.fullmatch(r"[a-z]+", w) and len(w) >= 5 and not re.search(r"[aeiouy]", w))
              or len(w) > 25)
    if bad and bad > len(lw) * 0.2:
        return "RSPAM"
    return None


# ------------------------------------------------------------------ storage (MongoDB)
PROJ = {"meal": 1, "at": 1, "day": 1, "late": 1, "reason": 1, "comments": 1}


class Mongo:
    def __init__(self, url):
        self.cl = MongoClient(url, serverSelectionTimeoutMS=8000, tz_aware=True)
        self.db = self.cl[DB_NAME]

    def init(self):
        self.cl.admin.command("ping")
        have = set(self.db.list_collection_names())
        for name in (COL_UPLOADS, COL_LOGIN, COL_NOTICE):
            if name not in have:
                try:
                    self.db.create_collection(name)
                except CollectionInvalid:
                    pass
        self.up, self.lg, self.nt = self.db[COL_UPLOADS], self.db[COL_LOGIN], self.db[COL_NOTICE]
        self.up.create_index([("loc", ASCENDING), ("day", ASCENDING), ("meal", ASCENDING)])
        self.up.create_index([("at", DESCENDING)])
        self.lg.create_index([("k", ASCENDING), ("at", ASCENDING)])
        self.lg.create_index("at", expireAfterSeconds=86400)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc)

    # ---- login lock (IP + device + fingerprint, sab browser par)
    def locked(self, keys):
        return self.lg.find_one({"k": {"$in": keys}, "until": {"$gt": self._now()}}) is not None

    def add_fail(self, keys):
        now = self._now()
        self.lg.insert_many([{"k": k, "at": now, "f": 1} for k in keys])
        cut = now - timedelta(minutes=LOCK_MIN)
        n = max(self.lg.count_documents({"k": k, "f": 1, "at": {"$gt": cut}}) for k in keys)
        if n >= MAX_FAILS:
            until = now + timedelta(minutes=LOCK_MIN)
            self.lg.insert_many([{"k": k, "at": now, "until": until} for k in keys])
        return n

    def clear_fails(self, keys):
        self.lg.delete_many({"k": {"$in": keys}, "f": 1})

    # ---- uploads
    def counts(self, loc, meal, day):
        q = {"loc": loc, "meal": meal, "day": str(day)}
        return self.up.count_documents(q), self.up.count_documents({**q, "late": True})

    def insert_many(self, docs):
        r = self.up.insert_many(docs, ordered=True)
        if not r.acknowledged or len(r.inserted_ids) != len(docs):
            raise ApiErr("FAIL")

    def listing(self, loc, day):
        return list(self.up.find({"loc": loc, "day": str(day), "img": {"$exists": True}}, PROJ)
                    .sort("at", ASCENDING).limit(300))

    def history(self, loc, since_day):
        return list(self.up.find({"loc": loc, "day": {"$gte": str(since_day)}, "img": {"$exists": True}}, PROJ)
                    .sort("at", DESCENDING).limit(1000))

    def get(self, iid, loc, full):
        f = "img" if full else "thumb"
        d = self.up.find_one({"_id": iid, "loc": loc}, {f: 1})
        return bytes(d[f]) if d and d.get(f) is not None else None

    def meta(self, iid, loc):
        return self.up.find_one({"_id": iid, "loc": loc}, {"meal": 1, "day": 1, "late": 1})

    def delete(self, iid, loc):
        return self.up.delete_one({"_id": iid, "loc": loc}).deleted_count == 1

    def replace(self, iid, loc, img, th):
        return self.up.update_one({"_id": iid, "loc": loc},
                                  {"$set": {"img": Binary(img), "thumb": Binary(th), "mime": "image/jpeg"}}
                                  ).matched_count == 1

    def add_comment(self, iid, loc, c):
        return self.up.update_one({"_id": iid, "loc": loc},
                                  {"$push": {"comments": {"$each": [c], "$slice": -COMMENTS_PER_PHOTO}}}
                                  ).matched_count == 1

    def del_comment(self, iid, loc, cid):
        return self.up.update_one({"_id": iid, "loc": loc}, {"$pull": {"comments": {"id": cid}}}).modified_count == 1

    # ---- admin -> user dashboard ka alert banner (ek location me ek waqt me ek hi)
    def notice_set(self, loc, text, level):
        self.nt.update_one({"_id": loc}, {"$set": {
            "text": Binary(seal(text.encode(), (loc + ":notice").encode())), "level": level, "at": self._now()}},
            upsert=True)

    def notice_clear(self, loc):
        self.nt.delete_one({"_id": loc})

    def notice_get(self, loc):
        return self.nt.find_one({"_id": loc})


_store = None
_lock = threading.Lock()
_down = 0


def store():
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


def hm(at):
    return at.astimezone(IST).strftime("%H:%M")


def item(d):
    iid = str(d["_id"])
    out = {"id": iid, "meal": d.get("meal"), "t": hm(d["at"]), "day": d.get("day"), "late": bool(d.get("late"))}
    if d.get("reason") is not None:
        out["reason"] = open_txt(d["reason"], iid + ":r")
    out["cm"] = [{"id": c.get("id"), "x": open_txt(c.get("x", b""), iid + ":c:" + str(c.get("id"))), "t": hm(c["at"])}
                 for c in (d.get("comments") or []) if c.get("at")]
    return out


def notice_item(d):
    if not d or not d.get("text"):
        return None
    text = open_txt(d["text"], str(d["_id"]) + ":notice")
    if not text:
        return None
    level = d.get("level") if d.get("level") in NOTICE_LEVELS else "info"
    return {"text": text, "level": level, "at": hm(d["at"])}


# ------------------------------------------------------------------ handlers
def _keys(req, dev, fp):
    return [hkey("ip", client_ip(req)), dev, fp]


def _sess(p):
    return {"k": "s", "loc": p["loc"], "all": p["all"], "dev": p["dev"], "fp": p["fp"]}


def h_access(d, req):
    lat, lng = float(d["lat"]), float(d["lng"])
    dk = hkey("dev", str(d.get("dev", ""))[:64])
    fk = hkey("fp", str(d.get("fp", ""))[:200])
    st = store()
    if st.locked(_keys(req, dk, fk)):
        return {"closed": True, "blocked": True, "ts": now_ms()}
    z = match_zone(lat, lng)
    if not z:
        return {"closed": True, "ts": now_ms()}
    p = {"loc": z["name"], "all": z["all"], "dev": dk, "fp": fk}
    if not is_open(p):
        return {"closed": True, "ts": now_ms()}
    role, cv = "none", ""
    lt = tok_read(d.get("ltok") or "")
    if (lt and lt.get("k") == "l" and lt.get("dev") == dk and lt.get("role") in ROLE_LOC
            and ROLE_LOC[lt["role"]] == p["loc"] and lt.get("cv") == ROLE_VER[lt["role"]]):
        role, cv = lt["role"], lt["cv"]
    base = _sess(p)
    return {"closed": False, "role": role, "all": p["all"], "ts": now_ms(),
            "tok": tok_make({**base, "role": role, "cv": cv}, SESSION_TTL),
            "tn": tok_make({**base, "role": "none", "cv": ""}, SESSION_TTL)}


def h_login(d, req):
    p = need(d, "none")
    if not is_open(p):
        raise ApiErr("CLOSED")
    code = str(d.get("code", ""))[:100]
    keys = _keys(req, p["dev"], p["fp"])
    st = store()
    if st.locked(keys):
        raise ApiErr("LOCKED")
    role = "admin" if code_ok(code, ADMIN_CODE) else "user" if code_ok(code, USER_CODE) else None
    if role is not None and p["loc"] != ROLE_LOC[role]:
        role = None
    if role is None:
        n = st.add_fail(keys)
        return {"ok": False, "left": max(0, MAX_FAILS - n), "locked": n >= MAX_FAILS}
    st.clear_fails(keys)
    cv = ROLE_VER[role]
    return {"ok": True, "role": role,
            "tok": tok_make({**_sess(p), "role": role, "cv": cv}, SESSION_TTL),
            "ltok": tok_make({"k": "l", "role": role, "dev": p["dev"], "cv": cv}, LOGIN_TTL)}


def h_data(d, req):
    p = need(d, "user")
    if not is_open(p):
        raise ApiErr("CLOSED")
    st = store()
    gal = [item(x) for x in st.listing(scope(p), today())]
    notice = notice_item(st.notice_get(scope(p)))
    return {"ok": True, "gal": gal, "win": WIN, "role": p["role"], "day": str(today()), "ts": now_ms(), "notice": notice}


def h_img(d, req):
    p = need(d, "user")
    if not is_open(p):
        raise ApiErr("CLOSED")
    iid = str(uuid.UUID(str(d["id"])))
    blob = store().get(iid, scope(p), bool(d.get("full")))
    if blob is None:
        raise ApiErr("NOTFOUND")
    try:
        raw = unseal(blob, iid.encode())
    except Exception as e:
        print("IMG DECRYPT FAIL", iid, repr(e))
        raise ApiErr("DECRYPT")
    return {"ok": True, "mime": "image/jpeg", "b": b64e(raw)}


def _chk_pair(img_b64, th_b64):
    img, th = b64d(img_b64), b64d(th_b64)
    if len(img) > MAX_IMG_BYTES or len(th) > MAX_THUMB_BYTES:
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


def _user_only(d):
    p = need(d, "user")
    if p["role"] != "user":
        raise ApiErr("DENIED")
    if not is_open(p):
        raise ApiErr("CLOSED")
    return p


def h_submit(d, req):
    """Ek saath saari chuni hui photo. Samay me: (pehle se + nayi) >= 3 aur <= 5. Grace me: sirf 1 + kaaran."""
    p = _user_only(d)
    w = WIN_BY.get(str(d.get("meal")))
    if not w:
        raise ApiErr("FAIL")
    pics = d.get("pics") or []
    if not isinstance(pics, list) or not pics:
        raise ApiErr("NOPIC")
    if len(pics) > w["max"]:
        raise ApiErr("MAX")
    pairs = [_chk_pair(x["img"], x["th"]) for x in pics]
    ph = phase(ist_min(), w)
    if ph not in ("live", "grace"):
        raise ApiErr("TIME")
    lat, lng = _chk_loc(d, p)
    st, day = store(), today()
    n, nlate = st.counts(p["loc"], w["meal"], day)
    late, reason = False, None
    if ph == "live":
        if n + len(pairs) > w["max"]:
            raise ApiErr("MAX")
        if n + len(pairs) < w["min"]:
            raise ApiErr("MINREQ")
    else:
        if len(pairs) != 1 or nlate >= LATE_MAX:
            raise ApiErr("LATEUSED")
        if n + 1 > w["max"]:
            raise ApiErr("MAX")
        err = reason_check(d.get("reason", ""))
        if err:
            raise ApiErr(err)
        late, reason = True, clean_txt(d.get("reason", ""), REASON_MAX_CHARS)
    now, docs = datetime.now(timezone.utc), []
    for img, th in pairs:
        uid = str(uuid.uuid4())
        doc = {"_id": uid, "meal": w["meal"], "lat": lat, "lng": lng, "owner": "user:" + p["loc"], "loc": p["loc"],
               "day": str(day), "img": Binary(seal(img, uid.encode())), "thumb": Binary(seal(th, uid.encode())),
               "mime": "image/jpeg", "at": now, "late": late, "comments": []}
        if late:
            doc["reason"] = Binary(seal(reason.encode(), (uid + ":r").encode()))
        docs.append(doc)
    st.insert_many(docs)
    return {"ok": True, "n": len(docs)}


def _can_edit(meta):
    """User apni photo sirf usi daur me badal/hata sakta hai jisme daali thi."""
    if not meta or meta.get("day") != str(today()):
        return False
    w = WIN_BY.get(meta.get("meal"))
    if not w:
        return False
    ph = phase(ist_min(), w)
    return ph == "grace" if meta.get("late") else ph == "live"


def h_replace(d, req):
    p = _user_only(d)
    img, th = _chk_pair(d["img"], d["th"])
    _chk_loc(d, p)
    iid = str(uuid.UUID(str(d["id"])))
    st = store()
    if not _can_edit(st.meta(iid, p["loc"])):
        raise ApiErr("EXPIRED")
    if not st.replace(iid, p["loc"], seal(img, iid.encode()), seal(th, iid.encode())):
        raise ApiErr("NOTFOUND")
    return {"ok": True}


def h_delete(d, req):
    p = need(d, "user")
    iid = str(uuid.UUID(str(d["id"])))
    st = store()
    if p["role"] != "admin":
        if not is_open(p):
            raise ApiErr("CLOSED")
        if not _can_edit(st.meta(iid, p["loc"])):
            raise ApiErr("EXPIRED")
    if not st.delete(iid, scope(p)):
        raise ApiErr("NOTFOUND")
    return {"ok": True}


def h_comment(d, req):
    p = need(d, "admin")
    iid = str(uuid.UUID(str(d["id"])))
    text = clean_txt(d.get("text", ""), COMMENT_MAX_CHARS)[:COMMENT_MAX_CHARS]
    if not text:
        raise ApiErr("CEMPTY")
    cid = uuid.uuid4().hex[:12]
    c = {"id": cid, "x": Binary(seal(text.encode(), (iid + ":c:" + cid).encode())), "at": datetime.now(timezone.utc)}
    if not store().add_comment(iid, scope(p), c):
        raise ApiErr("NOTFOUND")
    return {"ok": True}


def h_uncomment(d, req):
    p = need(d, "admin")
    iid = str(uuid.UUID(str(d["id"])))
    if not store().del_comment(iid, scope(p), str(d.get("cid", ""))[:20]):
        raise ApiErr("NOTFOUND")
    return {"ok": True}


def h_notice_set(d, req):
    """Admin yahan se seedha user ke dashboard ke top par alert banner daalta/hataata hai."""
    p = need(d, "admin")
    text = clean_txt(d.get("text", ""), NOTICE_MAX_CHARS)[:NOTICE_MAX_CHARS]
    level = str(d.get("level", "info"))
    if level not in NOTICE_LEVELS:
        level = "info"
    loc = scope(p)
    if not text:
        store().notice_clear(loc)
    else:
        store().notice_set(loc, text, level)
    return {"ok": True}


def h_history(d, req):
    p = need(d, "user")                       # pichle 30 din (aaj chhodkar)
    if not is_open(p):
        raise ApiErr("CLOSED")
    td = str(today())
    days = {}
    for x in store().history(scope(p), today() - timedelta(days=30)):
        if x.get("day") != td:
            days.setdefault(x["day"], []).append(item(x))
    for v in days.values():
        v.reverse()
    return {"ok": True, "days": [{"day": k, "items": v} for k, v in sorted(days.items(), reverse=True)]}


ROUTES = {"access": h_access, "login": h_login, "data": h_data, "img": h_img, "submit": h_submit,
          "replace": h_replace, "delete": h_delete, "history": h_history, "comment": h_comment,
          "uncomment": h_uncomment, "notice_set": h_notice_set}


# ------------------------------------------------------------------ web
@app.get("/api/pub")
def pub():
    return JSONResponse({"pub": SRV_PUB, "ts": now_ms()}, headers={"Cache-Control": "no-store"})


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
           "X-Frame-Options": "DENY", "Strict-Transport-Security": "max-age=31536000",
           "Permissions-Policy": "geolocation=(self), camera=(), microphone=()",
           "Content-Security-Policy": "default-src 'self'; img-src 'self' blob: data: https:; "
                                      "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                      "font-src https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; "
                                      "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}


def page(nf=False, status=200):
    cfg = json.dumps({"granted": GRANTED_IMG, "denied": DENIED_IMG, "nf": nf, "rmax": RELOAD_MAX,
                      "rwin": RELOAD_WIN_MIN, "cmax": COMMENT_MAX_CHARS, "nmax": NOTICE_MAX_CHARS})
    return HTMLResponse(PAGE.replace("__CFG__", cfg), status_code=status, headers=HEADERS)


@app.get("/", response_class=HTMLResponse)
def index():
    return page()


@app.exception_handler(StarletteHTTPException)
async def http_err(request, exc):
    if exc.status_code == 404:
        return page(nf=True, status=404)              # koi bhi galat URL -> Hindi 404
    return JSONResponse({"err": "bad"}, status_code=exc.status_code)


PAGE = r"""<!DOCTYPE html>
<html lang="hi" translate="no" class="notranslate"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="google" content="notranslate"><meta name="robots" content="noindex,nofollow">
<meta name="theme-color" content="#090c15"><title>दैनिक आहार फोटो</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Mukta:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>
:root{--bg:#090c15;--card:#121828e8;--card2:#161e33;--line:#222c47;--line2:#2f3b5e;--tx:#eef1fa;--mu:#8e98b8;
 --acc:#ff9f1c;--acc2:#ffd166;--mint:#2ee6a6;--blue:#5b8cff;--g:#22c55e;--y:#facc15;--r:#ef4444;--bl:#8b0000;--rad:20px;--sh:0 14px 40px #0009}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html{color-scheme:dark;-webkit-text-size-adjust:100%}
html,body{margin:0;overflow-x:hidden;max-width:100%}
body{font-family:"Mukta","Noto Sans Devanagari",system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--tx);min-height:100vh;min-height:100dvh;line-height:1.45;
 background:radial-gradient(900px 520px at -5% -10%,#ff9f1c1c,transparent 60%),radial-gradient(800px 500px at 105% 0%,#5b8cff20,transparent 55%),radial-gradient(700px 500px at 50% 115%,#2ee6a612,transparent 60%),var(--bg);background-attachment:fixed}
body:before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;background-image:radial-gradient(#ffffff0a 1px,transparent 1px);background-size:22px 22px;-webkit-mask-image:linear-gradient(#000,transparent 80%);mask-image:linear-gradient(#000,transparent 80%)}
body.blk{background:radial-gradient(800px 600px at 50% 30%,#5a0000,#140000 75%) fixed}
#app{position:relative;z-index:1}
.mu{color:var(--mu)}
h1,h2,h3,h4{line-height:1.2}
button{font:inherit;cursor:pointer;border:0;border-radius:14px;padding:12px 16px;font-weight:800;color:#1b1204;background:linear-gradient(135deg,var(--acc),var(--acc2));
 box-shadow:0 8px 22px #ff9f1c33;transition:transform .12s,filter .2s,box-shadow .2s;width:100%;margin-top:12px;letter-spacing:.2px}
button:hover{filter:brightness(1.07)}button:active{transform:scale(.97)}
button:disabled{background:#1c2438;color:#69739a;box-shadow:none;cursor:not-allowed;filter:none}
button.soft{background:#1c2540;color:#c7cfeb;box-shadow:0 0 0 1px var(--line2) inset}
button.ghost{background:transparent;color:var(--tx);border:1px solid var(--line2);box-shadow:none;width:auto;margin:0;padding:7px 12px;font-size:.85rem;border-radius:11px}
button.ghost:hover{border-color:var(--acc);color:var(--acc)}
button.bloodb{background:linear-gradient(135deg,#6d0000,#c00000);color:#fff;box-shadow:0 0 0 1px #ff4d4d66 inset,0 10px 30px #ff000040;animation:hb 1.5s infinite}
button.okb{background:linear-gradient(135deg,#16a34a,#2ee6a6);color:#03140b}
button.xs{padding:4px 9px;font-size:.75rem}
@keyframes hb{0%,100%{transform:scale(1)}12%{transform:scale(1.025)}24%{transform:scale(1)}36%{transform:scale(1.02)}}
.center{display:flex;flex-direction:column;align-items:center;justify-content:center;min-height:100vh;min-height:100dvh;text-align:center;padding:24px}
.spin{width:52px;height:52px;border:4px solid var(--line2);border-top-color:var(--acc);border-radius:50%;animation:sp 1s linear infinite;box-shadow:0 0 22px #ff9f1c44;margin-bottom:14px}
@keyframes sp{to{transform:rotate(360deg)}}
#lb{position:fixed;top:12px;right:12px;z-index:300;width:auto;margin:0;padding:7px 13px;font-size:.85rem;border-radius:999px;background:#151d33ee;color:var(--tx);box-shadow:0 0 0 1px var(--line2) inset,0 6px 20px #0008;backdrop-filter:blur(8px)}
/* ---- 404 ---- */
.nf .nfg{font-size:1.15rem;font-weight:700;padding:10px 18px;border-radius:999px;background:#ffffff0d;border:1px solid var(--line2);margin-bottom:18px;max-width:92vw}
.e404{font-size:clamp(5rem,22vw,8.5rem);font-weight:800;line-height:1;background:linear-gradient(135deg,var(--acc),#ff5e5e);-webkit-background-clip:text;background-clip:text;color:transparent;filter:drop-shadow(0 0 26px #ff9f1c55);animation:fl 3s ease-in-out infinite}
@keyframes fl{50%{transform:translateY(-8px)}}
.nf h2{margin:8px 0 4px;font-size:1.5rem}
.nr{margin-top:18px;padding:10px 16px;border-radius:14px;background:#ff3b3b14;border:1px solid #ff3b3b55;color:#ffb3b3;font-weight:700;animation:bk 1.8s infinite}
@keyframes bk{50%{opacity:.55}}
body.blk .e404{background:none;color:#ff2a2a;-webkit-text-fill-color:#ff2a2a;text-shadow:0 0 40px #ff0000;animation:pulse 1.2s infinite}
@keyframes pulse{50%{transform:scale(1.08)}}
/* ---- layout ---- */
.wrap{max-width:1120px;margin:auto;padding:0 16px calc(100px + env(safe-area-inset-bottom))}
.top{position:sticky;top:0;z-index:50;margin:0 -16px 14px;padding:12px 16px;display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;
 background:linear-gradient(180deg,#0b0f1cf5,#0b0f1cd9);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-bottom:1px solid var(--line)}
.top:after{content:"";position:absolute;left:0;right:0;bottom:-1px;height:2px;background:linear-gradient(90deg,transparent,var(--acc),var(--mint),transparent);opacity:.7}
.bm{display:flex;align-items:center;gap:10px;min-width:0}
.lgo{width:42px;height:42px;border-radius:13px;display:flex;align-items:center;justify-content:center;font-size:1.4rem;background:linear-gradient(135deg,var(--acc),#ff6b6b);box-shadow:0 0 22px #ff9f1c55;flex:none}
.bm b{display:block;font-size:1.05rem;font-weight:800}.bm small{color:var(--mu);font-size:.8rem;font-variant-numeric:tabular-nums}
.rt{display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.badge{display:inline-block;border-radius:999px;padding:5px 11px;font-size:.75rem;font-weight:800;background:#5b8cff1f;color:#a9c1ff;border:1px solid #5b8cff55}
.badge.gold{background:#ffd16620;color:var(--acc2);border-color:#ffd16677}
.tabs{display:flex;gap:6px;margin:0 0 16px;padding:5px;background:#0e1424d9;border:1px solid var(--line);border-radius:16px;width:max-content;max-width:100%;backdrop-filter:blur(10px)}
.tabs button{margin:0;width:auto;padding:9px 18px;background:transparent;color:var(--mu);box-shadow:none;font-size:.92rem;display:flex;align-items:center;gap:8px;border-radius:12px}
.tabs button.on{background:linear-gradient(135deg,#ff9f1c2e,#ffd16624);color:#fff;box-shadow:0 0 0 1px #ff9f1c77 inset}
.tabs i{font-style:normal}
.sh{margin:22px 2px 10px;font-size:.8rem;letter-spacing:2px;text-transform:uppercase;color:var(--acc);font-weight:800;display:flex;align-items:center;justify-content:space-between;gap:8px}
.sh button{font-size:.75rem;letter-spacing:0;text-transform:none}
.hero{position:relative;overflow:hidden;border-radius:24px;padding:20px 20px 18px;border:1px solid #ff9f1c44;
 background:linear-gradient(135deg,#2a1a05cc,#141b30e6 55%,#0f2a25cc);box-shadow:var(--sh)}
.hero:after{content:"🥗";position:absolute;right:-6px;bottom:-22px;font-size:7rem;opacity:.1;transform:rotate(-12deg)}
.hg{font-size:clamp(1.25rem,4.4vw,1.75rem);font-weight:800}
.hd{color:#c9cfe6;margin-top:4px;font-size:.9rem}
.hn{margin-top:12px;display:inline-flex;gap:8px;align-items:center;padding:7px 12px;border-radius:12px;background:#00000033;border:1px solid #ffffff1a;font-size:.88rem;font-weight:600}
.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:14px 0 4px}
.stat{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:14px;position:relative;overflow:hidden;box-shadow:var(--sh)}
.stat:before{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--acc),var(--mint))}
.stat .si{font-size:1.2rem}.stat b{display:block;font-size:1.75rem;font-weight:800;font-variant-numeric:tabular-nums;margin-top:2px}
.stat span{font-size:.78rem;color:var(--mu)}
.alert{background:#2a0f17;color:#ffa3b5;border:1px solid #ff3d7144;border-left:5px solid var(--r);padding:11px 14px;margin:8px 0;border-radius:14px;font-weight:600;font-size:.92rem}
.alert.info{background:#241f0e;color:#ffe08a;border-color:#facc1544;border-left-color:var(--y)}
.alert.ok{background:#0b2a1d;color:#7df0b4;border-color:#22c55e44;border-left-color:var(--g)}
#toasts{position:fixed;top:10px;left:10px;right:10px;z-index:400;max-width:560px;margin:auto;pointer-events:none}
#toasts .alert{pointer-events:auto;box-shadow:var(--sh);animation:sl .3s;backdrop-filter:blur(8px)}
@keyframes sl{from{transform:translateY(-14px);opacity:0}}
/* ---- meal cards ---- */
.meals{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,460px),1fr));gap:16px;align-items:start}
.meal{position:relative;background:var(--card);border:1px solid var(--line);border-radius:var(--rad);padding:16px;box-shadow:var(--sh);overflow:hidden;transition:border-color .4s,background .4s}
.meal:before{content:"";position:absolute;left:0;top:0;bottom:0;width:5px;background:var(--line2);transition:background .4s}
.meal.t-g{border-color:#22c55e66}.meal.t-g:before{background:var(--g)}
.meal.t-y{border-color:#facc1566}.meal.t-y:before{background:var(--y)}
.meal.t-r{border-color:#ef4444aa;box-shadow:var(--sh),0 0 28px #ef444433}.meal.t-r:before{background:var(--r)}
.meal.t-b{border-color:#5b8cff66}.meal.t-b:before{background:var(--blue)}
.meal.t-x,.meal.t-up{opacity:.86}
.meal.t-blood{background:linear-gradient(160deg,#2b0000,#4d0000 55%,#1a0000);border-color:#c00000;box-shadow:0 0 0 1px #ff000033 inset,0 0 40px #ff000033,var(--sh);animation:bp 2.2s infinite}
.meal.t-blood:before{background:linear-gradient(#ff1a1a,#7a0000)}
@keyframes bp{50%{box-shadow:0 0 0 1px #ff000055 inset,0 0 60px #ff000055,var(--sh)}}
.mh{display:flex;align-items:center;gap:12px}
.ic{width:48px;height:48px;border-radius:15px;background:#ffffff0d;border:1px solid var(--line2);display:flex;align-items:center;justify-content:center;font-size:1.6rem;flex:none}
.mt{flex:1;min-width:0}.mt h3{margin:0;font-size:1.08rem;font-weight:800}.mt small{color:var(--mu);font-size:.8rem}
.cnt{font-weight:800;font-size:1.05rem;border-radius:12px;padding:5px 12px;background:#ffffff0d;border:1px solid var(--line2);font-variant-numeric:tabular-nums;white-space:nowrap}
.cnt.ok{color:var(--g);border-color:#22c55e77;background:#22c55e14}
.cd{display:inline-flex;align-items:center;gap:6px;margin:12px 0 4px;padding:7px 13px;border-radius:11px;font-weight:800;font-size:.88rem;font-variant-numeric:tabular-nums;border:1px solid;transition:all .4s}
.cd.g{background:#22c55e1a;color:#4ade80;border-color:#22c55e66}
.cd.y{background:#facc151a;color:var(--y);border-color:#facc1577}
.cd.r{background:#ef44441f;color:#ff6b6b;border-color:var(--r);animation:bk 1s infinite}
.cd.b{background:#5b8cff1a;color:#9db8ff;border-color:#5b8cff66}
.cd.up,.cd.x{background:#ffffff08;color:var(--mu);border-color:var(--line2)}
.cd.blood{background:#5a0000;color:#ffd0d0;border-color:#ff2a2a;box-shadow:0 0 18px #ff000066;animation:bk 1.2s infinite}
.segs{display:flex;gap:5px;margin:12px 0 4px}
.segs i{flex:1;height:9px;border-radius:6px;background:#0a0f1e;border:1px solid var(--line2);position:relative}
.segs i.on{background:linear-gradient(90deg,var(--acc),var(--acc2));border-color:transparent;box-shadow:0 0 10px #ff9f1c66}
.segs i.st{background:repeating-linear-gradient(45deg,#5b8cff,#5b8cff 4px,#3a5bc0 4px,#3a5bc0 8px);border-color:transparent}
.segs i.mk:after{content:"";position:absolute;right:-4px;top:-5px;bottom:-5px;width:2px;background:var(--mint);border-radius:2px}
.segl{display:flex;justify-content:space-between;font-size:.74rem;color:var(--mu)}
.grid3{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin-top:12px}
.cell{position:relative;aspect-ratio:1;border-radius:14px;overflow:hidden;background:#0a0f1e;border:1px solid var(--line2)}
.cell.sk:after{content:"";position:absolute;inset:0;background:linear-gradient(100deg,transparent 30%,#ff9f1c1f 50%,transparent 70%);animation:shm 1.2s infinite}
@keyframes shm{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
.cell img{width:100%;height:100%;object-fit:cover;display:block;cursor:zoom-in;transition:transform .25s}
.cell img:not([src]){opacity:0}
.cell:hover img{transform:scale(1.05)}
.cell.lt{border:2px solid #ff2a2a;box-shadow:0 0 14px #ff000055}
.cell.stg{border:2px dashed #5b8cff;box-shadow:0 0 14px #5b8cff44}
.cell.stg img{cursor:default;opacity:.92}
.cell.empty{background:#0a0f1e88;border:2px dashed #39456b;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#58648c;font-size:1.6rem;gap:2px}
.cell.empty small{font-size:.66rem;font-weight:700;letter-spacing:.5px}
.cell.empty.req{border-color:#ff9f1c77;color:#ffb44d}
.cell.empty.go{cursor:pointer;border-color:var(--acc);color:var(--acc);animation:gl 2s infinite}
.cell.empty.go.late{border-color:#ff2a2a;color:#ff6b6b}
@keyframes gl{50%{box-shadow:0 0 18px #ff9f1c44 inset}}
.cell .tm{position:absolute;top:6px;left:6px;background:#050814cc;border:1px solid #ffffff22;color:#ffe2b3;padding:0 7px;border-radius:8px;font-size:.7rem;font-weight:700;z-index:2}
.ltag{position:absolute;top:6px;right:6px;background:#a00000;color:#fff;padding:0 6px;border-radius:8px;font-size:.66rem;font-weight:800;z-index:2}
.ltag.in{position:static;display:inline-block;margin-left:6px}
.stag{position:absolute;top:6px;left:6px;background:#2a3f8f;color:#fff;padding:0 7px;border-radius:8px;font-size:.66rem;font-weight:800;z-index:2}
.rmx{position:absolute;top:5px;right:5px;width:28px;height:28px;border-radius:50%;margin:0;padding:0;background:#000000b0;color:#fff;font-size:.85rem;box-shadow:0 0 0 1px #ffffff33 inset;z-index:3}
.cmb{position:absolute;bottom:38px;right:6px;background:#2ee6a6;color:#032016;padding:0 7px;border-radius:8px;font-size:.7rem;font-weight:800;z-index:2;cursor:pointer}
.act{position:absolute;bottom:0;left:0;right:0;display:flex;background:#050814e6;z-index:2;border-top:1px solid var(--line2)}
.act button{margin:0;padding:7px 2px;font-size:.78rem;flex:1;border-radius:0;background:transparent;width:auto;box-shadow:none;color:var(--tx)}
.act button.dl{color:#ff8080}
.cell.bad{display:flex;align-items:center;justify-content:center;text-align:center;padding:6px;color:#ff8080;font-size:.72rem;font-weight:700}
.cell.bad:before{content:attr(data-msg)}.cell.bad img{display:none}
.empty-msg{margin:12px 0 0;padding:18px;text-align:center;color:var(--mu);border:2px dashed var(--line2);border-radius:14px}
.tray{margin-top:12px;padding:12px;border-radius:16px;background:#5b8cff12;border:1px solid #5b8cff55}
.tray .tc{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px;text-align:center}
.tray .tc div{background:#0a0f1e;border:1px solid var(--line2);border-radius:11px;padding:6px 2px}
.tray .tc b{display:block;font-size:1.2rem;font-variant-numeric:tabular-nums}.tray .tc span{font-size:.68rem;color:var(--mu)}
.tray .tc .ok b{color:var(--g)}.tray .tc .bad b{color:#ff7070}
.tray .tmsg{margin-top:8px;font-size:.85rem;font-weight:700;text-align:center}
.tray .tmsg.bad{color:#ffb4b4}.tray .tmsg.ok{color:#7df0b4}
.tray .tb{display:flex;gap:8px}.tray .tb button{margin-top:10px}
.tray .tb .soft{flex:0 0 38%}
.blood-ban{margin-top:12px;padding:12px 14px;border-radius:14px;background:linear-gradient(135deg,#7a0000,#3a0000);border:1px solid #ff2a2a;color:#ffe0e0;font-weight:700;font-size:.9rem;display:flex;gap:10px;align-items:flex-start}
.blood-ban .em{font-size:1.8rem;line-height:1;animation:sh2 .9s infinite}
@keyframes sh2{0%,100%{transform:rotate(0)}25%{transform:rotate(-12deg)}75%{transform:rotate(12deg)}}
.notes{margin-top:12px;display:grid;gap:6px}
.note{padding:9px 12px;border-radius:12px;background:#2ee6a612;border:1px solid #2ee6a655;font-size:.86rem}
.note b{color:var(--mint);margin-right:4px}
/* ---- admin ka alert banner: user dashboard ke top par ---- */
.notice-bar{margin:0 0 14px;padding:12px 15px;border-radius:16px;font-weight:700;font-size:.92rem;display:flex;gap:10px;align-items:flex-start;border:1px solid;box-shadow:var(--sh)}
.notice-bar .nb-ic{font-size:1.3rem;line-height:1;flex:none}
.notice-bar .nb-tx{flex:1;min-width:0;word-break:break-word}
.notice-bar time{display:block;font-size:.72rem;opacity:.75;font-weight:600;margin-top:3px}
.notice-bar .nb-x{margin:0 0 0 auto;background:transparent;box-shadow:none;width:auto;padding:2px 8px;color:inherit;opacity:.75;flex:none}
.notice-bar.info{background:#5b8cff14;border-color:#5b8cff66;color:#cfddff}
.notice-bar.warn{background:#facc1518;border-color:#facc1577;color:#ffe9a8}
.notice-bar.urgent{background:linear-gradient(135deg,#7a0000,#3a0000);border-color:#ff2a2a;color:#ffd6d6;animation:bk 1.4s infinite}
.npanel textarea{min-height:90px}
.nlvl{display:flex;gap:8px;margin-top:10px}
.nlvl button{margin:0;flex:1;padding:9px 4px;font-size:.8rem;background:#1c2540;color:#c7cfeb;box-shadow:0 0 0 1px var(--line2) inset}
.nlvl button.on.info{background:#5b8cff33;color:#cfddff;box-shadow:0 0 0 2px #5b8cff}
.nlvl button.on.warn{background:#facc1533;color:#ffe9a8;box-shadow:0 0 0 2px #facc15}
.nlvl button.on.urgent{background:#ef444433;color:#ffb4b4;box-shadow:0 0 0 2px #ef4444}
.ncur{margin-top:12px;padding:10px 12px;border-radius:12px;font-size:.86rem;border:1px solid var(--line2)}
.ncur time{display:block;font-size:.72rem;color:var(--mu);margin-top:3px}
/* ---- admin dashboard ---- */
.dgrid{display:grid;grid-template-columns:1.25fr 1fr;gap:16px;margin-top:16px;align-items:start}
.panel{background:var(--card);border:1px solid var(--line);border-radius:var(--rad);padding:16px;box-shadow:var(--sh)}
.panel h3{margin:0 0 12px;font-size:1rem}
.srow{display:grid;grid-template-columns:44px 1fr auto;gap:10px;align-items:center;padding:10px;border-radius:14px;background:#0a0f1e;border:1px solid var(--line);margin-bottom:8px;border-left:4px solid var(--line2)}
.srow.t-g{border-left-color:var(--g)}.srow.t-y{border-left-color:var(--y)}.srow.t-r{border-left-color:var(--r)}.srow.t-b{border-left-color:var(--blue)}
.srow.t-blood{border-left-color:#ff1a1a;background:linear-gradient(135deg,#3a0000,#0a0f1e)}
.srow .ic{width:44px;height:44px;font-size:1.35rem}
.srow b{display:block}.srow small{color:var(--mu);font-size:.76rem}
.srow .cd{margin:4px 0 0;padding:3px 9px;font-size:.76rem}
.srow .sc{text-align:right}.srow .sc b{font-size:1.1rem;font-variant-numeric:tabular-nums}
.pill{display:inline-block;font-size:.7rem;font-weight:800;padding:2px 9px;border-radius:999px;border:1px solid var(--line2);color:var(--mu);margin-top:3px}
.pill.ok{color:var(--g);border-color:#22c55e66;background:#22c55e14}.pill.bad{color:#ff7070;border-color:#ef444466;background:#ef444414}
.pill.live{color:var(--acc);border-color:#ff9f1c77;background:#ff9f1c14}.pill.blood{color:#fff;background:#8b0000;border-color:#ff2a2a}
.d7{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:6px}
.d7 div{text-align:center;border-radius:12px;padding:8px 2px;border:1px solid var(--line2);background:#0a0f1e}
.d7 b{display:block;font-size:1rem}.d7 span{font-size:.66rem;color:var(--mu)}
.d7 .l4{background:#22c55e22;border-color:#22c55e77}.d7 .l4 b{color:var(--g)}
.d7 .l2,.d7 .l3{background:#facc1514;border-color:#facc1555}.d7 .l2 b,.d7 .l3 b{color:var(--y)}
.d7 .l0,.d7 .l1{background:#ef444414;border-color:#ef444455}.d7 .l0 b,.d7 .l1 b{color:#ff7070}
.alog{list-style:none;margin:10px 0 0;padding:0;display:grid;gap:6px;max-height:320px;overflow:auto}
.alog li{font-size:.85rem;padding:8px 10px;border-radius:10px;background:#0a0f1e;border:1px solid var(--line)}
.alog time{color:var(--acc);font-weight:800;margin-right:6px;font-variant-numeric:tabular-nums}
/* ---- history ---- */
.day{background:var(--card);border:1px solid var(--line);border-radius:var(--rad);padding:14px;margin:0 0 12px;box-shadow:var(--sh)}
.dh{display:flex;align-items:center;gap:10px;cursor:pointer;flex-wrap:wrap}
.dd b{display:block}.dd small{color:var(--mu)}
.chips{display:flex;gap:6px;flex-wrap:wrap;margin-left:auto}
.chip{font-size:.72rem;font-weight:700;padding:3px 9px;border-radius:999px;border:1px solid}
.chip.ok{color:var(--g);border-color:#22c55e55;background:#22c55e14}.chip.bad{color:#ff7070;border-color:#ef444455;background:#ef444414}
.arr{color:var(--acc);font-size:1.1rem}
.hm{margin-top:14px}.hm h4{margin:0 0 4px;font-size:.9rem;color:#c5cdf0}.hm h4 small{color:var(--acc)}
/* ---- login ---- */
.auth{min-height:100vh;min-height:100dvh;display:grid;grid-template-columns:1.15fr 1fr;align-items:center;gap:36px;max-width:1080px;margin:auto;padding:56px 22px 28px}
.brand .logo{width:64px;height:64px;border-radius:20px;background:linear-gradient(135deg,var(--acc),#ff6b6b);display:flex;align-items:center;justify-content:center;font-size:2rem;box-shadow:0 0 34px #ff9f1c66}
.brand .gr{display:inline-block;margin-top:16px;padding:6px 14px;border-radius:999px;background:#ffffff0d;border:1px solid var(--line2);font-weight:700}
.brand h1{margin:12px 0 4px;font-size:2.3rem;font-weight:800}
.brand h1 span{background:linear-gradient(90deg,var(--acc),var(--mint));-webkit-background-clip:text;background-clip:text;color:transparent}
.brand .tag{margin:0 0 14px;font-size:.78rem;letter-spacing:3px;text-transform:uppercase;color:var(--acc);font-weight:800}
.brand .desc{color:#b9c1de;line-height:1.75;margin:0 0 18px}
.feat{list-style:none;margin:0 0 20px;padding:0;display:grid;gap:9px}
.feat li{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:10px 14px;font-size:.92rem;display:flex;gap:10px;align-items:center}
.kpis{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}
.kpis div{text-align:center;border:1px solid var(--line);border-radius:14px;padding:10px 4px;background:#0a0f1eaa}
.kpis b{display:block;font-size:1.3rem;color:var(--acc)}.kpis span{font-size:.72rem;color:var(--mu)}
.lg{background:var(--card);padding:30px 26px;border-radius:24px;box-shadow:var(--sh),0 0 50px #ff9f1c18;border:1px solid #ff9f1c44;position:relative;overflow:hidden;backdrop-filter:blur(14px)}
.lg:before{content:"";position:absolute;top:0;left:0;right:0;height:3px;background:linear-gradient(90deg,var(--acc),var(--mint),var(--acc))}
.lg .lo{font-size:.72rem;letter-spacing:3px;color:var(--acc);font-weight:800;text-transform:uppercase}
.lg h2{margin:6px 0 4px;font-size:1.5rem}
.lg label{display:block;margin:18px 0 6px;font-size:.78rem;color:var(--mu);font-weight:700;letter-spacing:1px;text-transform:uppercase}
input.code{width:100%;padding:14px;font-size:1.2rem;text-align:center;border-radius:14px;border:1px solid var(--line2);background:#070b16;color:var(--tx);letter-spacing:.3em;outline:0;font-family:inherit}
input.code:focus{border-color:var(--acc);box-shadow:0 0 0 3px #ff9f1c33}
.lg .note2{margin:14px 0 0;font-size:.8rem;color:var(--mu);line-height:1.5}
.secure{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:16px}
.secure span{font-size:.72rem;color:var(--mu);border:1px solid var(--line2);border-radius:20px;padding:3px 10px}
/* ---- overlays / sheets ---- */
.ov{position:fixed;inset:0;background:#03050fe6;display:none;align-items:center;justify-content:center;z-index:200;padding:16px;backdrop-filter:blur(6px);-webkit-backdrop-filter:blur(6px)}
.sheet{background:var(--card2);width:100%;max-width:440px;max-height:92vh;max-height:92dvh;overflow:auto;padding:22px;border-radius:24px;border:1px solid var(--line2);box-shadow:0 0 60px #0009;animation:pop .3s;text-align:center}
@keyframes pop{from{transform:scale(.9);opacity:0}}
.sheet .big{font-size:3rem;animation:ring 1s infinite}
@keyframes ring{0%,100%{rotate:0deg}20%{rotate:-14deg}40%{rotate:14deg}60%{rotate:-8deg}80%{rotate:8deg}}
.sheet h2{margin:6px 0 6px;font-size:1.3rem}.sheet p{color:#c3cae4;margin:0 0 6px;line-height:1.6}
.sheet.blood{background:linear-gradient(170deg,#3a0000,#1a0000);border-color:#ff2a2a;box-shadow:0 0 70px #ff000044}
.sheet.blood h2{color:#ff6b6b}
.sheet .wide{width:100%;margin-top:10px;padding:11px}
#pop .sheet{border-color:#ef4444}
#pop h2{color:#ff7a7a}
textarea{width:100%;min-height:130px;margin-top:10px;padding:12px;border-radius:14px;border:1px solid #ff2a2a88;background:#0d0003;color:#fff;font:inherit;font-size:1rem;resize:vertical;outline:0}
textarea:focus{box-shadow:0 0 0 3px #ff2a2a33}
.wcbar{display:flex;justify-content:space-between;gap:8px;margin-top:8px;font-size:.85rem;font-weight:700;text-align:left}
.wcn{padding:3px 10px;border-radius:999px;font-variant-numeric:tabular-nums;white-space:nowrap}
.wcn.bad{background:#ff000026;color:#ff8a8a;border:1px solid #ff2a2a}.wcn.ok{background:#22c55e22;color:#7df0b4;border:1px solid #22c55e}
.bad{color:#ff9a9a}.ok{color:#7df0b4}
.rpic{display:flex;gap:10px;align-items:center;margin-top:12px}
.rpic img{width:72px;height:72px;object-fit:cover;border-radius:12px;border:2px solid #ff2a2a}
.rpic button{margin:0}
.brow{display:flex;gap:8px}.brow button{flex:1}
#vw{padding:0}
#vw .vbox{width:100%;max-width:980px;max-height:100dvh;display:grid;grid-template-columns:1.4fr 1fr;background:var(--card2);border-radius:22px;overflow:hidden;border:1px solid var(--line2);position:relative;animation:pop .3s}
#vw .vimg{background:#000;display:flex;align-items:center;justify-content:center;min-height:300px}
#vw .vimg img{max-width:100%;max-height:86dvh;display:block}
#vw .vimg img.ld{filter:blur(6px);opacity:.7}
#vw .vp{padding:18px;overflow:auto;max-height:86dvh;text-align:left}
#vw .x{position:absolute;top:10px;right:10px;width:40px;height:40px;border-radius:50%;margin:0;padding:0;background:#000000aa;color:#fff;z-index:5;box-shadow:0 0 0 1px #ffffff33 inset}
.vh{font-size:1rem;margin-bottom:10px}
.vr{padding:12px;border-radius:14px;background:#4a0000;border:1px solid #ff2a2a;margin-bottom:12px}
.vr h4{margin:0 0 4px;color:#ff9a9a}.vr p{margin:0;white-space:pre-wrap;word-break:break-word}
.cml{display:grid;gap:8px}
.cmi{position:relative;padding:10px 12px;border-radius:12px;background:#2ee6a612;border:1px solid #2ee6a644}
.cmi div{display:flex;justify-content:space-between;font-size:.78rem}.cmi div b{color:var(--mint)}.cmi time{color:var(--mu)}
.cmi p{margin:4px 0 0;white-space:pre-wrap;word-break:break-word}
.cmi button{position:absolute;bottom:6px;right:6px}
.cmf textarea{min-height:80px;border-color:var(--line2);background:#0a0f1e}
#up{position:fixed;left:0;right:0;bottom:0;background:linear-gradient(180deg,#121a33f5,#0a0f1e);border-top:1px solid var(--acc);text-align:center;padding:16px 16px calc(16px + env(safe-area-inset-bottom));display:none;z-index:350;border-radius:22px 22px 0 0;box-shadow:0 -10px 40px #ff9f1c33;font-weight:700}
#up .pg{height:8px;background:#0a0f1e;border:1px solid var(--line2);border-radius:6px;margin:10px auto 0;max-width:420px;overflow:hidden}
#up .pg i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),var(--mint));width:0;transition:width .3s}
#fl{z-index:380}
#fl img{width:min(60vw,240px);animation:pop .35s;filter:drop-shadow(0 0 30px #ff9f1c66)}
#fl.no img{filter:drop-shadow(0 0 30px #ff3d71aa);animation:pop .35s,shk .5s .35s}
#fl h2{color:#fff}
@keyframes shk{25%{transform:translateX(-12px)}75%{transform:translateX(12px)}}
/* ---- responsive ---- */
@media(max-width:900px){.dgrid{grid-template-columns:1fr}}
@media(max-width:820px){.auth{grid-template-columns:1fr;gap:18px;padding:56px 16px 24px}.panelL{order:-1}.brand h1{font-size:1.8rem}}
@media(max-width:700px){
 .wrap{padding:0 12px calc(104px + env(safe-area-inset-bottom))}
 .top{margin:0 -12px 12px;padding:10px 12px}
 .bm b{font-size:.98rem}.lgo{width:38px;height:38px}
 .rt button.ghost{padding:6px 9px;font-size:.78rem}
 .tabs{position:fixed;left:10px;right:10px;bottom:calc(10px + env(safe-area-inset-bottom));z-index:70;width:auto;margin:0;padding:6px;border-radius:20px;background:#0c1224f5;box-shadow:0 10px 40px #000c,0 0 0 1px #ff9f1c33}
 .tabs button{flex:1;flex-direction:column;gap:1px;padding:7px 4px;font-size:.74rem;justify-content:center}
 .tabs i{font-size:1.3rem}
 .stats{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
 .stat b{font-size:1.45rem}
 .meal{padding:14px;border-radius:18px}
 .ic{width:42px;height:42px;font-size:1.4rem}
 .grid3{gap:7px}
 .act button{font-size:.7rem;padding:6px 1px}
 .chips{margin-left:0;width:100%}
 .lg{padding:24px 18px}
 .ov{align-items:flex-end;padding:0}
 .sheet{max-width:none;border-radius:24px 24px 0 0;padding:20px 18px calc(20px + env(safe-area-inset-bottom));animation:up .3s}
 @keyframes up{from{transform:translateY(40px);opacity:0}}
 #vw .vbox{grid-template-columns:1fr;border-radius:22px 22px 0 0;max-height:96dvh;overflow:auto}
 #vw .vimg img{max-height:55dvh}#vw .vp{max-height:none}
 .d7 span{font-size:.6rem}
 #lb{top:10px;right:10px}
}
@media(max-width:380px){.cnt{padding:4px 8px;font-size:.92rem}.mt small{font-size:.72rem}.tray .tc b{font-size:1rem}.cell .tm{font-size:.62rem}}
</style></head><body class="notranslate" translate="no">
<div id="toasts"></div>
<button id="lb" onclick="toggleLang()" hidden>EN</button>
<div id="app"><div class="center"><div class="spin"></div></div></div>
<input type="file" id="fi" accept="image/*" hidden>
<input type="file" id="fl1" accept="image/*" hidden>
<div id="pop" class="ov"><div class="sheet"><div class="big">⚠️</div><h2 data-t="popT"></h2><p data-t="popB"></p>
 <button id="popb" onclick="goPick()"></button><button class="ghost wide" onclick="closePop()" data-t="cancel"></button></div></div>
<div id="sa" class="ov"><div class="sheet" id="sas"><div class="big" id="sai">🔔</div><h2 id="sat"></h2><p id="sap"></p>
 <button id="sab1"></button><button class="ghost wide" id="sab2" onclick="closeSA()"></button></div></div>
<div id="rm" class="ov"><div class="sheet blood"><div class="big">😡</div><h2 id="rmt"></h2><p id="rmp"></p>
 <textarea id="rmx" maxlength="1200" oninput="rmCheck()" data-tp="rmPh"></textarea>
 <div class="wcbar"><span id="rmc" class="wcn bad"></span><span id="rmh"></span></div>
 <div class="rpic"><img id="rmi" alt="" hidden><button id="rmf" class="soft" onclick="$('fl1').click()"></button></div>
 <div class="brow"><button class="soft" onclick="closeRM()" data-t="cancel"></button><button id="rms" class="bloodb" onclick="submitLate()" data-t="rmSend"></button></div></div></div>
<div id="vw" class="ov" onclick="if(event.target===this)closeView()"><div class="vbox"><button class="x" onclick="closeView()">✕</button>
 <div class="vimg"><img id="vimg" alt=""></div><div class="vp" id="vp"></div></div></div>
<div id="up"></div>
<div id="fl" class="ov" style="flex-direction:column;text-align:center"><img id="flimg" alt=""><h2 id="fltx"></h2></div>
<script>window.CFG=__CFG__;</script>
<script>
"use strict";
const CFG=window.CFG,$=id=>document.getElementById(id),app=$("app");
const ls={g:k=>{try{return localStorage.getItem(k)}catch(e){return null}},s:(k,v)=>{try{localStorage.setItem(k,v)}catch(e){}},d:k=>{try{localStorage.removeItem(k)}catch(e){}}};
let LANG=ls.g("lang")==="en"?"en":"hi";

/* ---------- 52 random swagat sandesh ---------- */
const GREET=[["🌸 नमस्ते! आज का दिन शानदार हो","🌸 Namaste! Have a wonderful day"],["🙏 स्वागत है! सेहत ही असली दौलत है","🙏 Welcome! Health is the real wealth"],
["🥗 अच्छा खाओ, खुश रहो!","🥗 Eat well, stay happy!"],["☀️ नई सुबह, नई ऊर्जा — चलिए शुरू करें","☀️ New morning, new energy — let's begin"],
["💪 हर थाली सेहत की ओर एक कदम","💪 Every plate is a step towards health"],["🍛 घर का खाना, सबसे प्यारा खाना","🍛 Home food is the best food"],
["🌿 हरी सब्ज़ियाँ, खुशहाल ज़िंदगी","🌿 Green veggies, happy life"],["😊 मुस्कुराइए, आप सही राह पर हैं","😊 Smile, you are on the right track"],
["🌼 स्वागत है! आज भी समय पर फोटो डालें","🌼 Welcome! Upload on time today too"],["🍎 रोज़ एक फल, सेहत हर पल","🍎 A fruit a day keeps you healthy all the way"],
["🔥 आपकी मेहनत रंग ला रही है","🔥 Your effort is paying off"],["💧 पानी पिएँ, ताज़गी पाएँ","💧 Drink water, stay fresh"],
["🌞 सुप्रभात! नाश्ता मत छोड़िए","🌞 Good morning! Don't skip breakfast"],["🍲 संतुलित आहार, स्वस्थ परिवार","🍲 Balanced diet, healthy family"],
["✨ छोटी आदतें, बड़े बदलाव","✨ Small habits, big changes"],["🏆 आज भी चैंपियन बनिए!","🏆 Be a champion today too!"],
["🌈 खुश मन, स्वस्थ तन","🌈 Happy mind, healthy body"],["🥕 रंग-बिरंगी थाली, सेहत निराली","🥕 Colourful plate, great health"],
["🙌 फिर से स्वागत है!","🙌 Welcome back!"],["🍵 एक कप सुकून और ढेर सारी ऊर्जा","🍵 A cup of calm and lots of energy"],
["🌻 आपका दिन मंगलमय हो","🌻 Wishing you a blessed day"],["🥦 सेहत से बड़ा कोई धन नहीं","🥦 No wealth is greater than health"],
["⭐ आप शानदार कर रहे हैं, जारी रखिए","⭐ You're doing great, keep going"],["🍚 समय पर खाना, सेहत का खज़ाना","🍚 Eating on time is a treasure of health"],
["🎯 आज का लक्ष्य: चारों भोजन पूरे","🎯 Today's goal: all four meals done"],["🌙 शुभ संध्या! दिन की थकान भूलिए","🌙 Good evening! Leave the day's tiredness behind"],
["💚 अपने शरीर से प्यार कीजिए","💚 Love your body"],["🍋 ताज़गी भरा स्वागत!","🍋 A refreshing welcome!"],
["🧘 धीरे खाइए, अच्छे से चबाइए","🧘 Eat slowly, chew well"],["🎉 स्वागत है! आज का दिन आपका है","🎉 Welcome! Today is your day"],
["🌾 अन्न का सम्मान, सेहत का वरदान","🌾 Respect food, be blessed with health"],["🫶 आपकी सेहत हमारी प्राथमिकता","🫶 Your health is our priority"],
["🍇 मीठा कम, फल ज़्यादा","🍇 Less sugar, more fruit"],["🚀 चलिए, आज भी रिकॉर्ड बनाते हैं","🚀 Let's set a record today too"],
["🌺 नमस्कार! सब कुशल मंगल?","🌺 Hello! Hope all is well"],["🥣 अच्छी शुरुआत, आधी जीत","🥣 A good start is half the win"],
["💫 हर दिन बेहतर, हर थाली बेहतर","💫 Better every day, better every plate"],["🍅 ताज़ा खाइए, तंदुरुस्त रहिए","🍅 Eat fresh, stay fit"],
["🌤️ आज का मौसम भी आपकी तरह खुशनुमा","🌤️ The weather is as cheerful as you"],["👏 नियमितता ही सफलता की कुंजी है","👏 Consistency is the key to success"],
["🥜 थोड़ा खाइए, पर सही खाइए","🥜 Eat a little, but eat right"],["🌱 आज एक अच्छी आदत और जोड़िए","🌱 Add one more good habit today"],
["😇 सुकून भरा भोजन, सुकून भरा मन","😇 Peaceful meal, peaceful mind"],["🍽️ आपकी थाली का इंतज़ार है!","🍽️ We're waiting for your plate!"],
["🌄 हर सुबह एक नया मौका","🌄 Every morning is a new chance"],["💐 स्वागत है — खुश रहिए, स्वस्थ रहिए","💐 Welcome — stay happy, stay healthy"],
["🥇 अनुशासन ही असली ताकत है","🥇 Discipline is the real strength"],["🍊 विटामिन भरपूर, थकान दूर","🍊 Full of vitamins, no more tiredness"],
["🤗 आपको देखकर अच्छा लगा!","🤗 Good to see you!"],["🪔 शुभ दिन! सेहत और खुशियाँ साथ रहें","🪔 Have a good day! Health and happiness to you"],
["🥥 सादा खाना, ऊँचे विचार","🥥 Simple food, high thinking"],["🌟 आज भी समय पर, हमेशा की तरह!","🌟 On time today, as always!"]];
const GI=Math.floor(Math.random()*GREET.length),greetTxt=()=>GREET[GI][LANG==="hi"?0:1];

/* ---------- poori site: Hindi ya English ---------- */
const T={hi:{app:"दैनिक आहार फोटो",loading:"लोड हो रहा है…",locating:"लोकेशन जाँची जा रही है…",
 nfTitle:"पेज नहीं मिला",nfSub:"यह पेज अभी उपलब्ध नहीं है।",noRefresh:"कृपया बार-बार रिफ्रेश करने की कोशिश न करें",
 srvErr:"सर्वर से कनेक्ट नहीं हो पा रहा",dataErr:"डेटा लोड नहीं हुआ",tryLater:"थोड़ी देर बाद फिर कोशिश करें।",
 tag:"दैनिक भोजन ट्रैकिंग प्लेटफ़ॉर्म",desc:"स्वस्थ आदतें रोज़ के छोटे-छोटे कदमों से बनती हैं। नाश्ते से रात के खाने तक, हर भोजन का साफ़ और सुरक्षित रिकॉर्ड — समय पर रिमाइंडर, आसान अपलोड और पिछले 30 दिनों की हिस्ट्री, सब एक जगह।",
 f1:"चार भोजन की ट्रैकिंग — नाश्ता, दोपहर, शाम और रात",f2:"हर भोजन पर लाइव टाइमर और रिमाइंडर",f3:"हर फोटो पर एडमिन की टिप्पणी",f4:"मोबाइल और कंप्यूटर, दोनों पर तेज़",
 k1:"भोजन / दिन",k2:"फोटो / भोजन",k3:"दिन हिस्ट्री",lgHead:"लॉगिन",welcome:"स्वागत है 👋",lgSub:"आगे बढ़ने के लिए अपना एक्सेस कोड दर्ज करें।",
 codeLbl:"एक्सेस कोड",lgBtn:"🔐 लॉगिन करें",lgNote:"कोड गोपनीय है — किसी के साथ साझा न करें। लॉगिन 30 दिन तक याद रहेगा।",
 sec1:"🔒 एन्क्रिप्टेड",sec2:"📍 लोकेशन सुरक्षित",sec3:"⚡ तेज़",lgOk:"✅ लॉगिन सफल",lgFail:"❌ गलत कोड",left:n=>`${n} कोशिश बाकी`,noResp:"❌ सर्वर से जवाब नहीं मिला",
 user:"👤 यूज़र",admin:"👑 एडमिन",adminShort:"एडमिन",logout:"बाहर",locOk:"लोकेशन सत्यापित ✅",
 tToday:"आज",tHist:"हिस्ट्री",tDash:"डैशबोर्ड",tPhotos:"फोटो",
 breakfast:"नाश्ता",lunch:"दोपहर का खाना",snack:"शाम का नाश्ता",dinner:"रात का खाना",
 range:(a,b)=>`${a}–${b} फोटो`,minLbl:n=>`न्यूनतम ${n}`,startsIn:"⏰ शुरू होने में",left2:"⏳ बाकी समय",graceLeft:"😡 अतिरिक्त समय बाकी",ended:"🔒 समय समाप्त",
 noPhoto:"अभी कोई फोटो नहीं",addBtn:n=>`📷 फोटो चुनें (${n} और जा सकती हैं)`,full:"✅ सीमा पूरी (5/5)",soon:"⏳ अपलोड जल्द शुरू होगा",closed:"🔒 अपलोड बंद",
 lateBtn:"😡 देर से 1 फोटो जोड़ें (कारण ज़रूरी)",lateUsed:"😡 देर वाली फोटो जमा हो चुकी",need:"ज़रूरी",opt:"वैकल्पिक",late:"देर से",staged:"सेव नहीं",
 replace:"🔄",del:"🗑",cmt:"💬",graceBan:(g,w)=>`समय खत्म! अब सिर्फ ${g} मिनट का अतिरिक्त समय — केवल 1 फोटो, कारण के साथ (कम से कम ${w} शब्द)।`,
 notes:"💬 एडमिन की टिप्पणी",
 trSel:"चुनी गई",trSaved:"सेव हुई",trNeed:"और ज़रूरी",trCan:"और जा सकती",
 trMsgNeed:(k,mn)=>`❗ कम से कम ${mn} फोटो ज़रूरी — ${k} और चुनें, तभी सबमिट होगा`,trMsgOk:n=>`✅ तैयार! ${n} फोटो सबमिट करें`,
 trMore:"➕ और चुनें",trSubmit:n=>`✅ ${n} फोटो सबमिट करें`,trClear:"सब हटाएँ",maxMsg:n=>`❌ अधिकतम ${n} फोटो ही हो सकती हैं`,
 minMsg:(k,mn)=>`❌ कम से कम ${mn} फोटो ज़रूरी हैं — अभी ${k} और चुनें`,trimMsg:n=>`⚠️ सिर्फ ${n} फोटो और जोड़ सकते हैं — बाकी हटा दी गईं`,
 remNeed:(n,mn,c,mins)=>`❗ ${n}: अपलोड का समय चालू है — कम से कम ${mn} फोटो चाहिए (${c} हुईं), ${mins} मिनट बाकी।`,
 remMiss:(n,mn)=>`🚫 ${n}: समय निकल गया, ज़रूरी ${mn} फोटो पूरी नहीं हुईं।`,remNext:(n,a,b)=>`🔔 अगला भोजन: ${n} — ${a} से ${b}`,
 sToday:"आज की फोटो",sMeals:"पूरे भोजन",sStreak:"लगातार दिन",sLate:"देर से",sCmt:"टिप्पणियाँ",
 popT:"ज़रूरी सूचना",popB:"कृपया सेल्फी या कोई भी निजी फोटो अपलोड न करें। केवल खाने की थाली / डिश की साफ़ फोटो चुनें। फोटो पहले प्रीव्यू में आएँगी — सबमिट करने पर ही सेव होंगी।",
 popBtn:"✅ समझ गया — फोटो चुनें",popWait:n=>`⏳ ${n} सेकंड…`,cancel:"रद्द करें",
 saStart:n=>`${n} का समय शुरू हो गया!`,saStartP:(c,mn,mx)=>`${c} तक कम से कम ${mn} और अधिकतम ${mx} फोटो सबमिट करें। सिर्फ खाने की फोटो डालें।`,
 saGrace:n=>`${n} का समय खत्म!`,saGraceP:(g,w)=>`अब ${g} मिनट का अतिरिक्त समय है — सिर्फ 1 फोटो, कम से कम ${w} शब्दों के कारण के साथ।`,
 saAdd:"📷 अभी फोटो चुनें",saLater:"बाद में",saOk:"ठीक है",
 rmT:n=>`${n} — देर से फोटो`,rmP:w=>`देर होने का कारण हिंदी या English में लिखें (कम से कम ${w} शब्द)। सही कारण के बिना फोटो सेव नहीं होगी।`,
 rmPh:"यहाँ कारण लिखें… / Write your reason here…",wc:(n,w)=>`${n}/${w} शब्द`,wMore:k=>`${k} शब्द और लिखें`,wRep:"एक ही शब्द बार-बार न लिखें",
 wJunk:"सही शब्दों में कारण लिखें",wLong:"कारण बहुत लंबा है",wOk:"✅ कारण मान्य है",wPic:"📷 अब फोटो चुनें",rmPick:"📷 फोटो चुनें",rmChange:"🔄 दूसरी फोटो",rmSend:"😡 कारण सहित भेजें",
 saving:(i,n)=>`⏳ ${n} फोटो सेव हो रही हैं… (${i}/${n} तैयार)`,saved:n=>`✅ ${n} फोटो सेव हो गई`,replaced:"✅ फोटो बदल दी गई",deleted:"🗑 फोटो हटा दी गई",
 delQ:"क्या आप यह फोटो हटाना चाहते हैं?",onlyImg:"❌ सिर्फ फोटो चुनें",uploadOff:"⏰ इस समय अपलोड बंद है",prepFail:"❌ यह फोटो पढ़ी नहीं जा सकी",
 vReason:"😡 देर का कारण",vCm:"💬 टिप्पणियाँ",vNoCm:"अभी कोई टिप्पणी नहीं",vPh:"टिप्पणी लिखें… (यूज़र को दिखेगी)",vSend:"भेजें",
 cAdded:"💬 टिप्पणी जोड़ दी गई",cDel:"टिप्पणी हटा दी गई",newCm:n=>`💬 एडमिन ने ${n} नई टिप्पणी की है`,
 hTitle:"🗂️ पिछले 30 दिनों की हिस्ट्री",hLoad:"⏳ हिस्ट्री लोड हो रही है…",hEmpty:"अभी कोई पिछला रिकॉर्ड नहीं है",hDays:"दिन का रिकॉर्ड",hTot:"कुल फोटो",photos:n=>`${n} फोटो`,
 dToday:"🖼️ आज की सभी फोटो",uToday:"📤 आज के भोजन",schT:"⏰ आज का शेड्यूल",d7:"📅 पिछले 7 दिन (पूरे भोजन)",alogT:"🔔 अलर्ट (आज)",alogE:"अभी कोई अलर्ट नहीं",
 notifOn:"🔔 नोटिफिकेशन चालू करें",refresh:"🔄 रिफ्रेश",refreshed:"✅ ताज़ा हो गया",
 noticeTitle:"📢 यूज़र के डैशबोर्ड पर अलर्ट भेजें",noticePh:"यहाँ संदेश लिखें… यह यूज़र के डैशबोर्ड के सबसे ऊपर दिखेगा",noticeSend:"📢 भेजें",
 noticeClearBtn:"🗑 हटाएँ",noticeCur:"अभी दिख रहा संदेश",noticeNone:"अभी कोई अलर्ट नहीं लगाया गया",noticeSent:"✅ अलर्ट भेज दिया गया",
 noticeClearedT:"🗑 अलर्ट हटा दिया गया",lvlInfo:"ℹ️ जानकारी",lvlWarn:"⚠️ चेतावनी",lvlUrgent:"🚨 ज़रूरी",E_NEMPTY:"❌ संदेश खाली है",
 stUp:"आने वाला",stPre:"जल्द शुरू",stLive:"चालू",stGrace:"😡 अतिरिक्त समय",stOk:"✅ पूरा",stMiss:"❌ अधूरा",
 aPre:n=>`⏰ ${n} 10 मिनट में शुरू होगा`,aStart:(n,mn,mx)=>`🔔 ${n} का समय शुरू — यूज़र को ${mn}–${mx} फोटो डालनी हैं`,
 aEnd:(n,c,mn,g)=>`⌛ ${n} का समय खत्म — ${c}/${mn} फोटो। ${g} मिनट का अतिरिक्त समय शुरू`,aFinal:(n,c,ok)=>`${ok?"✅":"❌"} ${n} बंद — कुल ${c} फोटो${ok?"":" (अधूरा)"}`,
 aLive:(n,c,mn)=>`🟢 ${n} अभी चालू है — ${c}/${mn} फोटो`,newPhoto:n=>`📸 नई फोटो आई: ${n}`,aTitle:"📢 एडमिन अलर्ट",
 E_LOCATION:"🚫 यह लोकेशन मान्य नहीं है, फोटो सेव नहीं हुई",E_TIME:"⏰ अपलोड का समय समाप्त हो चुका है",E_MAX:"❌ इस भोजन में अधिकतम 5 फोटो ही हो सकती हैं",
 E_MINREQ:"❌ कम से कम 3 फोटो एक साथ सबमिट करें",E_NOPIC:"❌ पहले फोटो चुनें",E_EXPIRED:"❌ अब इस फोटो में बदलाव नहीं हो सकता",E_TOOBIG:"❌ फोटो बहुत बड़ी है",
 E_NOTIMG:"❌ सिर्फ फोटो अपलोड करें",E_CLOSED:"⏰ अभी साइट बंद है",E_SESSION:"🔐 सेशन खत्म, पेज दोबारा खोलें",E_DENIED:"🔒 यह काम आपके लिए अनुमत नहीं है",
 E_FAIL:"❌ सेव नहीं हो सका, फिर कोशिश करें",E_DECRYPT:"⚠️ फोटो पढ़ी नहीं जा सकी",E_NOTFOUND:"⚠️ फोटो नहीं मिली",E_RSHORT:"❌ कारण कम से कम 20 शब्दों का होना चाहिए",
 E_RSPAM:"❌ कारण सही शब्दों में लिखें (एक ही शब्द बार-बार नहीं)",E_RLONG:"❌ कारण बहुत लंबा है",E_LATEUSED:"❌ देर से सिर्फ 1 फोटो डाल सकते हैं",E_CEMPTY:"❌ टिप्पणी खाली है",E_LOCKED:"🔒 लॉक"},
en:{app:"Daily Diet Photo",loading:"Loading…",locating:"Checking location…",
 nfTitle:"Page not found",nfSub:"This page is not available right now.",noRefresh:"Please don't try to refresh again and again",
 srvErr:"Can't connect to the server",dataErr:"Couldn't load data",tryLater:"Please try again in a little while.",
 tag:"Daily Meal Tracking Platform",desc:"Healthy habits are built with small daily steps. A clean, secure record of every meal from breakfast to dinner — on-time reminders, easy uploads and 30 days of history, all in one place.",
 f1:"Four meals tracked — breakfast, lunch, snack and dinner",f2:"Live timer and reminder for every meal",f3:"Admin comments on every photo",f4:"Fast on both mobile and computer",
 k1:"meals / day",k2:"photos / meal",k3:"days history",lgHead:"Login",welcome:"Welcome 👋",lgSub:"Enter your access code to continue.",
 codeLbl:"Access code",lgBtn:"🔐 Log in",lgNote:"Your code is private — never share it. Login is remembered for 30 days.",
 sec1:"🔒 Encrypted",sec2:"📍 Location locked",sec3:"⚡ Fast",lgOk:"✅ Login successful",lgFail:"❌ Wrong code",left:n=>`${n} attempts left`,noResp:"❌ No response from server",
 user:"👤 User",admin:"👑 Admin",adminShort:"Admin",logout:"Logout",locOk:"Location verified ✅",
 tToday:"Today",tHist:"History",tDash:"Dashboard",tPhotos:"Photos",
 breakfast:"Breakfast",lunch:"Lunch",snack:"Evening snack",dinner:"Dinner",
 range:(a,b)=>`${a}–${b} photos`,minLbl:n=>`min ${n}`,startsIn:"⏰ Starts in",left2:"⏳ Time left",graceLeft:"😡 Extra time left",ended:"🔒 Time over",
 noPhoto:"No photos yet",addBtn:n=>`📷 Choose photos (${n} more allowed)`,full:"✅ Limit reached (5/5)",soon:"⏳ Upload opens soon",closed:"🔒 Upload closed",
 lateBtn:"😡 Add 1 late photo (reason required)",lateUsed:"😡 Late photo already submitted",need:"Required",opt:"Optional",late:"Late",staged:"Not saved",
 replace:"🔄",del:"🗑",cmt:"💬",graceBan:(g,w)=>`Time is over! Only ${g} minutes of extra time — just 1 photo, with a reason (at least ${w} words).`,
 notes:"💬 Admin comments",
 trSel:"Selected",trSaved:"Saved",trNeed:"Still needed",trCan:"Can add",
 trMsgNeed:(k,mn)=>`❗ At least ${mn} photos required — choose ${k} more to submit`,trMsgOk:n=>`✅ Ready! Submit ${n} photos`,
 trMore:"➕ Add more",trSubmit:n=>`✅ Submit ${n} photos`,trClear:"Clear all",maxMsg:n=>`❌ Maximum ${n} photos allowed`,
 minMsg:(k,mn)=>`❌ At least ${mn} photos are required — choose ${k} more`,trimMsg:n=>`⚠️ Only ${n} more photos allowed — extra ones removed`,
 remNeed:(n,mn,c,mins)=>`❗ ${n}: upload time is on — at least ${mn} photos needed (${c} done), ${mins} min left.`,
 remMiss:(n,mn)=>`🚫 ${n}: time passed, the required ${mn} photos were not completed.`,remNext:(n,a,b)=>`🔔 Next meal: ${n} — ${a} to ${b}`,
 sToday:"Photos today",sMeals:"Meals done",sStreak:"Day streak",sLate:"Late",sCmt:"Comments",
 popT:"Important",popB:"Please don't upload selfies or any personal photo. Choose only a clear photo of the food plate / dish. Photos first appear in a preview — they are saved only when you submit.",
 popBtn:"✅ Got it — choose photos",popWait:n=>`⏳ ${n}s…`,cancel:"Cancel",
 saStart:n=>`${n} time has started!`,saStartP:(c,mn,mx)=>`Submit at least ${mn} and at most ${mx} photos before ${c}. Food photos only.`,
 saGrace:n=>`${n} time is over!`,saGraceP:(g,w)=>`You now have ${g} minutes of extra time — only 1 photo, with a reason of at least ${w} words.`,
 saAdd:"📷 Choose photos now",saLater:"Later",saOk:"OK",
 rmT:n=>`${n} — late photo`,rmP:w=>`Write the reason for the delay in Hindi or English (at least ${w} words). Without a proper reason the photo won't be saved.`,
 rmPh:"यहाँ कारण लिखें… / Write your reason here…",wc:(n,w)=>`${n}/${w} words`,wMore:k=>`write ${k} more words`,wRep:"Don't repeat the same words",
 wJunk:"Write the reason in real words",wLong:"Reason is too long",wOk:"✅ Reason is valid",wPic:"📷 Now choose a photo",rmPick:"📷 Choose photo",rmChange:"🔄 Change photo",rmSend:"😡 Submit with reason",
 saving:(i,n)=>`⏳ Saving ${n} photos… (${i}/${n} ready)`,saved:n=>`✅ ${n} photos saved`,replaced:"✅ Photo replaced",deleted:"🗑 Photo deleted",
 delQ:"Do you want to delete this photo?",onlyImg:"❌ Please choose photos only",uploadOff:"⏰ Upload is closed right now",prepFail:"❌ This photo could not be read",
 vReason:"😡 Late reason",vCm:"💬 Comments",vNoCm:"No comments yet",vPh:"Write a comment… (visible to the user)",vSend:"Send",
 cAdded:"💬 Comment added",cDel:"Comment deleted",newCm:n=>`💬 Admin added ${n} new comment(s)`,
 hTitle:"🗂️ Last 30 days history",hLoad:"⏳ Loading history…",hEmpty:"No past records yet",hDays:"days recorded",hTot:"total photos",photos:n=>`${n} photos`,
 dToday:"🖼️ All photos today",uToday:"📤 Today's meals",schT:"⏰ Today's schedule",d7:"📅 Last 7 days (meals done)",alogT:"🔔 Alerts (today)",alogE:"No alerts yet",
 notifOn:"🔔 Turn on notifications",refresh:"🔄 Refresh",refreshed:"✅ Refreshed",
 noticeTitle:"📢 Send an alert to the user's dashboard",noticePh:"Write your message here… it will show at the very top of the user's dashboard",noticeSend:"📢 Send",
 noticeClearBtn:"🗑 Clear",noticeCur:"Currently showing",noticeNone:"No alert set right now",noticeSent:"✅ Alert sent",
 noticeClearedT:"🗑 Alert cleared",lvlInfo:"ℹ️ Info",lvlWarn:"⚠️ Warning",lvlUrgent:"🚨 Urgent",E_NEMPTY:"❌ Message is empty",
 stUp:"Upcoming",stPre:"Opening soon",stLive:"Live",stGrace:"😡 Extra time",stOk:"✅ Done",stMiss:"❌ Missed",
 aPre:n=>`⏰ ${n} starts in 10 minutes`,aStart:(n,mn,mx)=>`🔔 ${n} time started — user must upload ${mn}–${mx} photos`,
 aEnd:(n,c,mn,g)=>`⌛ ${n} time over — ${c}/${mn} photos. ${g} min extra time started`,aFinal:(n,c,ok)=>`${ok?"✅":"❌"} ${n} closed — ${c} photos total${ok?"":" (incomplete)"}`,
 aLive:(n,c,mn)=>`🟢 ${n} is live now — ${c}/${mn} photos`,newPhoto:n=>`📸 New photo: ${n}`,aTitle:"📢 Admin alert",
 E_LOCATION:"🚫 This location is not allowed, photo not saved",E_TIME:"⏰ Upload time is over",E_MAX:"❌ Maximum 5 photos allowed for this meal",
 E_MINREQ:"❌ Submit at least 3 photos together",E_NOPIC:"❌ Choose photos first",E_EXPIRED:"❌ This photo can't be changed anymore",E_TOOBIG:"❌ Photo is too large",
 E_NOTIMG:"❌ Upload photos only",E_CLOSED:"⏰ Site is closed right now",E_SESSION:"🔐 Session over, please reopen the page",E_DENIED:"🔒 Not allowed for you",
 E_FAIL:"❌ Couldn't save, please try again",E_DECRYPT:"⚠️ Photo could not be read",E_NOTFOUND:"⚠️ Photo not found",E_RSHORT:"❌ Reason must be at least 20 words",
 E_RSPAM:"❌ Write the reason in proper words (no repeating)",E_RLONG:"❌ Reason is too long",E_LATEUSED:"❌ Only 1 late photo allowed",E_CEMPTY:"❌ Comment is empty",E_LOCKED:"🔒 Locked"}};
function t(k,...a){const v=(T[LANG]&&T[LANG][k]!==undefined)?T[LANG][k]:T.hi[k];return typeof v==="function"?v(...a):(v===undefined?k:v)}
const errT=c=>t("E_"+(c&&T.hi["E_"+c]?c:"FAIL"));
const ICO={breakfast:"🥣",lunch:"🍛",snack:"🍪",dinner:"🍽️"};
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const SVG_OK='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#16a34a"/><circle cx="100" cy="100" r="78" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="4"/><path d="M56 104l30 30 60-68" fill="none" stroke="#fff" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const SVG_NO='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><circle cx="100" cy="100" r="92" fill="#d32f2f"/><rect x="62" y="92" width="76" height="58" rx="10" fill="#fff"/><path d="M76 92V76a24 24 0 0148 0v16" fill="none" stroke="#fff" stroke-width="12"/><path d="M90 108l20 26M110 108l-20 26" stroke="#d32f2f" stroke-width="9" stroke-linecap="round"/></svg>';
const svgUri=s=>"data:image/svg+xml;utf8,"+encodeURIComponent(s);
const PIC_OK=CFG.granted||svgUri(SVG_OK),PIC_NO=CFG.denied||svgUri(SVG_NO);

/* ---------- server time (phone ki galat ghadi ka asar nahi) ---------- */
let OFF=0;const now=()=>Date.now()+OFF;const setOff=ts=>{if(ts)OFF=ts-Date.now()};
const IFMT=new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kolkata",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"});
function ss(){const p=IFMT.formatToParts(new Date(now()));const g=x=>+p.find(q=>q.type===x).value;return(g("hour")%24)*3600+g("minute")*60+g("second")}
const mm=()=>Math.floor(ss()/60),p2=n=>String(n).padStart(2,"0");
const dayPart=h=>h<4?"रात":h<12?"सुबह":h<16?"दोपहर":h<19?"शाम":"रात";
function fmt(m){const h=Math.floor(m/60)%24,h12=h%12||12;return LANG==="hi"?`${dayPart(h)} ${h12}:${p2(m%60)}`:`${h12}:${p2(m%60)} ${h<12?"AM":"PM"}`}
function clock(){const s=ss(),h=Math.floor(s/3600),h12=h%12||12,r=`${h12}:${p2(Math.floor(s%3600/60))}:${p2(s%60)}`;return LANG==="hi"?`${dayPart(h)} ${r}`:`${r} ${h<12?"AM":"PM"}`}
const hms=s=>{s=Math.max(0,s);const h=Math.floor(s/3600),m=Math.floor(s%3600/60),x=s%60;return(h?h+":"+p2(m):m)+":"+p2(x)};
const sal=m=>LANG==="hi"?(m<720?"🌅 सुप्रभात":m<1020?"☀️ शुभ दोपहर":m<1260?"🌇 शुभ संध्या":"🌙 शुभ रात्रि"):(m<720?"🌅 Good morning":m<1020?"☀️ Good afternoon":m<1260?"🌇 Good evening":"🌙 Good night");
const LOC=()=>LANG==="hi"?"hi-IN":"en-IN";
const dateStr=()=>new Date(now()).toLocaleDateString(LOC(),{timeZone:"Asia/Kolkata",weekday:"long",day:"numeric",month:"long",year:"numeric"});
const dayLbl=d=>new Date(d+"T12:00:00Z").toLocaleDateString(LOC(),{weekday:"short",day:"numeric",month:"short",year:"numeric"});
const dayShort=d=>d?new Date(d+"T12:00:00Z").toLocaleDateString(LOC(),{day:"numeric",month:"short"}):"";

/* ---------- ECDH(P-256) + AES-256-GCM ---------- */
const enc=s=>new TextEncoder().encode(s),dec=b=>new TextDecoder().decode(b);
const b64e=u=>{u=new Uint8Array(u);let s="";for(let i=0;i<u.length;i+=32768)s+=String.fromCharCode.apply(null,u.subarray(i,i+32768));return btoa(s)};
const b64d=s=>Uint8Array.from(atob(s),c=>c.charCodeAt(0));
let SPUB=null;
async function srvPub(){if(!SPUB){const j=await (await fetch("/api/pub",{cache:"no-store"})).json();setOff(j.ts);
  SPUB=await crypto.subtle.importKey("raw",b64d(j.pub),{name:"ECDH",namedCurve:"P-256"},false,[])}return SPUB}
async function call(route,obj){
  const kp=await crypto.subtle.generateKey({name:"ECDH",namedCurve:"P-256"},true,["deriveBits"]);
  const bits=await crypto.subtle.deriveBits({name:"ECDH",public:await srvPub()},kp.privateKey,256);
  const hk=await crypto.subtle.importKey("raw",bits,"HKDF",false,["deriveKey"]);
  const key=await crypto.subtle.deriveKey({name:"HKDF",hash:"SHA-256",salt:new Uint8Array(0),info:enc("dietphoto-v1")},hk,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
  const iv=crypto.getRandomValues(new Uint8Array(12));obj.ts=Math.floor(now()/1000);
  const ct=await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:enc(route)},key,enc(JSON.stringify(obj)));
  const epk=await crypto.subtle.exportKey("raw",kp.publicKey);
  const r=await fetch("/api/x/"+route,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({e:b64e(epk),n:b64e(iv),c:b64e(ct)})});
  let j;try{j=await r.json()}catch(e){throw new Error("net")}
  if(!j.c)throw new Error(j.err||"bad");
  return JSON.parse(dec(await crypto.subtle.decrypt({name:"AES-GCM",iv:b64d(j.n),additionalData:enc("r:"+route)},key,b64d(j.c))));
}

/* ---------- state ---------- */
const S={tok:"",tn:"",role:"none",all:false,win:[],gal:[],day:"",lat:0,lng:0,tab:"today",hist:null,open:new Set(),al:new Set(),
  lastPh:{},alog:[],ids:null,stage:{},screen:"load",vid:null,notice:null,nlvl:"info"};
let act=null,busy=false,timers=[],RA=null;
function dev(){let d=ls.g("dev");if(!d){d=(crypto.randomUUID?crypto.randomUUID():String(Math.random()).slice(2)+Date.now());ls.s("dev",d)}return d}
function fp(){try{const s=screen;return[Math.min(s.width,s.height),Math.max(s.width,s.height),s.colorDepth,Math.round((window.devicePixelRatio||1)*100),
  Intl.DateTimeFormat().resolvedOptions().timeZone,navigator.hardwareConcurrency||0,navigator.maxTouchPoints||0,navigator.platform||""].join("|")}catch(e){return "x"}}
const getPos=(to)=>new Promise((res,rej)=>navigator.geolocation?navigator.geolocation.getCurrentPosition(res,rej,{enableHighAccuracy:true,timeout:to||15000,maximumAge:30000}):rej(new Error("nogeo")));
function toast(msg,cls){const b=$("toasts"),d=document.createElement("div");d.className="alert "+(cls||"");d.textContent=msg;b.prepend(d);setTimeout(()=>d.remove(),6500);while(b.children.length>4)b.lastChild.remove()}
function reloadGuard(){try{const n=Date.now();let r=JSON.parse(ls.g("rg")||"null");if(!r||n>r.exp)r={n:0,exp:n+CFG.rwin*60000};r.n++;ls.s("rg",JSON.stringify(r));return r.n>CFG.rmax}catch(e){return false}}
function phaseOf(m,w){if(m>=w.o-w.pre&&m<w.o)return"pre";if(m>=w.o&&m<w.c)return"live";if(m>=w.c&&m<w.c+w.grace)return"grace";return m<w.o?"up":"done"}
const siteOpen=m=>S.all||S.win.some(w=>{const p=phaseOf(m,w);return p==="pre"||p==="live"||p==="grace"});
function cdInfo(w,s){const m=Math.floor(s/60),ph=phaseOf(m,w),o=w.o*60,c=w.c*60;
  if(ph==="up"||ph==="pre")return{tone:ph==="pre"?"b":"up",txt:t("startsIn")+" "+hms(o-s),ph};
  if(ph==="live")return{tone:s<o+1800?"g":(c-s<=600?"r":"y"),txt:t("left2")+" "+hms(c-s),ph};   // 30 min baad peela, aakhri 10 min laal
  if(ph==="grace")return{tone:"blood",txt:t("graceLeft")+" "+hms(c+w.grace*60-s),ph};
  return{tone:"x",txt:t("ended"),ph}}
const mine=k=>S.gal.filter(g=>g.meal===k);
const W=k=>S.win.find(x=>x.meal===k);

/* ---------- language ---------- */
function applyLang(){document.documentElement.lang=LANG;document.title=t("app");$("lb").textContent=LANG==="hi"?"EN":"हिं";
  document.querySelectorAll("[data-t]").forEach(e=>e.textContent=t(e.dataset.t));
  document.querySelectorAll("[data-tp]").forEach(e=>e.placeholder=t(e.dataset.tp))}
function toggleLang(){LANG=LANG==="hi"?"en":"hi";ls.s("lang",LANG);applyLang();
  if(S.screen==="404")show404(S.nfR);else if(S.screen==="block")showBlock();else if(S.screen==="login")showLogin(true);
  else if(S.screen==="main")render();else if(S.screen==="err")showErr(S.errK);else if(S.screen==="load")showLoading(S.loadK);
  if($("rm").style.display==="flex"&&LATE){const w=W(LATE.meal);$("rmt").textContent=t("rmT",t(LATE.meal));$("rmp").textContent=t("rmP",w.words);rmCheck()}
  if(S.vid){const it=findItem(S.vid);if(it)renderVP(it)}}
new MutationObserver(()=>{const c=document.documentElement.className;if(/translated-(ltr|rtl)/.test(c)){document.documentElement.classList.remove("translated-ltr","translated-rtl");toast(LANG==="hi"?"🌐 भाषा बदलने के लिए ऊपर EN / हिं बटन दबाएँ":"🌐 Use the EN / हिं button to change language","info")}}).observe(document.documentElement,{attributes:true,attributeFilter:["class"]});

/* ---------- simple screens ---------- */
function closeAll(){["pop","sa","rm","vw","fl"].forEach(i=>$(i).style.display="none");$("up").style.display="none"}
function stopAll(){timers.forEach(clearInterval);timers=[];closeAll()}
function showLoading(k){S.screen="load";S.loadK=k;$("lb").hidden=false;app.innerHTML=`<div class="center"><div class="spin"></div><p class="mu">${t(k||"loading")}</p></div>`}
function show404(refresh){stopAll();S.screen="404";S.nfR=!!refresh;document.body.classList.remove("blk");$("lb").hidden=false;
  app.innerHTML=`<div class="center nf"><div class="nfg">${esc(greetTxt())}</div><div class="e404">404</div><h2>${t("nfTitle")}</h2><p class="mu">${t("nfSub")}</p><div class="nr">🙏 ${t("noRefresh")}</div></div>`}
function showBlock(){stopAll();S.screen="block";document.body.classList.add("blk");$("lb").hidden=false;
  app.innerHTML=`<div class="center nf"><div class="e404">404</div><h2>${t("nfTitle")}</h2><p class="mu">${t("nfSub")}</p><div class="nr">🙏 ${t("noRefresh")}</div></div>`}
function showErr(k){stopAll();S.screen="err";S.errK=k;$("lb").hidden=false;app.innerHTML=`<div class="center"><h2>⚠️ ${t(k)}</h2><p class="mu">${t("tryLater")}</p></div>`}
function flash(ok,msg,ms){return new Promise(r=>{const o=$("fl");o.className="ov"+(ok?"":" no");$("flimg").src=ok?PIC_OK:PIC_NO;$("fltx").textContent=msg;o.style.display="flex";setTimeout(()=>{o.style.display="none";r()},ms)})}

/* ---------- access / session ---------- */
async function doAccess(){const r=await call("access",{lat:S.lat,lng:S.lng,dev:dev(),fp:fp(),ltok:ls.g("lt")||""});setOff(r.ts);return r}
function reauth(){if(RA)return RA;RA=(async()=>{try{
    const pos=(await getPos()).coords;S.lat=pos.latitude;S.lng=pos.longitude;const r=await doAccess();
    if(r.closed){r.blocked?showBlock():show404();return false}
    S.tok=r.tok;S.tn=r.tn;S.all=r.all;
    if(r.role!==S.role){if(r.role==="none"){ls.d("lt");S.role="none";showLogin();return false}S.role=r.role}
    return true}catch(e){if(e&&(e.message==="db"||e.message==="net"))return false;show404();return false}
  finally{setTimeout(()=>{RA=null},0)}})();return RA}
async function api(route,obj){let r=await call(route,{...obj,tok:S.tok});
  if(r&&r.ok===false&&r.err==="SESSION"&&await reauth())r=await call(route,{...obj,tok:S.tok});
  if(r&&r.ts)setOff(r.ts);return r}

/* ---------- login ---------- */
function showLogin(keep){const v=keep&&$("cin")?$("cin").value:"";S.screen="login";document.body.classList.remove("blk");$("lb").hidden=false;
  if(!keep){stopAll();timers=[setInterval(()=>{if(S.screen==="login")reauth()},60000)]}
  app.innerHTML=`<div class="auth"><section class="brand">
   <div class="logo">🥗</div><div class="gr">${esc(greetTxt())}</div>
   <h1>${LANG==="hi"?`दैनिक आहार <span>फोटो</span>`:`Daily Diet <span>Photo</span>`}</h1><p class="tag">${t("tag")}</p><p class="desc">${t("desc")}</p>
   <ul class="feat"><li>🍽️ <span>${t("f1")}</span></li><li>⏱️ <span>${t("f2")}</span></li><li>💬 <span>${t("f3")}</span></li><li>📱 <span>${t("f4")}</span></li></ul>
   <div class="kpis"><div><b>4</b><span>${t("k1")}</span></div><div><b>3–5</b><span>${t("k2")}</span></div><div><b>30</b><span>${t("k3")}</span></div></div></section>
   <section class="panelL"><div class="lg"><div class="lo">${t("lgHead")}</div><h2>${t("welcome")}</h2><p class="mu" style="margin:0">${t("lgSub")}</p>
    <label for="cin">${t("codeLbl")}</label><input class="code" id="cin" type="password" autocomplete="off" placeholder="••••••" onkeydown="if(event.key==='Enter')doLogin()">
    <button id="lbtn" onclick="doLogin()">${t("lgBtn")}</button><p class="note2">${t("lgNote")}</p>
    <div class="secure"><span>${t("sec1")}</span><span>${t("sec2")}</span><span>${t("sec3")}</span></div></div></section></div>`;
  $("cin").value=v;if(!keep)$("cin").focus()}
async function doLogin(){const v=$("cin").value.trim();if(!v)return;const b=$("lbtn");b.disabled=true;let r;
  try{r=await call("login",{tok:S.tok,code:v})}catch(e){b.disabled=false;return flash(false,t("noResp"),1800)}
  if(r.ok){S.tok=r.tok;S.role=r.role;ls.s("lt",r.ltok);await flash(true,t("lgOk"),1300);return enter()}
  if(r.err==="LOCKED"||r.locked)return showBlock();
  if(r.err==="CLOSED")return show404();
  if(r.err==="SESSION"){await reauth();if($("lbtn"))$("lbtn").disabled=false;return}
  await flash(false,t("lgFail")+(r.left!=null?" · "+t("left",r.left):""),2200);
  if($("cin")){b.disabled=false;$("cin").value="";$("cin").focus()}}
function logout(){ls.d("lt");S.tok=S.tn;S.role="none";S.gal=[];S.hist=null;S.ids=null;S.alog=[];clearStage();IC.forEach(u=>URL.revokeObjectURL(u));IC.clear();showLogin()}

/* ---------- data / images (sab DB se) ---------- */
const IC=new Map();let q=[],run=0;
const histIds=()=>S.hist?S.hist.flatMap(d=>d.items.map(i=>i.id)):[];
function findItem(id){return S.gal.find(g=>g.id===id)||(S.hist||[]).flatMap(d=>d.items).find(i=>i.id===id)}
async function loadData(first){const r=await api("data",{});if(!r||!r.ok)throw new Error((r&&r.err)||"FAIL");
  const prev=S.ids,prevNsig=noticeSig(S.notice);S.gal=r.gal;S.win=r.win;S.day=r.day;S.ids=new Set(r.gal.map(g=>g.id));S.notice=r.notice||null;
  if(prev&&S.role==="admin")r.gal.filter(g=>!prev.has(g.id)).forEach(g=>{const x=t("newPhoto",t(g.meal));toast(x,"ok");logAlert(x)});
  if(S.role==="user"){checkNewComments(r.gal);
    if(prev&&S.notice&&noticeSig(S.notice)!==prevNsig){ls.d("ndz");notify(S.notice.text)}}
  const keep=new Set([...S.ids,...histIds()]);IC.forEach((u,k)=>{if(!keep.has(k)){URL.revokeObjectURL(u);IC.delete(k)}})}
async function loadHist(){try{const r=await api("history",{});if(r&&r.ok){S.hist=r.days;if(S.open.size===0&&S.hist.length)S.open.add(S.hist[0].day)}else S.hist=S.hist||[]}catch(e){S.hist=S.hist||[]}}
function checkNewComments(items){let seen;try{seen=new Set(JSON.parse(ls.g("sc")||"[]"))}catch(e){seen=new Set()}
  const ids=items.flatMap(i=>(i.cm||[]).map(c=>c.id));const nw=ids.filter(i=>!seen.has(i));
  if(nw.length){toast(t("newCm",nw.length),"ok");nw.forEach(i=>seen.add(i));ls.s("sc",JSON.stringify([...seen].slice(-300)))}}
function setImg(id,u){document.querySelectorAll('img[data-id="'+id+'"]').forEach(i=>{i.onload=()=>i.parentElement.classList.remove("sk");i.src=u})}
function badImg(id,err){document.querySelectorAll('img[data-id="'+id+'"]').forEach(i=>{const c=i.parentElement;c.classList.remove("sk");c.classList.add("bad");c.setAttribute("data-msg",errT(err))})}
function pump(){while(run<4&&q.length){const id=q.shift();run++;
  api("img",{id}).then(r=>{if(!r.ok)return badImg(id,r.err);const u=URL.createObjectURL(new Blob([b64d(r.b)],{type:r.mime}));IC.set(id,u);setImg(id,u)})
   .catch(()=>badImg(id,"FAIL")).finally(()=>{run--;pump()})}}
function hydrate(){const need=new Set();document.querySelectorAll("img[data-id]").forEach(i=>{const id=i.dataset.id;IC.has(id)?setImg(id,IC.get(id)):need.add(id)});q=[...need];pump()}

/* ---------- viewer (badi photo + kaaran + tippani) ---------- */
async function view(id){const it=findItem(id);if(!it)return;S.vid=id;const v=$("vw"),im=$("vimg");
  if(IC.has(id))im.src=IC.get(id);else im.removeAttribute("src");im.classList.add("ld");renderVP(it);v.style.display="flex";
  try{const r=await api("img",{id,full:1});if(S.vid!==id)return;if(!r.ok)return toast(errT(r.err));
    const u=URL.createObjectURL(new Blob([b64d(r.b)],{type:r.mime}));if(v.dataset.u)URL.revokeObjectURL(v.dataset.u);v.dataset.u=u;im.src=u;im.classList.remove("ld")}catch(e){}}
function renderVP(it){const adm=S.role==="admin",cm=it.cm||[];
  const list=cm.map(c=>`<div class="cmi"><div><b>👑 ${t("adminShort")}</b><time>${esc(c.t)}</time></div><p>${esc(c.x)}</p>${adm?`<button class="ghost xs" onclick="uncomment('${it.id}','${esc(c.id)}')">🗑</button>`:""}</div>`).join("")||`<p class="mu">${t("vNoCm")}</p>`;
  $("vp").innerHTML=`<div class="vh">${ICO[it.meal]||""} <b>${t(it.meal)}</b> · ${dayShort(it.day)} · ${esc(it.t)}${it.late?`<span class="ltag in">😡 ${t("late")}</span>`:""}</div>
   ${it.reason?`<div class="vr"><h4>${t("vReason")}</h4><p>${esc(it.reason)}</p></div>`:""}
   <h4 style="margin:6px 0 8px">${t("vCm")} (${cm.length})</h4><div class="cml">${list}</div>
   ${adm?`<div class="cmf"><textarea id="vc" maxlength="${CFG.cmax}" placeholder="${esc(t("vPh"))}"></textarea><button onclick="sendComment('${it.id}')">💬 ${t("vSend")}</button></div>`:""}`}
function closeView(){const v=$("vw");v.style.display="none";if(v.dataset.u){URL.revokeObjectURL(v.dataset.u);v.dataset.u=""}$("vimg").removeAttribute("src");S.vid=null}
async function refreshAll(){try{await loadData();if(S.hist)await loadHist()}catch(e){}if(!busy)render();if(S.vid){const it=findItem(S.vid);if(it)renderVP(it)}}
async function sendComment(id){const x=$("vc").value.trim();if(!x)return toast(errT("CEMPTY"));
  try{const r=await api("comment",{id,text:x});if(!r.ok)return toast(errT(r.err));toast(t("cAdded"),"ok");await refreshAll()}catch(e){toast(errT("FAIL"))}}
async function uncomment(id,cid){try{const r=await api("uncomment",{id,cid});if(!r.ok)return toast(errT(r.err));toast(t("cDel"),"ok");await refreshAll()}catch(e){toast(errT("FAIL"))}}

/* ---------- alerts ---------- */
let AC=null;document.addEventListener("pointerdown",()=>{if(!AC)try{AC=new (window.AudioContext||window.webkitAudioContext)()}catch(e){}},{once:true});
function beep(){try{if(!AC)return;const o=AC.createOscillator(),g=AC.createGain();o.frequency.value=880;g.gain.setValueAtTime(.0001,AC.currentTime);
  g.gain.exponentialRampToValueAtTime(.3,AC.currentTime+.02);g.gain.exponentialRampToValueAtTime(.0001,AC.currentTime+.7);o.connect(g).connect(AC.destination);o.start();o.stop(AC.currentTime+.75)}catch(e){}}
function notify(msg){try{if("Notification" in window&&Notification.permission==="granted")new Notification(t("app"),{body:msg})}catch(e){}}
function vib(){try{navigator.vibrate&&navigator.vibrate([250,120,250])}catch(e){}}
function askNotif(){try{Notification.requestPermission().then(()=>render())}catch(e){}}
function logAlert(x){const s=ss();S.alog.push({t:`${p2(Math.floor(s/3600))}:${p2(Math.floor(s%3600/60))}`,x});if(S.alog.length>60)S.alog.shift()}
function showSA(o){$("sas").className="sheet"+(o.blood?" blood":"");$("sai").textContent=o.icon||"🔔";$("sat").textContent=o.title;$("sap").textContent=o.text;
  const b1=$("sab1");b1.className=o.blood?"bloodb":"";b1.textContent=o.act?o.act[0]:t("saOk");b1.onclick=()=>{closeSA();o.act&&o.act[1]()};
  $("sab2").hidden=!o.act;$("sab2").textContent=t("saLater");$("sa").style.display="flex";vib();beep()}
function closeSA(){$("sa").style.display="none"}
function adminAlert(msg,blood){logAlert(msg);showSA({icon:blood?"😡":"📢",title:t("aTitle"),text:msg,blood});notify(msg);if(S.screen==="main"&&S.tab==="dash"&&!busy)render()}
function userStart(w){const c=mine(w.meal).length;if(S.al.has(w.meal)||c>=w.max)return;S.al.add(w.meal);
  showSA({icon:ICO[w.meal],title:t("saStart",t(w.meal)),text:t("saStartP",fmt(w.c),w.min,w.max),act:[t("saAdd"),()=>add(w.meal)]});notify(t("saStart",t(w.meal)))}
function userGrace(w){const ms=mine(w.meal);if(S.al.has(w.meal+"g")||ms.length>=w.max||ms.some(x=>x.late))return;S.al.add(w.meal+"g");
  showSA({blood:true,icon:"😡",title:t("saGrace",t(w.meal)),text:t("saGraceP",w.grace,w.words),act:[t("lateBtn"),()=>lateAdd(w.meal)]});notify(t("saGrace",t(w.meal)))}
function onPhase(w,prev,ph){const n=t(w.meal),c=mine(w.meal).length;
  if(S.role==="admin"){
    if(ph==="pre")adminAlert(t("aPre",n));else if(ph==="live")adminAlert(t("aStart",n,w.min,w.max));
    else if(ph==="grace")adminAlert(t("aEnd",n,c,w.min,w.grace),c<w.min);
    else if(ph==="done"&&prev==="grace")adminAlert(t("aFinal",n,c,c>=w.min),c<w.min);
  }else if(S.role==="user"){if(ph==="live")userStart(w);else if(ph==="grace"){clearStage(w.meal);userGrace(w)}else if(ph==="done")clearStage(w.meal)}}
function initAlerts(){const m=mm();
  if(S.role==="admin"){const lv=S.win.filter(w=>["live","grace"].includes(phaseOf(m,w)));lv.forEach(w=>logAlert(t("aLive",t(w.meal),mine(w.meal).length,w.min)));
    if(lv.length)showSA({icon:"📢",title:t("aTitle"),text:lv.map(w=>t("aLive",t(w.meal),mine(w.meal).length,w.min)).join("\n")})}
  else S.win.forEach(w=>{const ph=phaseOf(m,w);if(ph==="live"&&mine(w.meal).length<w.min)userStart(w);else if(ph==="grace")userGrace(w)})}

/* ---------- tick: har second timer + rang + phase badlav ---------- */
function tick(){if(S.screen!=="main")return;const s=ss(),m=Math.floor(s/60);
  const ck=$("clk");if(ck)ck.textContent=clock();
  if(!siteOpen(m))return show404();
  let ch=false;S.win.forEach(w=>{const ph=phaseOf(m,w),pv=S.lastPh[w.meal];if(pv!==undefined&&pv!==ph){ch=true;onPhase(w,pv,ph)}S.lastPh[w.meal]=ph});
  if(ch&&!busy)return render();
  document.querySelectorAll(".cd[data-m]").forEach(e=>{const w=W(e.dataset.m);if(!w)return;const ci=cdInfo(w,s);e.className="cd "+ci.tone;e.textContent=ci.txt;
    const card=e.closest("[data-card]");if(card)card.className=card.dataset.card+" t-"+ci.tone})}

/* ---------- render ---------- */
function header(m,adm){return `<header class="top"><div class="bm"><div class="lgo">🥗</div><div><b>${t("app")}</b><small>${sal(m)} · <span id="clk">${clock()}</span></small></div></div>
  <div class="rt"><button class="ghost" onclick="toggleLang()">${LANG==="hi"?"EN":"हिं"}</button><span class="badge ${adm?"gold":""}">${adm?t("admin"):t("user")}</span><button class="ghost" onclick="logout()">${t("logout")}</button></div></header>`}
function hero(m){const nx=S.win.find(w=>phaseOf(m,w)==="up");
  return `<section class="hero"><div class="hg">${esc(greetTxt())}</div><div class="hd">📅 ${dateStr()} · 📍 ${t("locOk")}</div>${nx?`<div class="hn">${t("remNext",t(nx.meal),fmt(nx.o),fmt(nx.c))}</div>`:""}</section>`}
const statBox=(i,v,l)=>`<div class="stat"><div class="si">${i}</div><b>${v}</b><span>${l}</span></div>`;
function streak(){if(!S.hist||!S.day)return 0;const by={};S.hist.forEach(d=>{const c={};d.items.forEach(i=>c[i.meal]=(c[i.meal]||0)+1);by[d.day]=c});
  const ok=c=>S.win.every(w=>(c[w.meal]||0)>=w.min);let n=0;const base=Date.parse(S.day+"T00:00:00Z");
  for(let i=1;i<=30;i++){const d=new Date(base-i*864e5).toISOString().slice(0,10);if(by[d]&&ok(by[d]))n++;else break}
  const tc={};S.gal.forEach(g=>tc[g.meal]=(tc[g.meal]||0)+1);return n+(ok(tc)?1:0)}
const doneMeals=()=>S.win.filter(w=>mine(w.meal).length>=w.min).length;
function render(){if(busy)return;const m=mm();if(!siteOpen(m))return show404();S.screen="main";$("lb").hidden=true;
  const adm=S.role==="admin";
  const tabs=adm?[["dash","📊",t("tDash")],["photos","🖼️",t("tPhotos")],["hist","🗂️",t("tHist")]]:[["today","🍽️",t("tToday")],["hist","🗂️",t("tHist")]];
  const nav=`<nav class="tabs">${tabs.map(([k,i,l])=>`<button class="${S.tab===k?"on":""}" onclick="go('${k}')"><i>${i}</i><span>${l}</span></button>`).join("")}</nav>`;
  const body=S.tab==="hist"?histView(adm):adm?(S.tab==="dash"?dashView(m):photosView(m)):userView(m);
  app.innerHTML=`<div class="wrap">${header(m,adm)}${noticeBar()}${nav}<main>${body}</main></div>`;hydrate();tick()}
function noticeSig(n){return n?(n.at+"|"+n.level+"|"+n.text.slice(0,80)):""}
function noticeBar(){const n=S.notice;if(!n)return"";if(ls.g("ndz")===noticeSig(n))return"";
  const ic={info:"ℹ️",warn:"⚠️",urgent:"🚨"}[n.level]||"ℹ️";
  return `<div class="notice-bar ${n.level}"><span class="nb-ic">${ic}</span><div class="nb-tx">${esc(n.text)}<time>${esc(n.at)}</time></div><button class="nb-x" onclick="dismissNotice()">✕</button></div>`}
function dismissNotice(){ls.s("ndz",noticeSig(S.notice));render()}
function go(k){S.tab=k;render();window.scrollTo(0,0);if(k==="hist"||k==="dash")loadHist().then(()=>{if(S.screen==="main"&&S.tab===k&&!busy)render()})}
function tg(day){S.open.has(day)?S.open.delete(day):S.open.add(day);render()}

function userView(m){let rem="";
  S.win.forEach(w=>{const c=mine(w.meal).length,n=t(w.meal),ph=phaseOf(m,w);
    if(ph==="live"&&c<w.min)rem+=`<div class="alert">${t("remNeed",n,w.min,c,w.c-m)}</div>`;
    else if(ph==="done"&&c<w.min)rem+=`<div class="alert">${t("remMiss",n,w.min)}</div>`});
  return hero(m)+`<div class="stats">${statBox("📸",S.gal.length,t("sToday"))}${statBox("🍽️",doneMeals()+"/"+S.win.length,t("sMeals"))}${statBox("🔥",S.hist?streak():"…",t("sStreak"))}${statBox("😡",S.gal.filter(g=>g.late).length,t("sLate"))}</div>`+
    rem+`<h2 class="sh">${t("uToday")}</h2><div class="meals">${S.win.map(w=>mealCard(w,m,false)).join("")}</div>`}
function photosView(m){return `<h2 class="sh"><span>${t("dToday")}</span><button class="ghost" onclick="reload()">${t("refresh")}</button></h2><div class="meals">${S.win.map(w=>mealCard(w,m,true)).join("")}</div>`}
async function reload(){try{await loadData();if(S.hist)await loadHist();render();toast(t("refreshed"),"ok")}catch(e){toast(errT("FAIL"))}}

function cell(p,w,m,adm){const ph=phaseOf(m,w),edit=!adm&&(p.late?ph==="grace":ph==="live");
  const acts=adm?`<div class="act"><button onclick="view('${p.id}')">💬</button><button class="dl" onclick="del('${p.id}')">🗑</button></div>`
    :edit?`<div class="act"><button onclick="rep('${p.id}','${w.meal}')">🔄</button><button class="dl" onclick="del('${p.id}')">🗑</button></div>`:"";
  return `<div class="cell sk${p.late?" lt":""}"><img data-id="${p.id}" alt="" onclick="view('${p.id}')"><span class="tm">${esc(p.t)}</span>${p.late?`<span class="ltag">😡 ${t("late")}</span>`:""}${(p.cm||[]).length?`<span class="cmb" onclick="view('${p.id}')">💬 ${p.cm.length}</span>`:""}${acts}</div>`}

function mealCard(w,m,adm){const ms=mine(w.meal),c=ms.length,ph=phaseOf(m,w),ci=cdInfo(w,ss()),usr=!adm;
  const stg=usr&&ph==="live"?(S.stage[w.meal]||[]):[],k=stg.length,late=ms.filter(x=>x.late).length;
  const segs=Array.from({length:w.max},(_,i)=>`<i class="${i<c?"on":i<c+k?"st":""}${i===w.min-1?" mk":""}"></i>`).join("");
  let cells=ms.map(p=>cell(p,w,m,adm)).join("");
  cells+=stg.map((s,i)=>`<div class="cell stg"><img src="${s.url}" alt=""><span class="stag">${t("staged")}</span><button class="rmx" onclick="unstage('${w.meal}',${i})">✕</button></div>`).join("");
  for(let i=c+k;i<w.max;i++){const req=i<w.min;
    let go="",on="";if(usr&&ph==="live"){go=" go";on=`onclick="add('${w.meal}')"`}else if(usr&&ph==="grace"&&i===c&&!late){go=" go late";on=`onclick="lateAdd('${w.meal}')"`}
    if(adm&&!req)continue;
    cells+=`<div class="cell empty${req?" req":""}${go}" ${on}>＋<small>${req?t("need"):t("opt")}</small></div>`}
  let foot="";
  if(usr){
    if(ph==="live"){
      if(k){const tot=c+k,needK=Math.max(0,w.min-tot),canK=w.max-tot;
        foot=`<div class="tray"><div class="tc"><div><b>${k}</b><span>${t("trSel")}</span></div><div><b>${c}</b><span>${t("trSaved")}</span></div>
          <div class="${needK?"bad":"ok"}"><b>${needK}</b><span>${t("trNeed")}</span></div><div><b>${canK}</b><span>${t("trCan")}</span></div></div>
          <div class="tmsg ${needK?"bad":"ok"}">${needK?t("trMsgNeed",needK,w.min):t("trMsgOk",k)}</div>
          <div class="tb">${canK>0?`<button class="soft" onclick="add('${w.meal}')">${t("trMore")}</button>`:`<button class="soft" onclick="clearStage('${w.meal}');render()">${t("trClear")}</button>`}
          <button class="${needK?"soft":"okb"}" onclick="submitStage('${w.meal}')">${t("trSubmit",k)}</button></div></div>`}
      else foot=`<button ${c>=w.max?"disabled":""} onclick="add('${w.meal}')">${c>=w.max?t("full"):t("addBtn",w.max-c)}</button>`}
    else if(ph==="grace")foot=`<div class="blood-ban"><span class="em">😡</span><span>${t("graceBan",w.grace,w.words)}</span></div>`+
      (late||c>=w.max?`<button disabled>${c>=w.max?t("full"):t("lateUsed")}</button>`:`<button class="bloodb" onclick="lateAdd('${w.meal}')">${t("lateBtn")}</button>`);
    else foot=`<button disabled>${ph==="pre"||ph==="up"?t("soon"):t("closed")}</button>`}
  else if(ph==="grace")foot=`<div class="blood-ban"><span class="em">😡</span><span>${t("graceBan",w.grace,w.words)}</span></div>`;
  const notes=ms.flatMap(p=>(p.cm||[]).map(x=>({p,x}))).slice(-4).map(o=>`<div class="note"><b>💬 ${esc(o.p.t)}</b>${esc(o.x.x)}</div>`).join("");
  const body=cells?`<div class="grid3">${cells}</div>`:`<div class="empty-msg">${t("noPhoto")}</div>`;
  return `<section class="meal t-${ci.tone}" data-card="meal"><div class="mh"><div class="ic">${ICO[w.meal]}</div><div class="mt"><h3>${t(w.meal)}</h3><small>⏰ ${fmt(w.o)} – ${fmt(w.c)} · ${t("range",w.min,w.max)}</small></div>
    <div class="cnt ${c>=w.min?"ok":""}">${c}/${w.max}</div></div><div class="cd ${ci.tone}" data-m="${w.meal}">${ci.txt}</div>
    <div class="segs">${segs}</div><div class="segl"><span>${c+k}/${w.max}</span><span>${t("minLbl",w.min)}</span></div>
    ${body}${notes?`<div class="notes"><div class="mu" style="font-size:.8rem">${t("notes")}</div>${notes}</div>`:""}${foot}</section>`}

function dashView(m){const s=ss();
  const rows=S.win.map(w=>{const c=mine(w.meal).length,ci=cdInfo(w,s),ph=ci.ph;
    const st=ph==="up"?["",t("stUp")]:ph==="pre"?["live",t("stPre")]:ph==="live"?["live",t("stLive")]:ph==="grace"?["blood",t("stGrace")]:c>=w.min?["ok",t("stOk")]:["bad",t("stMiss")];
    return `<div class="srow t-${ci.tone}" data-card="srow"><div class="ic">${ICO[w.meal]}</div><div><b>${t(w.meal)}</b><small>${fmt(w.o)} – ${fmt(w.c)}</small><br><span class="cd ${ci.tone}" data-m="${w.meal}">${ci.txt}</span></div>
     <div class="sc"><b>${c}/${w.max}</b><br><span class="pill ${st[0]}">${st[1]}</span></div></div>`}).join("");
  let d7="";if(S.hist&&S.day){const by={};S.hist.forEach(d=>{const c={};d.items.forEach(i=>c[i.meal]=(c[i.meal]||0)+1);by[d.day]=c});
    const tc={};S.gal.forEach(g=>tc[g.meal]=(tc[g.meal]||0)+1);by[S.day]=tc;const base=Date.parse(S.day+"T00:00:00Z");
    for(let i=6;i>=0;i--){const d=new Date(base-i*864e5).toISOString().slice(0,10),c=by[d]||{},n=S.win.filter(w=>(c[w.meal]||0)>=w.min).length;
      d7+=`<div class="l${n}"><span>${new Date(d+"T12:00:00Z").toLocaleDateString(LOC(),{weekday:"short"})}</span><b>${n}/4</b><span>${dayShort(d)}</span></div>`}}
  else d7=`<p class="mu">${t("hLoad")}</p>`;
  const al=S.alog.slice().reverse().map(a=>`<li><time>${a.t}</time>${esc(a.x)}</li>`).join("")||`<li class="mu">${t("alogE")}</li>`;
  const nb=("Notification" in window)&&Notification.permission==="default"?`<button class="soft" onclick="askNotif()">${t("notifOn")}</button>`:"";
  const cms=S.gal.reduce((a,g)=>a+(g.cm||[]).length,0);
  return hero(m)+`<div class="stats">${statBox("📸",S.gal.length,t("sToday"))}${statBox("🍽️",doneMeals()+"/"+S.win.length,t("sMeals"))}${statBox("😡",S.gal.filter(g=>g.late).length,t("sLate"))}${statBox("💬",cms,t("sCmt"))}</div>
   <div class="dgrid"><section class="panel"><h3>${t("schT")}</h3>${rows}</section>
   <div style="display:grid;gap:16px">${noticePanel()}<section class="panel"><h3>${t("d7")}</h3><div class="d7">${d7}</div></section>
   <section class="panel"><h3>${t("alogT")}</h3>${nb}<ul class="alog">${al}</ul></section></div></div>`}
function noticePanel(){const n=S.notice;
  const lvls=NOTICE_LVLS.map(l=>`<button class="${S.nlvl===l?"on "+l:""}" onclick="setNlvl('${l}')">${t("lvl"+l[0].toUpperCase()+l.slice(1))}</button>`).join("");
  return `<section class="panel npanel"><h3>${t("noticeTitle")}</h3>
   <textarea id="ntx" maxlength="${CFG.nmax}" placeholder="${esc(t("noticePh"))}"></textarea>
   <div class="nlvl">${lvls}</div>
   <div class="brow"><button class="soft" onclick="clearNotice()">${t("noticeClearBtn")}</button><button class="okb" onclick="sendNotice()">${t("noticeSend")}</button></div>
   ${n?`<div class="ncur ${n.level}">${esc(n.text)}<time>${t("noticeCur")} · ${esc(n.at)}</time></div>`:`<p class="mu" style="margin:10px 0 0">${t("noticeNone")}</p>`}</section>`}
const NOTICE_LVLS=["info","warn","urgent"];
function setNlvl(l){S.nlvl=l;render()}
async function sendNotice(){const el=$("ntx"),x=el?el.value.trim():"";if(!x)return toast(errT("NEMPTY"));
  try{const r=await api("notice_set",{text:x,level:S.nlvl});if(!r.ok)return toast(errT(r.err));toast(t("noticeSent"),"ok");await refreshAll()}catch(e){toast(errT("FAIL"))}}
async function clearNotice(){try{const r=await api("notice_set",{text:"",level:S.nlvl});if(!r.ok)return toast(errT(r.err));toast(t("noticeClearedT"),"ok");await refreshAll()}catch(e){toast(errT("FAIL"))}}

function histView(adm){
  if(S.hist===null)return `<h2 class="sh">${t("hTitle")}</h2><div class="empty-msg">${t("hLoad")}</div>`;
  if(!S.hist.length)return `<h2 class="sh">${t("hTitle")}</h2><div class="empty-msg">${t("hEmpty")}</div>`;
  const tot=S.hist.reduce((a,d)=>a+d.items.length,0);
  return `<h2 class="sh">${t("hTitle")}</h2><div class="stats">${statBox("📅",S.hist.length,t("hDays"))}${statBox("📸",tot,t("hTot"))}</div>`+S.hist.map(d=>{
    const open=S.open.has(d.day),by={};d.items.forEach(i=>(by[i.meal]=by[i.meal]||[]).push(i));
    const chips=S.win.map(w=>{const c=(by[w.meal]||[]).length,ok=c>=w.min,lt=(by[w.meal]||[]).some(i=>i.late);return `<span class="chip ${ok?"ok":"bad"}">${ICO[w.meal]} ${c}/${w.max}${ok?" ✓":" !"}${lt?" 😡":""}</span>`}).join("");
    const grid=open?S.win.map(w=>{const it=by[w.meal]||[];if(!it.length)return "";
      return `<div class="hm"><h4>${ICO[w.meal]} ${t(w.meal)} <small>${it.length}</small></h4><div class="grid3">`+it.map(p=>`<div class="cell sk${p.late?" lt":""}"><img data-id="${p.id}" alt="" onclick="view('${p.id}')"><span class="tm">${esc(p.t)}</span>${p.late?`<span class="ltag">😡</span>`:""}${(p.cm||[]).length?`<span class="cmb" onclick="view('${p.id}')">💬 ${p.cm.length}</span>`:""}${adm?`<div class="act"><button onclick="view('${p.id}')">💬</button><button class="dl" onclick="del('${p.id}')">🗑</button></div>`:""}</div>`).join("")+`</div></div>`}).join(""):"";
    return `<section class="day"><div class="dh" onclick="tg('${d.day}')"><div class="dd"><b>${dayLbl(d.day)}</b><small>${t("photos",d.items.length)}</small></div><div class="chips">${chips}</div><span class="arr">${open?"▾":"▸"}</span></div>${grid}</section>`}).join("")}

/* ---------- photo chunna: pehle tray (save nahi), submit par hi DB ---------- */
let cdT=null;
function openPop(){const b=$("popb");let s=2;b.disabled=true;b.textContent=t("popWait",s);$("pop").style.display="flex";clearInterval(cdT);
  cdT=setInterval(()=>{s--;if(s<=0){clearInterval(cdT);b.disabled=false;b.textContent=t("popBtn")}else b.textContent=t("popWait",s)},1000)}
function closePop(){$("pop").style.display="none";clearInterval(cdT)}
function goPick(){closePop();const f=$("fi");f.multiple=!!act&&act.type==="add";f.value="";f.click()}
function add(k){const w=W(k);if(!w||phaseOf(mm(),w)!=="live")return toast(t("uploadOff"));
  const left=w.max-mine(k).length-(S.stage[k]||[]).length;if(left<=0)return toast(t("maxMsg",w.max));act={type:"add",meal:k};openPop()}
const rep=(id,k)=>{act={type:"replace",id,meal:k};openPop()};
function clearStage(k){(k?[k]:Object.keys(S.stage)).forEach(x=>{(S.stage[x]||[]).forEach(s=>URL.revokeObjectURL(s.url));delete S.stage[x]})}
function unstage(k,i){const a=S.stage[k]||[];const s=a.splice(i,1)[0];if(s)URL.revokeObjectURL(s.url);if(!a.length)delete S.stage[k];render()}
$("fi").addEventListener("change",async e=>{let files=[...e.target.files];const a=act;act=null;if(!files.length||!a||S.role!=="user")return;
  const w=W(a.meal);if(!w)return;
  if(a.type==="replace"){if(!files[0].type.startsWith("image/"))return toast(t("onlyImg"));return doReplace(a.id,files[0])}
  if(phaseOf(mm(),w)!=="live")return toast(t("uploadOff"));
  const img=files.filter(f=>f.type.startsWith("image/"));if(img.length<files.length)toast(t("onlyImg"));
  const st=S.stage[w.meal]=S.stage[w.meal]||[],left=w.max-mine(w.meal).length-st.length;
  if(left<=0){toast(t("maxMsg",w.max));return render()}
  let pick=img;if(pick.length>left){toast(t("trimMsg",left),"info");pick=pick.slice(0,left)}
  pick.forEach(f=>st.push({file:f,url:URL.createObjectURL(f)}));if(!st.length)delete S.stage[w.meal];render()});
async function shrink(file,max,qlt){const bmp=await createImageBitmap(file);const sc=Math.min(1,max/Math.max(bmp.width,bmp.height));
  const c=document.createElement("canvas");c.width=Math.round(bmp.width*sc);c.height=Math.round(bmp.height*sc);c.getContext("2d").drawImage(bmp,0,0,c.width,c.height);
  try{bmp.close()}catch(e){}return new Promise((r,j)=>c.toBlob(b=>b?r(b):j(new Error("blob")),"image/jpeg",qlt))}
async function prep(f){let full=await shrink(f,1280,.7);if(full.size>450e3)full=await shrink(f,1024,.6);if(full.size>450e3)full=await shrink(f,860,.55);
  const th=await shrink(f,320,.6);return{img:b64e(await full.arrayBuffer()),th:b64e(await th.arrayBuffer())}}
async function freshPos(){try{const p=(await getPos(8000)).coords;S.lat=p.latitude;S.lng=p.longitude}catch(e){}}
function upShow(txt,pct){const u=$("up");u.style.display="block";u.innerHTML=`<div>${txt}</div><div class="pg"><i style="width:${pct}%"></i></div>`}
async function afterUpload(){$("up").style.display="none";busy=false;try{await loadData()}catch(e){}render()}
async function submitStage(k){const w=W(k),st=S.stage[k]||[],c=mine(k).length,tot=c+st.length;
  if(!st.length)return toast(errT("NOPIC"));
  if(tot<w.min)return toast(t("minMsg",w.min-tot,w.min));             // 3 se kam -> error, submit nahi
  if(tot>w.max)return toast(t("maxMsg",w.max));                        // 5 se zyada kabhi nahi
  if(phaseOf(mm(),w)!=="live")return toast(t("uploadOff"));
  busy=true;upShow(t("saving",0,st.length),5);const pics=[];
  try{for(let i=0;i<st.length;i++){pics.push(await prep(st[i].file));upShow(t("saving",i+1,st.length),Math.round((i+1)/st.length*80))}}
  catch(e){toast(t("prepFail"));return afterUpload()}
  await freshPos();upShow(t("saving",st.length,st.length),92);
  try{const r=await api("submit",{meal:k,lat:S.lat,lng:S.lng,pics});
    if(r.ok){clearStage(k);toast(t("saved",r.n),"ok")}else toast(errT(r.err))}catch(e){toast(errT("FAIL"))}
  afterUpload()}
async function doReplace(id,f){busy=true;upShow(t("saving",0,1),20);
  try{const p=await prep(f);await freshPos();upShow(t("saving",1,1),80);const r=await api("replace",{id,lat:S.lat,lng:S.lng,...p});
    if(r.ok){const u=IC.get(id);if(u){URL.revokeObjectURL(u);IC.delete(id)}toast(t("replaced"),"ok")}else toast(errT(r.err))}catch(e){toast(errT("FAIL"))}
  afterUpload()}
async function del(id){if(!confirm(t("delQ")))return;let ok=false,er="FAIL";
  try{const r=await api("delete",{id});ok=r.ok;if(!ok)er=r.err||"FAIL"}catch(e){}
  if(ok){const u=IC.get(id);if(u){URL.revokeObjectURL(u);IC.delete(id)}if(S.vid===id)closeView()}
  try{await loadData();if(S.hist)await loadHist()}catch(e){}render();ok?toast(t("deleted"),"ok"):toast(errT(er))}

/* ---------- late photo (grace): kaaran 20+ shabd, live count ---------- */
let LATE=null;
function reasonEval(s,need){const ws=s.trim().split(/\s+/).filter(w=>/[A-Za-zऀ-ॿ]/.test(w)),n=ws.length;
  if(s.length>1200)return{n,err:"wLong"};
  if(n<need)return{n,err:"wMore",more:need-n};
  const lw=ws.map(w=>w.toLowerCase().replace(/[^a-z0-9ऀ-ॿ]/g,"")),cnt={};lw.forEach(w=>cnt[w]=(cnt[w]||0)+1);
  if(Object.keys(cnt).length<Math.max(8,Math.floor(need/2))||Math.max(...Object.values(cnt))>Math.max(4,n*.3))return{n,err:"wRep"};
  const bad=lw.filter(w=>(/^[a-z]+$/.test(w)&&w.length>=5&&!/[aeiouy]/.test(w))||w.length>25).length;
  if(bad&&bad>n*.2)return{n,err:"wJunk"};return{n,err:null}}
function lateAdd(k){const w=W(k);if(!w||phaseOf(mm(),w)!=="grace")return toast(errT("TIME"));
  const ms=mine(k);if(ms.some(x=>x.late))return toast(errT("LATEUSED"));if(ms.length>=w.max)return toast(t("maxMsg",w.max));
  LATE={meal:k,file:null};$("rmt").textContent=t("rmT",t(k));$("rmp").textContent=t("rmP",w.words);$("rmx").value="";
  const im=$("rmi");im.hidden=true;im.removeAttribute("src");$("rmf").textContent=t("rmPick");rmCheck();$("rm").style.display="flex"}
function closeRM(){$("rm").style.display="none";const im=$("rmi");if(im.dataset.u){URL.revokeObjectURL(im.dataset.u);im.dataset.u=""}LATE=null}
function rmCheck(){const w=LATE&&W(LATE.meal),need=w?w.words:20,v=reasonEval($("rmx").value,need);
  $("rmc").textContent=t("wc",v.n,need);$("rmc").className="wcn "+(v.n>=need?"ok":"bad");
  const h=$("rmh");if(v.err){h.textContent=t(v.err,v.more);h.className="bad"}else if(!(LATE&&LATE.file)){h.textContent=t("wPic");h.className="bad"}else{h.textContent=t("wOk");h.className="ok"}
  $("rms").disabled=!!v.err||!(LATE&&LATE.file)}
$("fl1").addEventListener("change",e=>{const f=e.target.files[0];e.target.value="";if(!f||!LATE)return;if(!f.type.startsWith("image/"))return toast(t("onlyImg"));
  LATE.file=f;const im=$("rmi");if(im.dataset.u)URL.revokeObjectURL(im.dataset.u);im.dataset.u=URL.createObjectURL(f);im.src=im.dataset.u;im.hidden=false;$("rmf").textContent=t("rmChange");rmCheck()});
async function submitLate(){if(!LATE||!LATE.file)return rmCheck();const w=W(LATE.meal),reason=$("rmx").value.trim();if(reasonEval(reason,w.words).err)return rmCheck();
  const f=LATE.file,k=LATE.meal;closeRM();busy=true;upShow(t("saving",0,1),20);
  try{const p=await prep(f);await freshPos();upShow(t("saving",1,1),80);const r=await api("submit",{meal:k,lat:S.lat,lng:S.lng,pics:[p],reason});
    r.ok?toast(t("saved",1),"ok"):toast(errT(r.err))}catch(e){toast(errT("FAIL"))}
  afterUpload()}

/* ---------- start ---------- */
async function enter(){stopAll();S.tab=S.role==="admin"?"dash":"today";S.alog=[];S.ids=null;document.body.classList.remove("blk");showLoading("loading");
  try{await loadData()}catch(e){return e.message==="CLOSED"?show404():showErr("dataErr")}
  const m=mm();S.lastPh={};S.win.forEach(w=>S.lastPh[w.meal]=phaseOf(m,w));
  render();initAlerts();loadHist().then(()=>{if(S.screen==="main"&&!busy)render()});
  timers=[setInterval(tick,1000),
    setInterval(async()=>{if(busy||S.screen!=="main")return;try{await loadData();if(!busy)render()}catch(e){if(e.message==="CLOSED")show404()}},S.role==="admin"?30000:45000),
    setInterval(()=>{if(S.screen==="main"&&!busy)reauth()},600000)]}
(async function init(){applyLang();
  if(CFG.nf)return show404();
  if(reloadGuard())return show404(true);
  if(!window.crypto||!crypto.subtle)return show404();
  showLoading("locating");
  try{const p=(await getPos()).coords;S.lat=p.latitude;S.lng=p.longitude}catch(e){return show404()}
  let r;try{r=await doAccess()}catch(e){return e.message==="db"?showErr("srvErr"):show404()}
  if(r.closed)return r.blocked?showBlock():show404();
  S.tok=r.tok;S.tn=r.tn;S.role=r.role;S.all=r.all;
  if(r.role==="none"){ls.d("lt");showLogin()}else enter()})();
</script></body></html>
"""
