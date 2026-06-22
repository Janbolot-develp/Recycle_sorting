"""
╔══════════════════════════════════════════════════════════════════╗
║         RECYCLE SORTING — Computer Vision Project                ║
║         Python Backend · Flask · ngrok · Auto QR                 ║
╚══════════════════════════════════════════════════════════════════╝

File layout:
  app.py            ← THIS FILE — Flask server + ngrok + QR
  cv_classifier.py  ← Classification logic (Python side)
  templates/        ← HTML frontend
  static/           ← CSS, generated QR image

Usage:
  python app.py          (auto-installs deps, starts ngrok, opens browser)
  python app.py --no-ngrok   (local only, no tunnel)
"""

import os
import sys
import time
import json
import socket
import threading
import subprocess
import webbrowser
import argparse

# ── Auto-install dependencies ─────────────────────────────────────
def pip_install(*pkgs):
    subprocess.run(
        [sys.executable, "-m", "pip", "install", *pkgs, "--quiet"],
        check=False
    )

try:
    from flask import Flask, render_template, jsonify, request, send_from_directory
except ImportError:
    print("[*] Installing Flask…")
    pip_install("flask")
    from flask import Flask, render_template, jsonify, request, send_from_directory

try:
    import qrcode
    from PIL import Image
except ImportError:
    print("[*] Installing qrcode + Pillow…")
    pip_install("qrcode[pil]", "pillow")
    import qrcode
    from PIL import Image

try:
    import requests as req_lib
except ImportError:
    print("[*] Installing requests…")
    pip_install("requests")
    import requests as req_lib


# ════════════════════════════════════════════════════════════════════
#  CONFIGURATION
# ════════════════════════════════════════════════════════════════════

PORT      = 5050
HOST      = "0.0.0.0"
QR_PATH   = os.path.join("static", "qr.png")

# Classification rules — mirrors cv_classifier.py
RECYCLE_RULES = {
    "plastic": {
        "label": "Plastic",   "bin": "Blue Bin",    "color": "#2979ff",
        "emoji": "🔵",
        "voice": "This is plastic! Throw it in the BLUE bin.",
        "objects": ["bottle","water bottle","cup","wine glass","vase","container"]
    },
    "metal": {
        "label": "Metal",     "bin": "Grey Bin",    "color": "#90a4ae",
        "emoji": "⚫",
        "voice": "This is metal! Throw it in the GREY bin.",
        "objects": ["scissors","fork","spoon","knife","tin can","can","aluminum can","wrench","key"]
    },
    "ewaste": {
        "label": "E-Waste",   "bin": "Orange Bin",  "color": "#ff6d00",
        "emoji": "🟠",
        "voice": "This is electronic waste! Throw it in the ORANGE bin.",
        "objects": [
            "cell phone","mobile phone","smartphone","laptop","keyboard","mouse",
            "remote","tv","television","monitor","microwave","oven","toaster",
            "hair drier","hair dryer","clock","refrigerator","fridge","blender","tablet"
        ]
    },
    "paper": {
        "label": "Paper",     "bin": "Yellow Bin",  "color": "#ffca28",
        "emoji": "🟡",
        "voice": "This is paper! Throw it in the YELLOW bin.",
        "objects": ["book","paper bag","magazine","newspaper","envelope","cardboard","notebook"]
    },
    "general": {
        "label": "General Waste", "bin": "Green Bin", "color": "#78909c",
        "emoji": "🟢",
        "voice": "This is general waste! Throw it in the GREEN bin.",
        "objects": ["teddy bear","sports ball","ball","chair","couch","sofa",
                    "umbrella","handbag","backpack","suitcase","shoe","hat"]
    }
}

EXCLUDED_OBJECTS = [
    "person","people","man","woman","child","boy","girl","face","hand",
    "cat","dog","bird","horse","sheep","cow","elephant","bear","zebra","giraffe"
]

# Shared runtime state
state = {"ngrok_url": None, "local_url": None, "qr_ready": False}


# ════════════════════════════════════════════════════════════════════
#  FLASK APP
# ════════════════════════════════════════════════════════════════════

app = Flask(__name__, template_folder="templates", static_folder="static")


@app.route("/")
def index():
    return render_template(
        "index.html",
        ngrok_url=state["ngrok_url"],
        local_url=state["local_url"]
    )


@app.route("/api/rules")
def api_rules():
    """Return classification rules as JSON — shown in code during presentation."""
    return jsonify({
        "version":    "2.0",
        "categories": RECYCLE_RULES,
        "excluded":   EXCLUDED_OBJECTS
    })


@app.route("/api/classify")
def api_classify():
    """
    Classify a label server-side.
    GET /api/classify?label=bottle&confidence=0.92
    """
    label = request.args.get("label", "").lower().strip()
    try:
        confidence = float(request.args.get("confidence", 1.0))
    except ValueError:
        confidence = 1.0

    if label in [e.lower() for e in EXCLUDED_OBJECTS]:
        return jsonify({"category": None, "excluded": True, "reason": "living being"})

    for cat_key, cat in RECYCLE_RULES.items():
        if label in cat["objects"]:
            return jsonify({
                "category": cat_key, "excluded": False,
                "label": cat["label"], "bin": cat["bin"],
                "color": cat["color"], "emoji": cat["emoji"],
                "voice": cat["voice"]
            })

    g = RECYCLE_RULES["general"]
    return jsonify({
        "category": "general", "excluded": False,
        "label": g["label"], "bin": g["bin"],
        "color": g["color"], "emoji": g["emoji"],
        "voice": g["voice"]
    })


