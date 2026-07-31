# Codigo.py — Leitor SOMENTE de código de barras 1D (S/N + MAC) com salvamento em SQLite
import cv2, sqlite3, time, re, atexit
from collections import deque
from pyzbar.pyzbar import decode, ZBarSymbol

# ===================== Configs e simbologias =====================
CAM_INDEX = 1  # (não será usado pela função robusta; pode deixar)
FALLBACKS = [
    {"mjpg": True,  "w": 1280, "h": 720, "fps": 30},   # nítido p/ barras
    {"mjpg": False, "w": 1280, "h": 720, "fps": 30},
    {"mjpg": True,  "w": 640,  "h": 480, "fps": 15},
    {"mjpg": False, "w": 640,  "h": 480, "fps": 15},
]

# Tentaremos por backend e por índice
BACKENDS = [
    ("DSHOW", cv2.CAP_DSHOW),
    ("MSMF",  cv2.CAP_MSMF),
    ("ANY",   cv2.CAP_ANY),
]
INDEXES = [0, 1, 2]

def get_allowed_symbols_1d():
    names = ["CODE128","CODE39","CODE93","EAN13","EAN8","UPCA","UPCE","I25","ITF","CODABAR"]
    syms = [getattr(ZBarSymbol, n) for n in names if hasattr(ZBarSymbol, n)]
    try: print("ℹ️ 1D habilitados:", [s.name for s in syms])
    except: pass
    return syms

ALLOWED_SYMBOLS = get_allowed_symbols_1d()

# ===================== Regras S/N & MAC =====================
SN_LEN = 13
REGEX_MAC_12HEX = re.compile(r"^[0-9A-F]{12}$", re.IGNORECASE)

def classify_payload(txt: str):
    """
    Só aceita:
      - MAC: 12 hex (com ou sem ':' / '-'), normaliza para XX:XX:XX:XX:XX:XX
      - S/N: 13 alfanuméricos
    """
    raw = txt.strip()
    up  = raw.upper().replace(":", "").replace("-", "")

    # MAC (12 hex)
    if REGEX_MAC_12HEX.fullmatch(up):
        mac = ":".join([up[i:i+2] for i in range(0, 12, 2)])
        return "MAC", mac

    # S/N (13 alfanum)
    if len(up) == SN_LEN and up.isalnum():
        return "S/N", up

    return None, None

# ===================== Banco de dados =====================
conn = sqlite3.connect("produtos.db")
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
        print(f"💾 Produto salvo: S/N={sn} | MAC={mac}")
    except sqlite3.IntegrityError:
        print("⚠️ Produto já existe no banco!")

# ===================== Abertura robusta da câmera =====================
def abrir_camera_backend(idx, cfg, backend_name, backend_flag):
    """
    Tenta abrir a câmera com um backend específico (DSHOW/MSMF/ANY)
    e com a configuração solicitada.
    """
    cap = cv2.VideoCapture(idx, backend_flag)
    if not cap.isOpened():
        return None

    # FourCC: MJPG ou “desligado”
    if cfg["mjpg"]:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    else:
        cap.set(cv2.CAP_PROP_FOURCC, 0)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH,  cfg["w"])
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, cfg["h"])
    cap.set(cv2.CAP_PROP_FPS,          cfg["fps"])
    if hasattr(cv2, "CAP_PROP_BUFFERSIZE"):
     cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)


    # “aquecimento”: ler alguns frames
    ok = False
    for _ in range(12):
        ok, _ = cap.read()
        if ok: break
        time.sleep(0.03)

    if not ok:
        cap.release()
        return None

    return cap

