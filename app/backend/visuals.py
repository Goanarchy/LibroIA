"""Recursos visuales por capítulo: contexto del último audio + salida siempre disponible.

La IA generativa se usa cuando hay key y cupo; si no, se compone una pieza
editorial local con los datos reales dichos por el autor. Nunca se devuelve un
visual vacío: el autor pide una imagen, un gráfico o un dato y obtiene algo que
se inserta en el manuscrito y se exporta en PDF/EPUB.
"""
from __future__ import annotations

import hashlib
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from config import ASSET_DIR, PALETTES

KINDS = {
    "image": "Ilustración editorial",
    "chart": "Gráfico con tus datos",
    "data": "Dato destacado",
}

_STOP = {
    "de", "del", "la", "el", "los", "las", "un", "una", "que", "con", "por",
    "para", "en", "y", "o", "se", "su", "sus", "al", "como", "más", "pero",
    "cuando", "donde", "porque", "esto", "eso", "muy", "todo", "todos",
}


def _font(size: int, bold: bool = False):
    names = ("arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf") if bold else (
        "arial.ttf", "seguisym.ttf", "DejaVuSans.ttf",
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _hex(value: str, fallback: str) -> tuple[int, int, int]:
    value = value or fallback
    try:
        h = value.lstrip("#")
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))
    except (ValueError, IndexError):
        return (90, 90, 110)


