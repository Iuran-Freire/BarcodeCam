import sqlite3

# Conectar ao banco
conn = sqlite3.connect("produtos.db")
cur = conn.cursor()

# Apagar o último registro (maior ID)
cur.execute("DELETE FROM produtos WHERE id = (SELECT MAX(id) FROM produtos)")
conn.commit()

# Mostrar quantos ainda existem no banco
cur.execute("SELECT COUNT(*) FROM produtos")
total = cur.fetchone()[0]

print("🗑️ Último registro apagado com sucesso.")
print(f"📊 Agora existem {total} registros no banco.")

conn.close()
