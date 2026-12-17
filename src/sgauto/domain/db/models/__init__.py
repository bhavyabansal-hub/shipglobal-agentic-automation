"""One file per DB table, all in this folder: <table>_model.py (e.g. vendor_model.py,
orders_model.py). No subfolders. Each file: one DbModel with TABLE = "<table>", its Row classes and
static %s queries that read FROM that table only (D-52).
"""
