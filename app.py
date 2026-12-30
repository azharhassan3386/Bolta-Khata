"""Bolta Khata, marhala 1: jumla likho, dekho, phir save karo."""
import base64
import datetime
import hashlib
import html
import os
import re
import secrets
import sqlite3
import time
from contextlib import closing

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field

DB = "bolta.db"
app = FastAPI()


def hash_pin(pin, salt=""):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 100_000)
    return f"pbkdf2${salt}${digest.hex()}"


def load_pin():
    """pin.txt mein sirf hash rehta hai. Naya PIN likhein to woh bhi hash ho jata hai."""
    text = ""
    if os.path.exists("pin.txt"):
        with open("pin.txt") as f:
            text = f.read().strip()
    if text.startswith("pbkdf2$"):
        return text
    if not text:
        text = str(secrets.randbelow(900000) + 100000)
        print("Aap ka naya PIN (likh lein, dobara nahi dikhega):", text)
    with open("pin.txt", "w") as f:
        f.write(hash_pin(text))
    return hash_pin(text)


PIN = load_pin()
fails = {"count": 0, "until": 0.0}


def pin_ok(given):
    return secrets.compare_digest(hash_pin(given, PIN.split("$")[1]), PIN)


@app.middleware("http")
async def login(request, call_next):
    """Username kuch bhi, password = pin.txt wala PIN."""
    if PIN:
        given = ""
        auth = request.headers.get("authorization", "")
        if auth.startswith("Basic "):
            try:
                given = base64.b64decode(auth[6:]).decode().split(":", 1)[1]
            except (ValueError, IndexError):
                pass
        if time.time() < fails["until"]:
            return Response("Bohat ghalat koshishein. 1 minute baad try karein", 429)
        if given and pin_ok(given):
            fails["count"] = 0
        else:
            if given:
                fails["count"] += 1
                if fails["count"] >= 5:
                    fails.update(count=0, until=time.time() + 60)
            return Response("PIN chahiye", 401, {"WWW-Authenticate": "Basic"})
    return await call_next(request)


def backup(con, tag=""):
    """Aaj ki copy. tag ho to alag file, jo baad mein overwrite nahi hoti."""
    folder = os.path.join(os.path.dirname(os.path.abspath(DB)), "backups")
    os.makedirs(folder, exist_ok=True)
    with closing(sqlite3.connect(os.path.join(folder, f"bolta-{datetime.date.today()}{tag}.db"))) as copy:
        con.backup(copy)


LETTERS = dict(zip("بپتٹثجچحخدڈذرڑزژسشصضطظغفقکگلمنںوہھیےعاآئء",
                   "b p t t s j ch h kh d d z r r z z s sh s z t z gh f k k g l m n n . h . . . . . . .".split()))


def skeleton(name):
    """Ali aur علی dono 'l' bante hain: huroof-e-illat hata dete hain."""
    latin = "".join(LETTERS.get(c, c) for c in name.lower()).replace("q", "k")
    return re.sub(r"(.)\1+", r"\1", re.sub(r"[aeiouwy. ]", "", latin))


def same_customer(con, name):
    names = [r[0] for r in con.execute("SELECT DISTINCT name FROM entries")]
    if name in names:
        return name
    matches = [n for n in names if skeleton(n) == skeleton(name)
               and n.isascii() != name.isascii()]  # sirf Urdu <-> Roman
    return matches[0] if len(matches) == 1 else name

UNITS = {"ek": 1, "aik": 1, "do": 2, "teen": 3, "char": 4, "paanch": 5, "panch": 5,
         "chay": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "bees": 20,
         "tees": 30, "chalees": 40, "pachas": 50, "pachaas": 50, "saath": 60,
         "sattar": 70, "assi": 80, "nabbe": 90, "dedh": 1.5, "dhai": 2.5}
SCALES = {"sau": 100, "so": 100, "hazar": 1000, "hazaar": 1000, "lakh": 100000}
FILLER = {"ko", "ka", "ki", "ke", "ne", "rupay", "rupaye", "rs", "likho", "likh",
          "karo", "kar", "do", "dein", "diya", "diye", "hai", "hain"}
TYPES = {"udhaar": "udhaar", "udhar": "udhaar", "wapsi": "wapsi",
         "wapas": "wapsi", "jama": "wapsi"}

