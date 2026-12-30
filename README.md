# Bolta Khata

A small udhaar (credit) ledger for a shop. Add entries by speaking (Urdu, Chrome, needs internet), typing or a form.

Features: confirm before saving, balances that cannot go below zero, history, edit and undo, rename/merge, due dates and limits, WhatsApp reminder, monthly report, PIN login, daily local backup.

## Run (Windows)

    python -m venv venv
    venv\Scripts\python -m pip install -r requirements.txt
    venv\Scripts\python -m pytest -q
    start.bat

The PIN is written to `pin.txt` on first run. Made for local use only; it is not hardened for the internet.