def abrir_camera_robusto(fallbacks, tentativas=2):
    """
    Tenta abrir em múltiplos backends (DSHOW, MSMF, ANY),
    múltiplos índices (0,1,2) e múltiplas configs (FALLBACKS).
    """
    for _ in range(tentativas):
        for backend_name, backend_flag in BACKENDS:
            for idx in INDEXES:
                for cfg in fallbacks:
                    cap_try = abrir_camera_backend(idx, cfg, backend_name, backend_flag)
                    if cap_try is not None:
                        print(f"✅ Câmera aberta: idx={idx} {cfg['w']}x{cfg['h']}@{cfg['fps']} MJPG={cfg['mjpg']} backend={backend_name}")
                        return cap_try, {"idx": idx, "backend": backend_name, **cfg}
        print("⏳ aguardando liberação...")
        time.sleep(1.0)
    return None, None

cap = None
def fechar_camera():
    global cap
    try:
        if cap is not None:
            cap.release()
            cap = None
    except: pass
    try:
        cv2.destroyAllWindows()
    except: pass
    time.sleep(0.4)
atexit.register(fechar_camera)

# ===================== Estabilização =====================
STABLE_HITS = 2           # precisa ler 2x iguais
STABLE_WINDOW_SEC = 1.5   # dentro desta janela
COOLDOWN_SEC = 0.8        # intervalo mínimo entre salvamentos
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

# ===================== Loop principal =====================
cap, cfg = abrir_camera_robusto(FALLBACKS, tentativas=3)  # <-- sem CAM_INDEX
if cap is None:
    print("❌ Não foi possível abrir a câmera."); fechar_camera(); conn.close(); raise SystemExit

print("📷 Lendo APENAS códigos de barras 1D (S/N=13, MAC=12 hex). Tecle 'q' para sair.")
frames = 0; falhas = 0

while True:
    ok, frame = cap.read()
    if not ok:
        falhas += 1
        if falhas >= 60:
            print("♻️ Reabrindo câmera…"); fechar_camera()
            cap, cfg = abrir_camera_robusto(FALLBACKS, tentativas=3)  # <-- sem CAM_INDEX
            if cap is None:
                print("❌ Reabertura falhou."); break
            falhas = 0
        continue
    falhas = 0; frames += 1

    # Tenta decodificar (0° ou 90°)
    found = []
    for rot in (0, 1):
        src = frame if rot==0 else cv2.rotate(frame, cv2.ROTATE_90_CLOCKWISE)
        try:
            codes = decode(src, symbols=ALLOWED_SYMBOLS)
        except Exception as e:
            print(f"⚠️ pyzbar: {e}"); codes=[]
        if codes:
            for bc in codes:
                txt = bc.data.decode("utf-8", errors="ignore").strip()
                found.append((bc, txt, rot))
            break  # já achou; não precisa tentar outras rotações

    show = frame.copy()
    sn_found = None; mac_found = None

    for bc, txt, rot_used in found:
        # desenhar rótulo (o box pode não casar se leitura for com rotação)
        x,y,w,h = bc.rect
        if rot_used == 0:
            cv2.rectangle(show, (x,y), (x+w,y+h), (0,200,0), 2)
            cv2.putText(show, txt[:40], (x, max(20,y-8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,200,0), 2)
        else:
            cv2.putText(show, txt[:40], (10,24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0,255,0), 2)

        kind, val = classify_payload(txt)
        if kind == "S/N": sn_found = val
        if kind == "MAC": mac_found = val

    if sn_found:  stb.push("S/N", sn_found)
    if mac_found: stb.push("MAC", mac_found)

    hud = f"S/N:{stb.get_sn() or '--'} | MAC:{stb.get_mac() or '--'}"
    cv2.putText(show, hud, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (60,200,60), 2)
    cv2.imshow("Leitor 1D (S/N + MAC)", show)

    now = time.time()
    if stb.stable_sn() and stb.stable_mac() and (now - last_save_ts) > COOLDOWN_SEC:
        sn_ok, mac_ok = stb.get_sn(), stb.get_mac()
        salvar_produto(sn_ok, mac_ok)
        last_save_ts = now
        stb.reset()

    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

fechar_camera()
conn.close()