# awaaz Urdu rasm ul khat mein aati hai, usay Roman mein badlein
URDU = {"کتنا": "kitna", "کتنے": "kitna", "بقایا": "baqaya", "حساب": "hisab", "ادھار": "udhaar", "دار": "udhaar", "دھار": "udhaar", "ادار": "udhaar", "اودھار": "udhaar", "اُدھار": "udhaar", "واپسی": "wapsi", "واپس": "wapas", "جمع": "jama",
        "کو": "ko", "کا": "ka", "کی": "ki", "کے": "ke", "نے": "ne", "روپے": "rupay", "روپیہ": "rupay",
        "لکھو": "likho", "لکھ": "likh", "لکھیں": "likhein", "کرو": "karo", "کر": "kar", "دو": "do",
        "دیں": "dein", "دیا": "diya", "دیے": "diye", "ہے": "hai", "ہیں": "hain", "ایک": "ek",
        "تین": "teen", "چار": "char", "پانچ": "paanch", "چھ": "chay", "سات": "saat", "آٹھ": "aath",
        "نو": "nau", "دس": "das", "بیس": "bees", "تیس": "tees", "چالیس": "chalees", "پچاس": "pachas",
        "ساٹھ": "saath", "ستر": "sattar", "اسی": "assi", "نوے": "nabbe", "ڈیڑھ": "dedh",
        "ڈھائی": "dhai", "سو": "sau", "ہزار": "hazar", "لاکھ": "lakh"}


def safety_copy(con, why):
    backup(con, f"-{why}-{datetime.datetime.now():%H%M%S-%f}")


def check_limit(con, name):
    row = con.execute("SELECT max_amount FROM info WHERE name = ?", (name,)).fetchone()
    if row and row[0] and balance(con, name) > row[0]:
        con.execute("ROLLBACK")
        raise HTTPException(400, f"Limit Rs {row[0]} se zyada. Pehle limit barhayein")


def db():
    con = sqlite3.connect(DB, isolation_level=None)
    con.execute("CREATE TABLE IF NOT EXISTS entries "
                "(id INTEGER PRIMARY KEY, name TEXT, type TEXT, amount INTEGER, "
                "created_at TEXT DEFAULT CURRENT_TIMESTAMP)")
    con.execute("CREATE TABLE IF NOT EXISTS phones (name TEXT PRIMARY KEY, phone TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS info (name TEXT PRIMARY KEY, due TEXT, max_amount INTEGER)")
    if "note" not in [c[1] for c in con.execute("PRAGMA table_info(entries)")]:
        con.execute("ALTER TABLE entries ADD COLUMN note TEXT DEFAULT ''")
    return closing(con)


def balance(con, name):
    return con.execute("SELECT COALESCE(SUM(CASE type WHEN 'udhaar' THEN amount "
                       "ELSE -amount END), 0) FROM entries WHERE name = ?",
                       (name,)).fetchone()[0]


def split_words(sentence):
    return [URDU.get(w, w) for w in re.findall(r"[^\s.,!?۔،؟]+", sentence.lower())]


def question_name(words):
    """'Ali ka kitna baqaya hai' se 'Ali'. Sawal na ho to None."""
    ask = {"kitna", "kitne", "hisab"}
    if not ask & set(words) or set(words) & set(TYPES):
        return None
    skip = ask | FILLER | {"baqaya", "batao", "btao"}
    return " ".join(w for w in words if w not in skip).title()


def parse(sentence):
    words = split_words(sentence)
    # "udhaar wapsi" / "udhaar wapas" ka matlab wapsi hai
    words = [w for i, w in enumerate(words)
             if not (TYPES.get(w) == "udhaar" and TYPES.get(" ".join(words[i + 1:i + 2])) == "wapsi")]
    types, name, numbers = set(), [], []
    total = part = 0
    in_number = False
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else ""
        is_number = w.isdigit() or w in SCALES or (w in UNITS and (w != "do" or nxt in SCALES))
        if is_number:
            if w in SCALES:
                if SCALES[w] == 100:
                    part = (part or 1) * 100
                else:
                    total += (part or 1) * SCALES[w]
                    part = 0
            else:
                part += int(w) if w.isdigit() else UNITS[w]
            in_number = True
            continue
        if in_number:
            numbers.append(total + part)
            total = part = 0
            in_number = False
        if w in TYPES:
            types.add(TYPES[w])
        elif w not in FILLER and not w.startswith("likh"):  # likhoo, likhdo, likhein
            name.append(w)
    if in_number:
        numbers.append(total + part)
    if len(types) != 1 or len(numbers) != 1 or not name:
        raise HTTPException(400, "Samajh nahi aaya. Misaal: Ali ko 500 udhaar likho")
    amount = numbers[0]
    if amount != int(amount) or not 0 < amount <= 1_000_000:
        raise HTTPException(400, "Raqam ghalat hai")
    return {"name": " ".join(name).title(), "type": types.pop(), "amount": int(amount)}


