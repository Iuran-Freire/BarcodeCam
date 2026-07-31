import sqlite3
from tabulate import tabulate

conn = sqlite3.connect("produtos.db")
cur = conn.cursor()
cur.execute("SELECT id, sn, mac FROM produtos")
rows = cur.fetchall()

headers = ["ID", "S/N", "MAC"]
print(tabulate(rows, headers=headers, tablefmt="grid"))

conn.close()

