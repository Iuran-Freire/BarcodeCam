# diag_cam.py — varre combinações que costumam funcionar
import cv2, time
indices = [0,1,2,3,4]
backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF]  # DSHOW primeiro
resos = [(640,480),(1280,720)]
try_mjpg = [False, True]

def try_open(idx, backend, w, h, mjpg):
    cap = cv2.VideoCapture(idx, backend)
    if not cap.isOpened():
        cap.release()
        return False
    if mjpg:
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*'MJPG'))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
    cap.set(cv2.CAP_PROP_FPS, 30)
    ok, frame = cap.read()
    if not ok:
        time.sleep(0.05)
        ok, frame = cap.read()
    name = f"idx={idx} {'DSHOW' if backend==cv2.CAP_DSHOW else 'MSMF'} {w}x{h} MJPG={mjpg}"
    if ok:
        print("✅", name)
        cv2.imshow(name, frame); cv2.waitKey(500); cv2.destroyAllWindows()
        cap.release()
        return True
    else:
        print("— falhou", name)
    cap.release()
    return False

found = False
for i in indices:
    for b in backends:
        for (w,h) in resos:
            for mj in try_mjpg:
                if try_open(i, b, w, h, mj):
                    found = True
    print(f"-- fim índice {i} --")
if not found:
    print("❌ Nada abriu. Feche apps, troque USB/cabo, reinstale driver.")
