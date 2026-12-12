"""Generate a standalone shareable HTML page + QR code for your deployed FuelWise AI URL.

Usage:
    python docs/generate_qr.py https://fuelwise-ai-web.netlify.app
"""

from __future__ import annotations

import sys
from pathlib import Path


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python docs/generate_qr.py <PUBLIC_HTTPS_URL>")
        sys.exit(1)

    target_url = sys.argv[1].strip()
    if not target_url.startswith("https://"):
        print("Warning: For sharing with faculty on phones, use a public https:// URL.")

    out_path = Path(__file__).resolve().parent / "share_demo_qr.html"
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>FuelWise AI — Faculty Demo QR</title>
  <style>
    body {{
      background: #071222;
      color: #F8FAFC;
      font-family: system-ui, -apple-system, sans-serif;
      display: flex;
      min-height: 100vh;
      align-items: center;
      justify-content: center;
      margin: 0;
    }}
    .card {{
      background: #132948;
      border: 1px solid #00D084;
      border-radius: 20px;
      padding: 32px;
      text-align: center;
      max-width: 420px;
    }}
    h1 {{ margin: 0 0 8px; font-size: 24px; }}
    p {{ color: #94A3B8; font-size: 13px; }}
    .qr-box {{ background: #FFFFFF; padding: 16px; border-radius: 14px; display: inline-block; margin: 18px 0; }}
    a {{ color: #00D084; word-break: break-all; font-weight: 700; }}
  </style>
  <script src="https://cdn.jsdelivr.net/npm/qrcode@1.5.4/build/qrcode.min.js"></script>
</head>
<body>
  <div class="card">
    <h1>FuelWise AI</h1>
    <p>Intelligent Fuel Prediction &amp; Smart Journey Optimization</p>
    <div class="qr-box"><canvas id="qr"></canvas></div>
    <p>Scan with any Android or iPhone camera, or open:</p>
    <a href="{target_url}">{target_url}</a>
  </div>
  <script>
    QRCode.toCanvas(document.getElementById('qr'), {target_url!r}, {{ width: 220, margin: 1 }});
  </script>
</body>
</html>
"""
    out_path.write_text(html, encoding="utf-8")
    print(f"Generated shareable QR demo card at: {out_path}")


if __name__ == "__main__":
    main()
