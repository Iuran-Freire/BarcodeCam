# app.py
import threading, webbrowser, socket, subprocess
from flask import Flask, render_template, Response, jsonify, request
import cv2, sqlite3, threading, time, re, atexit, os
from pyzbar.pyzbar import decode, ZBarSymbol
from collections import deque
from io import BytesIO
from openpyxl import Workbook

app = Flask(__name__, static_folder="static", template_folder="templates")

# ============== Sinal de encerramento (para parar a câmera) ==============
stop_event = threading.Event()

# ============== Banco de dados ==============
DB_PATH = "produtos.db"
conn = sqlite3.connect(DB_PATH, check_same_thread=False)
cur = conn.cursor()
cur.execute("""
CREATE TABLE IF NOT EXISTS produtos (
    id   INTEGER PRIMARY KEY AUTOINCREMENT,
    sn   TEXT UNIQUE,
    mac  TEXT UNIQUE
)
""")
conn.commit()

def salvar_produto(sn, mac):
    try:
        cur.execute("INSERT INTO produtos (sn, mac) VALUES (?, ?)", (sn, mac))
        conn.commit()
        set_status(f"💾 Salvo: S/N={sn} | MAC={mac}")
    except sqlite3.IntegrityError:
        set_status("⚠️ Já existe no banco — ignorado")

def ultimos_registros(n=10):
    rows = cur.execute("SELECT id, sn, mac FROM produtos ORDER BY id DESC LIMIT ?", (n,)).fetchall()
    return [{"id": r[0], "sn": r[1], "mac": r[2]} for r in rows]

def apagar_ultimo():
    row = cur.execute("SELECT id FROM produtos ORDER BY id DESC LIMIT 1").fetchone()
    if not row: return 0, None
    last_id = row[0]
    cur.execute("DELETE FROM produtos WHERE id = ?", (last_id,))
    conn.commit()
    return 1, last_id

def apagar_todos():
    cur.execute("DELETE FROM produtos")
    conn.commit()
    try:
        cur.execute("DELETE FROM sqlite_sequence WHERE name='produtos'")
        conn.commit()
    except Exception:
        pass

# ============== Regras S/N & MAC ==============
SN_LEN = 13
REGEX_MAC_12HEX = re.compile(r"^[0-9A-F]{12}$", re.IGNORECASE)

def classify_payload(txt: str):
    raw = txt.strip()
    up  = raw.upper().replace(":", "").replace("-", "")
    if REGEX_MAC_12HEX.fullmatch(up):
        mac = ":".join([up[i:i+2] for i in range(0, 12, 2)])
        return "MAC", mac
    if len(up) == SN_LEN and up.isalnum():
        return "S/N", up
    return None, None

def get_allowed_symbols_1d():
    names = ["CODE128","CODE39","CODE93","EAN13","EAN8","UPCA","UPCE","I25","CODABAR"]
    return [getattr(ZBarSymbol, n) for n in names if hasattr(ZBarSymbol, n)]
ALLOWED_SYMBOLS = get_allowed_symbols_1d()

# ============== Estabilização ==============
STABLE_HITS = 2
STABLE_WINDOW_SEC = 1.5
COOLDOWN_SEC = 0.8
last_save_ts = 0.0

class Stabilizer:
    def __init__(self, hits=2, window=1.5):
        self.hits = hits; self.window = window
        self.sn_buf = deque(maxlen=hits);  self.mac_buf = deque(maxlen=hits)
        self.sn_t0 = None;                 self.mac_t0 = None
    def push(self, kind, value):
        now = time.time()
        if kind == "S/N":
            if self.sn_t0 is None or (now - self.sn_t0) > self.window:
                self.sn_buf.clear(); self.sn_t0 = now
            if value: self.sn_buf.append(value)
        elif kind == "MAC":
            if self.mac_t0 is None or (now - self.mac_t0) > self.window:
                self.mac_buf.clear(); self.mac_t0 = now
            if value: self.mac_buf.append(value)
    def stable_sn(self):  return len(self.sn_buf)==self.hits and len(set(self.sn_buf))==1
    def stable_mac(self): return len(self.mac_buf)==self.hits and len(set(self.mac_buf))==1
    def get_sn(self):  return self.sn_buf[-1]  if self.sn_buf  else None
    def get_mac(self): return self.mac_buf[-1] if self.mac_buf else None
    def reset(self):
        self.sn_buf.clear(); self.mac_buf.clear()
        self.sn_t0 = None; self.mac_t0 = None

stb = Stabilizer(STABLE_HITS, STABLE_WINDOW_SEC)

# ============== Estado compartilhado ==============
state_lock = threading.Lock()
shared = {"frame": None, "sn": "--", "mac": "--", "status": "Iniciando..."}

def set_status(msg):
    with state_lock:
        shared["status"] = msg
    print(msg)