@app.route("/api/status")
def api_status():
    return jsonify({
        "status":    "running",
        "ngrok_url": state["ngrok_url"],
        "local_url": state["local_url"],
        "qr_ready":  state["qr_ready"],
        "port":      PORT
    })


@app.route("/qr")
def qr_page():
    """Full-screen QR page — show this on projector during presentation."""
    return render_template(
        "qr.html",
        ngrok_url=state["ngrok_url"],
        local_url=state["local_url"]
    )


# ════════════════════════════════════════════════════════════════════
#  QR CODE GENERATOR
# ════════════════════════════════════════════════════════════════════

def generate_qr(url: str):
    """Generate QR code PNG and save to static/qr.png"""
    os.makedirs("static", exist_ok=True)
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=3
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#060a0f", back_color="white")
    img.save(QR_PATH)
    state["qr_ready"] = True
    print(f"[QR] Generated → {QR_PATH}")
    print(f"[QR] URL embedded: {url}")


# ════════════════════════════════════════════════════════════════════
#  NGROK LAUNCHER
# ════════════════════════════════════════════════════════════════════

def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def kill_ngrok():
    """Kill any existing ngrok processes."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/IM", "ngrok.exe"],
                       capture_output=True, check=False)
    else:
        subprocess.run(["pkill", "-f", "ngrok"], capture_output=True, check=False)
    time.sleep(1.5)


def start_ngrok(port: int) -> str | None:
    """
    Launch ngrok tunnel and return the public HTTPS URL.
    Polls the ngrok local API (localhost:4040) until tunnel is ready.
    """
    kill_ngrok()

    print("[ngrok] Starting tunnel…")
    proc = subprocess.Popen(
        ["ngrok", "http", str(port), "--log=stdout"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    # Wait up to 12 seconds for ngrok to be ready
    for i in range(24):
        time.sleep(0.5)
        try:
            resp = req_lib.get("http://localhost:4040/api/tunnels", timeout=1)
            if resp.status_code == 200:
                data = resp.json()
                for tunnel in data.get("tunnels", []):
                    if tunnel.get("proto") == "https":
                        url = tunnel["public_url"]
                        print(f"[ngrok] ✅  Active tunnel: {url}")
                        return url
        except Exception:
            pass

    print("[ngrok] ⚠  Tunnel not ready after 12s. Running local only.")
    return None


# ════════════════════════════════════════════════════════════════════
#  STARTUP SEQUENCE (runs in background thread)
# ════════════════════════════════════════════════════════════════════

def startup(use_ngrok: bool):
    time.sleep(1.2)  # let Flask start first

    local_ip  = get_local_ip()
    local_url = f"http://{local_ip}:{PORT}"
    state["local_url"] = local_url

    public_url = None
    if use_ngrok:
        public_url = start_ngrok(PORT)
        state["ngrok_url"] = public_url

    # QR uses HTTPS ngrok URL so phones can access camera
    qr_url = public_url if public_url else local_url
    generate_qr(qr_url)

    # ── Print banner ─────────────────────────────────────────────
    w = 64
    sep = "─" * w
    print()
    print("╔" + sep + "╗")
    print("║" + " RECYCLE SORTING — CV Project is LIVE".center(w) + "║")
    print("╠" + sep + "╣")
    print("║" + f"  💻  Local   : {local_url}".ljust(w) + "║")
    if public_url:
        print("║" + f"  🌐  Public  : {public_url}".ljust(w) + "║")
        print("║" + f"  📱  QR Page : {public_url}/qr  ← show on projector".ljust(w) + "║")
    else:
        print("║" + "  ⚠   ngrok not available — local only (camera won't work on phones)".ljust(w) + "║")
    print("╠" + sep + "╣")
    print("║" + "  ✅  person/animals are FILTERED OUT (never classified as waste)".ljust(w) + "║")
    print("║" + "  🔵  Plastic → Blue   ⚫  Metal → Grey   🟠  E-Waste → Orange".ljust(w) + "║")
    print("║" + "  🟡  Paper → Yellow   🟢  General → Green".ljust(w) + "║")
    print("╠" + sep + "╣")
    print("║" + "  Press Ctrl+C to stop".ljust(w) + "║")
    print("╚" + sep + "╝")
    print()

    # Open browser
    webbrowser.open(f"http://localhost:{PORT}")


# ════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RecycleAI CV Server")
    parser.add_argument("--no-ngrok", action="store_true",
                        help="Disable ngrok tunnel (local only)")
    parser.add_argument("--port", type=int, default=PORT,
                        help=f"Port to run on (default: {PORT})")
    args = parser.parse_args()

    PORT = args.port

    print(f"\n[*] Starting RecycleAI server on port {PORT}…")

    use_ngrok = not args.no_ngrok

    t = threading.Thread(target=startup, args=(use_ngrok,), daemon=True)
    t.start()
    
    app.run(host=HOST, port=PORT, debug=False, use_reloader=False)