class Sentence(BaseModel):
    text: str = Field(max_length=200)


class Entry(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    type: str = Field(pattern="^(udhaar|wapsi)$")
    amount: int = Field(gt=0, le=1_000_000)
    note: str = Field(default="", max_length=100)


@app.get("/")
def home():
    return FileResponse("index.html")


@app.post("/parse")
def read_sentence(s: Sentence):
    name = question_name(split_words(s.text))
    if name is not None:
        with db() as con:
            name = same_customer(con, name)
            if not con.execute("SELECT 1 FROM entries WHERE name = ?", (name,)).fetchone():
                raise HTTPException(404, "Is naam ka customer nahi mila")
            return {"sawal": True, "name": name, "baqaya": balance(con, name)}
    entry = parse(s.text)
    with db() as con:
        entry["name"] = same_customer(con, entry["name"])
        entry["baqaya"] = balance(con, entry["name"])
        entry["naya"] = not con.execute("SELECT 1 FROM entries WHERE name = ?",
                                        (entry["name"],)).fetchone()
    return entry


@app.post("/entries", status_code=201)
def save(e: Entry):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")  # check aur save aik hi lock mein
        if e.type == "wapsi" and e.amount > balance(con, e.name):
            con.execute("ROLLBACK")
            raise HTTPException(400, "Wapsi baqaya se zyada hai")
        con.execute("INSERT INTO entries (name, type, amount, note) VALUES (?, ?, ?, ?)",
                    (e.name, e.type, e.amount, e.note))
        if e.type == "udhaar":
            check_limit(con, e.name)
        con.execute("COMMIT")
        backup(con)
        return {"name": e.name, "baqaya": balance(con, e.name)}


@app.get("/customers")
def customers(search: str = ""):
    today = str(datetime.date.today())
    with db() as con:
        names = [r[0] for r in con.execute("SELECT DISTINCT name FROM entries")]
        if search:
            names = [n for n in names if search.lower() in n.lower() or (
                skeleton(n) == skeleton(search) and n.isascii() != search.isascii())]
        rows = []
        for n in names:
            due, limit = con.execute("SELECT due, max_amount FROM info WHERE name = ?",
                                     (n,)).fetchone() or (None, None)
            owed = balance(con, n)
            rows.append({"name": n, "baqaya": owed, "due": due, "limit": limit,
                         "late": bool(due and due < today and owed > 0)})
    return sorted(rows, key=lambda r: -r["baqaya"])


@app.get("/history")
def history(name: str):
    with db() as con:
        rows = con.execute("SELECT id, type, amount, note, datetime(created_at, 'localtime') FROM entries "
                           "WHERE name = ? ORDER BY id", (name,)).fetchall()
    return [dict(zip(("id", "type", "amount", "note", "time"), r)) for r in rows]


@app.get("/last")
def last():
    with db() as con:
        row = con.execute("SELECT id, name, type, amount FROM entries ORDER BY id DESC LIMIT 1").fetchone()
    return dict(zip(("id", "name", "type", "amount"), row)) if row else None


@app.delete("/entries/{entry_id}")
def undo(entry_id: int):
    # sirf aakhri entry, is liye baqaya kabhi minus nahi hota
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT MAX(id) FROM entries").fetchone()[0] != entry_id:
            con.execute("ROLLBACK")
            raise HTTPException(409, "Yeh ab aakhri entry nahi hai")
        con.execute("ROLLBACK")
        safety_copy(con, "before-undo")
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM entries WHERE id = ? AND id = (SELECT MAX(id) FROM entries)", (entry_id,))
        con.execute("COMMIT")
    return {"ok": True}


class Phone(BaseModel):
    name: str
    phone: str = Field(pattern=r"^03\d{9}$")


@app.post("/phone")
def save_phone(p: Phone):
    with db() as con:
        con.execute("INSERT OR REPLACE INTO phones VALUES (?, ?)", (p.name, p.phone))
    return {"ok": True}


@app.get("/reminder")
def reminder(name: str):
    with db() as con:
        row = con.execute("SELECT phone FROM phones WHERE name = ?", (name,)).fetchone()
        return {"phone": row and "92" + row[0][1:], "baqaya": balance(con, name)}


@app.get("/report", response_class=HTMLResponse)
def report(month: str = Query("", pattern=r"^(\d{4}-\d{2})?$")):
    month = month or datetime.date.today().strftime("%Y-%m")
    with db() as con:
        rows = con.execute("SELECT name, SUM(CASE type WHEN 'udhaar' THEN amount ELSE 0 END), "
                           "SUM(CASE type WHEN 'wapsi' THEN amount ELSE 0 END) FROM entries "
                           "WHERE strftime('%Y-%m', created_at, 'localtime') = ? GROUP BY name",
                           (month,)).fetchall()
        body = "".join(f"<tr><td>{html.escape(n)}<td>{u}<td>{w}<td>{balance(con, n)}" for n, u, w in rows)
    return (f'<meta charset="utf-8"><title>Report {month}</title>'
            "<style>body{font:16px system-ui}table{border-collapse:collapse}td,th{border:1px solid #999;padding:8px}</style>"
            f'<form><input type="month" name="month" value="{month}"><button>Dekhein</button></form>'
            f"<h1>Mahana report {month}</h1><p>PDF ke liye Ctrl+P, phir Save as PDF</p>"
            f"<table><tr><th>Naam<th>Udhaar<th>Wapsi<th>Kul baqaya{body}</table>")


class Change(BaseModel):
    type: str = Field(pattern="^(udhaar|wapsi)$")
    amount: int = Field(gt=0, le=1_000_000)
    note: str = Field(default="", max_length=100)


@app.put("/entries/{entry_id}")
def edit(entry_id: int, c: Change):
    with db() as con:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT name, type, amount FROM entries WHERE id = ?", (entry_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Entry nahi mili")
        con.execute("ROLLBACK")
        safety_copy(con, "before-edit")
        con.execute("BEGIN IMMEDIATE")
        before = balance(con, row[0])
        con.execute("UPDATE entries SET type = ?, amount = ?, note = ? WHERE id = ?",
                    (c.type, c.amount, c.note, entry_id))
        if balance(con, row[0]) < 0:
            con.execute("ROLLBACK")
            raise HTTPException(400, "Is tabdeeli se baqaya minus ho jayega")
        if balance(con, row[0]) > before:
            check_limit(con, row[0])
        con.execute("COMMIT")
        backup(con)
    return {"ok": True}


