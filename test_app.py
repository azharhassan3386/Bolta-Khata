import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

import app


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
