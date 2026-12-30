import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app

app.PIN = ""  # tests mein login band


def test_parse():
    assert app.parse("Ali ko paanch sau ka udhaar likh do") == {"name": "Ali", "type": "udhaar", "amount": 500}
    assert app.parse("Bilal ne do hazar wapas kiye".replace(" kiye", ""))["amount"] == 2000
    for bad in ["Ali 500", "Ali udhaar", "Ali 500 udhaar 200"]:
        with pytest.raises(HTTPException):
            app.parse(bad)


def test_wapsi_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "t.db"))
    c = TestClient(app.app)
    assert c.post("/entries", json={"name": "Ali", "type": "udhaar", "amount": 500}).json()["baqaya"] == 500
    assert c.post("/entries", json={"name": "Ali", "type": "wapsi", "amount": 600}).status_code == 400


def test_urdu_speech():
    assert app.parse("علی کو پانچ سو ادھار لکھ دو۔") == {"name": "علی", "type": "udhaar", "amount": 500}


def test_question_history_undo(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "t.db"))
    c = TestClient(app.app)
    c.post("/entries", json={"name": "Ali", "type": "udhaar", "amount": 500})
    assert c.post("/parse", json={"text": "Ali ka kitna baqaya hai"}).json()["baqaya"] == 500
    assert len(c.get("/history?name=Ali").json()) == 1
    last = c.get("/last").json()["id"]
    assert c.delete(f"/entries/{last}").status_code == 200
    assert c.delete(f"/entries/{last}").status_code == 409
    assert c.get("/customers").json() == []


def test_login_names_backup_whatsapp(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "t.db"))
    monkeypatch.setattr(app, "PIN", app.hash_pin("123456"))
    c = TestClient(app.app)
    assert c.get("/customers").status_code == 401
    c.auth = ("x", "123456")
    c.post("/entries", json={"name": "Ali", "type": "udhaar", "amount": 500})
    assert c.post("/parse", json={"text": "علی 100 واپسی"}).json()["name"] == "Ali"
    assert list((tmp_path / "backups").glob("*.db"))
    c.post("/phone", json={"name": "Ali", "phone": "03001234567"})
    assert c.get("/reminder?name=Ali").json() == {"phone": "923001234567", "baqaya": 500}
    assert "Ali" in c.get("/report").text


def test_edit_rename_due_search(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "t.db"))
    c = TestClient(app.app)
    c.post("/entries", json={"name": "علی", "type": "udhaar", "amount": 500})
    c.post("/entries", json={"name": "علی", "type": "wapsi", "amount": 400, "note": "cash"})
    assert c.get("/customers?search=Ali").json()[0]["name"] == "علی"
    assert c.put("/entries/1", json={"type": "udhaar", "amount": 100}).status_code == 400
    assert c.put("/entries/1", json={"type": "udhaar", "amount": 600, "note": "atta"}).status_code == 200
    c.post("/info", json={"name": "علی", "due": "2020-01-01", "limit": 5000})
    c.post("/entries", json={"name": "Ali", "type": "udhaar", "amount": 50})
    assert c.post("/rename", json={"old": "علی", "new": "Ali"}).status_code == 200
    (row,) = c.get("/customers").json()
    assert (row["name"], row["baqaya"], row["late"], row["limit"]) == ("Ali", 250, True, 5000)
    assert c.get("/report?month=2020-01").status_code == 200


def test_limit_dates_merge_backup_lockout(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "DB", str(tmp_path / "t.db"))
    c = TestClient(app.app)
    c.post("/info", json={"name": "Ali", "limit": 1000})
    ali = {"name": "Ali", "type": "udhaar", "amount": 900}
    assert c.post("/entries", json=ali).status_code == 201
    assert c.post("/entries", json=ali).status_code == 400
    assert c.put("/entries/1", json={"type": "udhaar", "amount": 2000}).status_code == 400
    assert c.post("/info", json={"name": "Ali", "due": "2027-15-45"}).status_code == 400
    c.post("/info", json={"name": "Bilal", "limit": 50})
    assert c.post("/rename", json={"old": "Ali", "new": "Bilal"}).status_code == 409
    assert c.post("/rename", json={"old": "Ali", "new": "Bilal", "keep": "old"}).status_code == 200
    assert c.get("/customers").json()[0]["limit"] == 1000
    assert c.delete("/entries/1").status_code == 200
    assert list((tmp_path / "backups").glob("*before-undo*"))
    monkeypatch.setattr(app, "PIN", app.hash_pin("123456"))
    monkeypatch.setattr(app, "fails", {"count": 0, "until": 0.0})
    for _ in range(5):
        c.get("/customers", auth=("x", "000000"))
    assert c.get("/customers", auth=("x", "123456")).status_code == 429