# ============== Thread da câmera ==============
def camera_worker():
    global last_save_ts
    # troque para cv2.CAP_MSMF se sua câmera preferir MSMF
    cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)
    if not cap.isOpened():
        set_status("❌ Não foi possível abrir a câmera (idx=0)")
        return
    set_status("📷 Câmera ativa")

    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:
        pass

    while not stop_event.is_set():
        ok, frame = cap.read()
        if not ok:
            time.sleep(0.02)
            continue

        found_texts = []
        for rot in (0, 1):  # 0° e 90°
            src = frame if rot == 0 else cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
            try:
                codes = decode(src, symbols=ALLOWED_SYMBOLS)
            except Exception as e:
                set_status(f"pyzbar: {e}")
                codes = []
            if codes:
                for bc in codes:
                    txt = bc.data.decode("utf-8", errors="ignore").strip()
                    found_texts.append(txt)
                break

        sn_found = None; mac_found = None
        for txt in found_texts:
            kind, val = classify_payload(txt)
            if kind == "S/N": sn_found = val
            if kind == "MAC": mac_found = val

        if sn_found: stb.push("S/N", sn_found)
        if mac_found: stb.push("MAC", mac_found)

        with state_lock:
            shared["sn"]  = stb.get_sn()  or "--"
            shared["mac"] = stb.get_mac() or "--"
            shared["frame"] = frame

        now = time.time()
        if stb.stable_sn() and stb.stable_mac() and (now - last_save_ts) > COOLDOWN_SEC:
            salvar_produto(stb.get_sn(), stb.get_mac())
            last_save_ts = now
            stb.reset()

        time.sleep(0.01)

    cap.release()
    set_status("🛑 Câmera finalizada")

threading.Thread(target=camera_worker, daemon=True).start()

def cleanup():
    stop_event.set()
    try: cv2.destroyAllWindows()
    except: pass
    try: conn.close()
    except: pass
atexit.register(cleanup)

# ============== Rotas Flask ==============
@app.route("/")
def index():
    return render_template("index.html")

def mjpeg_gen():
    while not stop_event.is_set():
        with state_lock:
            frame = shared["frame"]
        if frame is None:
            time.sleep(0.05)
            continue
        ok, jpeg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if not ok:
            time.sleep(0.02)
            continue
        yield (b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg.tobytes() + b"\r\n")

@app.route("/video")
def video():
    return Response(mjpeg_gen(), mimetype="multipart/x-mixed-replace; boundary=frame")

@app.route("/api/status")
def api_status():
    with state_lock:
        return jsonify({"sn": shared["sn"], "mac": shared["mac"], "status": shared["status"]})

@app.route("/api/last")
def api_last():
    return jsonify(ultimos_registros(10))

@app.post("/api/delete_last")
def api_delete_last():
    deleted, last_id = apagar_ultimo()
    if deleted:
        return jsonify(ok=True, last_id=last_id)
    return jsonify(ok=False, msg="Banco já está vazio.")

@app.post("/api/delete_all")
def api_delete_all():
    apagar_todos()
    return jsonify(ok=True)

# -------- Limpar SOMENTE a leitura atual (buffers + HUD) --------
def limpar_leitura_atual():
    stb.reset()
    with state_lock:
        shared["sn"] = "--"
        shared["mac"] = "--"
    set_status("♻️ Leitura atual limpa")

# Reaproveitando o endpoint /limpar_banco para limpar só a leitura atual
@app.post("/limpar_banco")
def limpar_banco():
    limpar_leitura_atual()
    return jsonify(ok=True, msg="Leitura atual limpa")

# -------- Exportar Excel --------
@app.get("/export")
def export_excel():
    rows = cur.execute("SELECT id, sn, mac FROM produtos ORDER BY id ASC").fetchall()
    wb = Workbook()
    ws = wb.active
    ws.title = "Produtos"
    ws.append(["ID", "S/N", "MAC"])
    for r in rows:
        ws.append(list(r))
    bio = BytesIO()
    wb.save(bio)
    bio.seek(0)
    ts = time.strftime("%Y%m%d_%H%M%S")
    filename = f"produtos_{ts}.xlsx"
    return Response(
        bio.getvalue(),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )

# -------- Encerrar servidor (botão Encerrar) --------
@app.post("/shutdown")
def shutdown():
    stop_event.set()
    func = request.environ.get("werkzeug.server.shutdown")
    def killer():
        time.sleep(0.6)
        if func:
            func()
        else:
            os._exit(0)
    threading.Thread(target=killer, daemon=True).start()
    return "🔻 Encerrando o servidor…"

def _open_browser():
    try:
        webbrowser.open_new("http://127.0.0.1:5000/")
    except:
        pass

def open_when_ready(url="http://127.0.0.1:5000/", host="127.0.0.1", port=5000, timeout=30):
    def worker():
        print("[open_when_ready] aguardando servidor...")
        t0 = time.time()
        while time.time() - t0 < timeout:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(0.5)
                try:
                    s.connect((host, port))
                    print("[open_when_ready] porta aberta, abrindo navegador...")
                    break
                except OSError:
                    time.sleep(0.4)

        # 1) Edge via protocolo microsoft-edge:
        try:
            subprocess.Popen('cmd /c start "" "microsoft-edge:' + url + '"', shell=True)
            print("[open_when_ready] tentou via microsoft-edge: OK")
            return
        except Exception as e:
            print("[open_when_ready] edge protocol falhou:", e)

        # 2) os.startfile (Windows)
        try:
            os.startfile(url)
            print("[open_when_ready] os.startfile OK")
            return
        except Exception as e:
            print("[open_when_ready] os.startfile falhou:", e)

        # 3) webbrowser (padrão do sistema)
        try:
            webbrowser.open_new(url)
            print("[open_when_ready] webbrowser.open_new OK")
            return
        except Exception as e:
            print("[open_when_ready] webbrowser falhou:", e)

        # 4) 'start' genérico
        try:
            subprocess.Popen(f'cmd /c start "" "{url}"', shell=True)
            print("[open_when_ready] cmd start OK")
        except Exception as e:
            print("[open_when_ready] cmd start falhou:", e)

    threading.Thread(target=worker, daemon=True).start()


if __name__ == "__main__":
    # importante: usar 127.0.0.1 aqui para combinar com a URL acima
    open_when_ready(url="http://127.0.0.1:5000/", host="127.0.0.1", port=5000, timeout=30)
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