def extract_data(text: str) -> list[dict]:
    """Extrae números con contexto para que el gráfico use datos reales del audio."""
    out = []
    for m in re.finditer(r"(\d+(?:[.,]\d+)?\s*%?|\b(?:uno|dos|tres|cuatro|cinco|diez|cien)\b)", text, re.I):
        token = m.group(1).strip()
        start = max(0, m.start() - 46)
        end = min(len(text), m.end() + 36)
        label = re.sub(r"\s+", " ", text[start:end]).strip(" ,.;:-")
        if not label:
            label = token
        value = re.sub(r"[^\d.,]", "", token).replace(",", ".")
        try:
            number = float(value)
        except ValueError:
            number = {"uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "diez": 10, "cien": 100}.get(token.lower(), 0)
        if number <= 0:
            continue
        out.append({"label": label[:70], "number": number, "suffix": "%" if "%" in token else ""})
    # Deja los datos más informativos y distintos.
    seen, unique = set(), []
    for item in sorted(out, key=lambda d: d["number"], reverse=True):
        key = (item["number"], item["suffix"])
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique[:5]


def build_prompt(context: str, instruction: str, kind: str, *, title: str = "",
                 chapter: str = "") -> str:
    """Prompt para el proveedor de imagen. El contexto manda; la instrucción matiza."""
    core = " ".join(context.split())[:900] or "Una idea central del libro del autor"
    ask = " ".join(instruction.split())[:240] or KINDS.get(kind, "ilustración")
    guidance = {
        "image": "Editorial book illustration, conceptual metaphor, warm light, refined composition, no text, no letters, no watermarks",
        "chart": "Minimal editorial infographic of the author's data, abstract bars and shapes, no text, no letters, no numbers",
        "data": "Elegant editorial data card layout, generous negative space, abstract accents, no text, no letters",
    }.get(kind, "Editorial illustration, no text")
    return (
        f"Libro: {title or 'un libro personal'}. Capítulo: {chapter or 'sin título'}. "
        f"Lo que acaba de decir el autor: «{core}». "
        f"El autor pide: «{ask}». {guidance}. Apto para interior de libro impreso, alta resolución."
    )


def _composition(seed: str, colors: dict, size=(1200, 900)) -> Image.Image:
    """Ilustración abstracta determinista: misma respuesta, mismo visual."""
    rnd = hashlib.sha256(seed.encode("utf-8")).digest()
    bg = colors["surface"]
    im = Image.new("RGB", size, bg)
    d = ImageDraw.Draw(im)
    w, h = size
    palette = [colors["primary"], colors["accent"], colors["stage"], colors["ink"], colors["surfaceAlt"]]
    for i in range(9):
        v = rnd[i % len(rnd)] / 255
        x = int((v * 0.7 + 0.05) * w)
        y = int((rnd[(i + 3) % len(rnd)] / 255 * 0.7 + 0.05) * h)
        r = int((0.09 + (rnd[(i + 7) % len(rnd)] / 255) * 0.20) * min(w, h))
        c = _hex(palette[i % len(palette)], "#A4643C")
        shape = Image.new("RGBA", size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shape)
        if i % 3 == 0:
            sd.ellipse((x - r, y - r, x + r, y + r), fill=c + (70,))
        elif i % 3 == 1:
            sd.rounded_rectangle((x - r, y - r // 2, x + r, y + r // 2), radius=r // 4, fill=c + (55,))
        else:
            sd.polygon([(x, y - r), (x + r, y + r), (x - r, y + r)], fill=c + (60,))
        shape = shape.filter(ImageFilter.GaussianBlur(r // 9))
        im = Image.alpha_composite(im.convert("RGBA"), shape).convert("RGB")
        d = ImageDraw.Draw(im)
    d.line((w * 0.08, h * 0.88, w * 0.92, h * 0.88), fill=_hex(colors["accent"], "#2F6F6A"), width=5)
    return im


def _colors(palette: str) -> dict:
    p = dict(PALETTES.get(palette) or PALETTES["editorial"])
    return {
        "surface": p.get("surfaceAlt") or p.get("surface") or "#F1E8DA",
        "surfaceAlt": p.get("surface") or "#FFFDF8",
        "primary": p.get("primary") or "#A4643C",
        "accent": p.get("accent") or "#2F6F6A",
        "ink": p.get("ink") or "#25201C",
        "stage": (p.get("stages") or ["#B8863B"])[2 % max(1, len(p.get("stages") or ["x"]))],
    }


def local_visual(context: str, instruction: str, kind: str, *, palette: str = "editorial",
                 title: str = "") -> dict:
    """Genera PNG locallegible. Siempre devuelve bytes."""
    colors = _colors(palette)
    w, h = 1200, 900
    im = _composition(f"{context[:400]}|{instruction}|{kind}", colors, (w, h))
    d = ImageDraw.Draw(im)
    ink = _hex(colors["ink"], "#25201C")
    primary = _hex(colors["primary"], "#A4643C")
    accent = _hex(colors["accent"], "#2F6F6A")
    if kind == "chart":
        data = extract_data(context)
        if data:
            vals = [d["number"] for d in data]
            top = max(vals) or 1
            d.rounded_rectangle((80, 70, w - 80, h - 70), radius=28,
                                fill=_hex(colors["surfaceAlt"], "#FFFDF8") + (235,))
            d.text((120, 110), "Tus datos, en perspectiva", font=_font(46, True), fill=ink)
            bar_w = (w - 320) / len(vals)
            for i, item in enumerate(data):
                x = 140 + i * bar_w
                bh = int((item["number"] / top) * 420)
                y2 = h - 190
                d.rounded_rectangle((x, y2 - bh, x + bar_w * 0.62, y2), radius=12,
                                    fill=accent if i % 2 else primary)
                label = item["label"]
                while len(label) > 22:
                    label = label[:-1]
                d.text((x, y2 + 18), label, font=_font(21), fill=ink)
                d.text((x, y2 - bh - 44), f"{int(item['number'])}{item['suffix']}",
                       font=_font(30, True), fill=primary)
    elif kind == "data":
        data = extract_data(context)
        big = data[0] if data else None
        d.rounded_rectangle((90, 90, w - 90, h - 90), radius=30,
                            fill=_hex(colors["surfaceAlt"], "#FFFDF8") + (240,))
        d.text((150, 180), "El dato que importa", font=_font(40, True), fill=ink)
        figure = (f"{int(big['number'])}{big['suffix']}" if big else "—")
        d.text((150, 300), figure, font=_font(180, True), fill=primary)
        label = big["label"] if big else (context[:110] or title)
        words, line = [], ""
        for word in label.split():
            if len(line) + len(word) > 34:
                words.append(line)
                line = word
            else:
                line = (line + " " + word).strip()
        if line:
            words.append(line)
        for i, ln in enumerate(words[:4]):
            d.text((155, 570 + i * 48), ln, font=_font(34), fill=ink)
        d.line((150, 520, w - 150, 520), fill=accent, width=6)
    else:
        # Ilustración: una sola línea de título para que no parezca una imagen vacía.
        d.rounded_rectangle((80, h - 210, 660, h - 80), radius=22,
                            fill=_hex(colors["surfaceAlt"], "#FFFDF8") + (225,))
        short = " ".join((instruction or title or "Ilustración del capítulo").split())[:48]
        d.text((110, h - 178), short, font=_font(28, True), fill=ink)
    out = ASSET_DIR / f"visual_{kind}_{hashlib.sha1((context + instruction + kind).encode()).hexdigest()[:14]}.png"
    im.save(out, "PNG")
    return {"bytes": out.read_bytes(), "path": out, "mime": "image/png",
            "provider": "local", "model": "local"}


def save_ai_image(image_bytes: bytes, kind: str, seed: str) -> Path:
    path = ASSET_DIR / f"visual_{kind}_{hashlib.sha1(seed.encode()).hexdigest()[:14]}.jpg"
    path.write_bytes(image_bytes)
    return path
