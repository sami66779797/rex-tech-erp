"""Which accounts each kind of item and document posts to.

Codes are sub-accounts seeded by `manage.py seed_chart`. Change them here if an
accountant prefers other codes; nothing else in the code hard-codes accounts.
"""

ITEM_TYPES = {
    # stock: stock account, sales: revenue account, cogs: cost of sales,
    # purchase: where a non-stock purchase goes, prefix: item code prefix.
    "merch": {"stock": "3710001", "sales": "7010001", "cogs": "6050001", "prefix": "371", "line": "retail"},
    "raw": {"stock": "3110001", "sales": "7010001", "cogs": "6050001", "prefix": "311", "line": "manufacturing"},
    "made": {"stock": "3510001", "sales": "7110001", "cogs": "6050002", "prefix": "351", "line": "manufacturing"},
    "service": {"sales": "7130001", "purchase": "6210001", "prefix": "713", "line": "services"},
    "project": {"sales": "7120001", "purchase": "6210001", "prefix": "712", "line": "projects"},
}

DISCOUNT_GIVEN = "7090001"
INTERNAL_USE = "6050003"
PRODUCTION_WIP = "3310001"
DEFAULT_CASH = "5300001"
CASH_CUSTOMER = "4110001"

# New sub-accounts go under this main account when you only pick the account type.
GROUP_DEFAULT_MAIN = {
    "customer": "411", "supplier": "401", "cash": "530", "bank": "512", "employee": "421",
    "asset": "226", "stock": "371", "income": "713", "expense": "626", "capital": "101", "other": "540",
}
OPENING_BALANCES = "1210001"
STOCK_ADJUSTMENTS = "6550001"

# 3-digit main accounts from the Lebanese plan: code, name, group.
MAIN_ACCOUNTS = [
    ("101", "Capital", "capital"), ("108", "Owner drawings and contributions", "capital"),
    ("121", "Retained earnings and opening balances", "capital"), ("138", "Result of the year", "capital"),
    ("168", "Loans", "capital"),
    ("214", "Software and licences", "asset"), ("224", "Machinery and tools", "asset"),
    ("225", "Vehicles", "asset"), ("226", "Equipment and furniture", "asset"),
    ("282", "Accumulated depreciation", "asset"),
    ("311", "Raw materials", "stock"), ("321", "Consumables and packaging", "stock"),
    ("331", "Work in progress", "stock"), ("341", "Projects in progress", "stock"),
    ("351", "Finished goods", "stock"), ("371", "Merchandise for resale", "stock"),
    ("401", "Suppliers", "supplier"), ("409", "Advances to suppliers", "other"),
    ("411", "Customers", "customer"), ("413", "Cheques receivable", "other"),
    ("419", "Customer advances", "other"), ("421", "Staff pay due", "employee"),
    ("428", "Staff advances", "employee"),
    ("512", "Banks", "bank"), ("530", "Cash boxes", "cash"), ("540", "Internal transfers", "other"),
    ("601", "Purchase costs (freight, customs)", "expense"), ("605", "Cost of goods sold", "expense"),
    ("621", "Subcontractors", "expense"), ("625", "Rent", "expense"),
    ("626", "Other external services", "expense"), ("631", "Salaries and wages", "expense"),
    ("651", "Depreciation", "expense"), ("655", "Stock adjustments and write-offs", "expense"),
    ("673", "Bank charges", "expense"),
    ("701", "Sales of merchandise", "income"), ("709", "Discounts given", "income"),
    ("711", "Sales of manufactured products", "income"), ("712", "Project revenue", "income"),
    ("713", "Service revenue", "income"), ("781", "Other gains", "income"),
]

DEFAULT_SUB_ACCOUNTS = [
    ("1010001", "Owner capital"), ("1210001", "Opening balances"),
    ("3110001", "Raw materials stock"), ("3310001", "Production in progress"),
    ("3510001", "Finished goods stock"), ("3710001", "Merchandise stock"),
    ("4110001", "Cash customer"), ("4210001", "Salaries payable"),
    ("5120001", "Bank account USD"), ("5300001", "Main cash box"), ("5300002", "Petty cash"),
    ("6010001", "Freight and customs on purchases"), ("6050001", "Cost of merchandise sold"),
    ("6050002", "Cost of manufactured products sold"), ("6050003", "Stock used internally (services, own use)"), ("6210001", "Subcontractors and bought-in services"),
    ("6250001", "Rent"), ("6260001", "Electricity and generator"), ("6260002", "Transport and delivery"),
    ("6310001", "Salaries, monthly staff"), ("6310002", "Daily wages"), ("6550001", "Stock adjustments"),
    ("6730001", "Bank charges"),
    ("7010001", "Retail sales"), ("7090001", "Discounts given"), ("7110001", "Sales of manufactured products"),
    ("7120001", "Project revenue"), ("7130001", "Service revenue"),
]
