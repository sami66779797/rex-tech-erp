# REX TECH ERP

Custom ERP for REX TECH: USD only, chart of accounts on the Lebanese General Accounting Plan,
no VAT or Ministry of Finance features. Runs as a web app on one office PC and is opened from
any browser on the office network.

The clickable draft that fixed the screens and flows is in `prototype/index.html`
(open it in a browser; it keeps its own data in that browser).

## What Phase 1 contains

- **Chart of accounts** (`ledger`): 3-digit main accounts from the Lebanese plan, 7-digit
  sub-accounts (main + 4-digit counter). Customers (411), suppliers (401), cash boxes (530),
  banks (512) and staff (421) are sub-accounts. `manage.py seed_chart` loads it.
- **Items and stock** (`stock`): five item types (merchandise, raw material, manufactured
  product, service, project work), always counted in pieces. Stock on hand and average cost
  come only from stock moves.
- **Documents** (`documents`): sales invoice, purchase invoice, receipt, payment, journal entry,
  stock in, stock out. Posting writes the journal entry and stock moves
  (`documents/posting.py`). Receipts and payments settle named invoices. Account choices per
  item type live in `ledger/posting_map.py`.
- **Projects** (`projects`): planned items and services, tasks per person with dates. Follow-up
  only: never posts. Actual revenue and cost come from documents carrying the project.
- **Assets** (`assets`): register with value today (straight line). Not posted yet.
- **Roles**: Owner, Accountant, Sales (`manage.py setup_roles`). Lock date in Company settings.
- **Screens (Phase 2, `web`)**: home dashboard with to-do list, chart of accounts by type with
  statements, one editor for every document type (journal entry preview, post / un-post, print),
  stock list, reports (trial balance, profit by business line, open invoices, journal).
  Items, projects, assets, staff and settings are still edited in the Back office (`/admin/`).

## Install on the office PC (Windows)

1. Install Python 3.12 or newer from python.org (tick "Add python.exe to PATH").
2. Download this repository (green Code button, Download ZIP) and unzip it, e.g. to `C:\rex-tech-erp`.
3. Double-click `scripts\install.bat` and follow it; it asks you for your login.
4. Double-click `scripts\start.bat`. Open http://localhost:8000 on this PC, or
   http://<this PC's name>:8000 from another PC in the office.
5. Backups: schedule `scripts\backup.bat` daily in Task Scheduler. Point `ERP_BACKUP_DIR`
   to a OneDrive/Google Drive folder for the cloud copy (see the comment in the file).

Set `ERP_SECRET_KEY` to a long random value on the office PC (`setx ERP_SECRET_KEY "..."`).

## Developer commands

```
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_demo      # sample company, same as the draft
python manage.py runserver
python manage.py test
python manage.py repost_all     # rebuild all postings from documents
```
