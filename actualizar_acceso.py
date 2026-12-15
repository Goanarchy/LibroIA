"""Guarda la URL pública del túnel y genera el QR de acceso móvil.

La usa `iniciar.bat` después de levantar cloudflared. Las URLs quick de
Cloudflare cambian en cada reinicio: este archivo evita tener que buscarla
a mano en la ventana del túnel.
"""
import re
import sys
from pathlib import Path

import qrcode

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "tunnel.log"
TXT = ROOT / "ACCESO-MOVIL.txt"
QR = ROOT / "acceso-movil-qr.png"
README = ROOT / "README.md"
PATTERN = r"https://[a-z0-9-]+\.trycloudflare\.com"


def main() -> int:
    if not LOG.exists():
        print("No hay tunnel.log: el túnel debe iniciarse con --logfile.")
        return 1
    urls = re.findall(PATTERN, LOG.read_text(encoding="utf-8", errors="ignore"))
    if not urls:
        print("El túnel todavía no publicó su URL; espera unos segundos y vuelve a ejecutar.")
        return 2
    # El log se conserva entre reinicios: manda la URL más reciente, no la primera.
    url = urls[-1].rstrip("/")

    TXT.write_text(url + "\n", encoding="utf-8")
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=4)
    qr.add_data(url)
    qr.make(fit=True)
    qr.make_image(fill_color="#2B1B12", back_color="#FFFDF8").save(QR)

    readme = README.read_text(encoding="utf-8")
    readme, changes = re.subn(
        r"(?m)^\*\*" + PATTERN + r"\*\*$", f"**{url}**", readme
    )
    if changes:
        README.write_text(readme, encoding="utf-8")

    print(f"URL móvil: {url}")
    print(f"QR: {QR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
