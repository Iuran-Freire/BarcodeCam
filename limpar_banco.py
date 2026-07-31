import sqlite3

conn = sqlite3.connect("produtos.db")
cur = conn.cursor()

# apaga tudo da tabela
cur.execute("DELETE FROM produtos")
conn.commit()

# opcional: resetar contador de IDs também
cur.execute("DELETE FROM sqlite_sequence WHERE name='produtos'")
conn.commit()

conn.close()

print("🚮 Banco limpo! Nenhum registro em 'produtos'.")