class Rename(BaseModel):
    old: str
    new: str = Field(min_length=1, max_length=50)
    keep: str = Field(default="", pattern="^(|old|new)$")


@app.post("/rename")
def rename(r: Rename):
    """Naya naam pehle se ho to dono khatay mil jate hain."""
    new = r.new.strip()
    if not new or new == r.old:
        raise HTTPException(400, "Naya naam likhein")
    with db() as con:
        for table in ("phones", "info"):
            a = con.execute(f"SELECT * FROM {table} WHERE name = ?", (r.old,)).fetchone()
            b = con.execute(f"SELECT * FROM {table} WHERE name = ?", (new,)).fetchone()
            if a and b and a[1:] != b[1:] and not r.keep:
                raise HTTPException(409, "conflict")
        safety_copy(con, "before-rename")
        con.execute("BEGIN IMMEDIATE")
        con.execute("UPDATE entries SET name = ? WHERE name = ?", (new, r.old))
        for table in ("phones", "info"):
            if r.keep == "old" and con.execute(f"SELECT 1 FROM {table} WHERE name = ?", (r.old,)).fetchone():
                con.execute(f"DELETE FROM {table} WHERE name = ?", (new,))
            con.execute(f"UPDATE OR IGNORE {table} SET name = ? WHERE name = ?", (new, r.old))
            con.execute(f"DELETE FROM {table} WHERE name = ?", (r.old,))
        con.execute("COMMIT")
    return {"name": new}


class Info(BaseModel):
    name: str
    due: str = Field(default="", pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    limit: int = Field(default=0, ge=0, le=10_000_000)


@app.post("/info")
def save_info(i: Info):
    if i.due:
        try:
            datetime.date.fromisoformat(i.due)
        except ValueError:
            raise HTTPException(400, "Yeh tareekh calendar mein nahi")
    with db() as con:
        con.execute("INSERT OR REPLACE INTO info VALUES (?, ?, ?)", (i.name, i.due, i.limit))
    return {"ok": True}
