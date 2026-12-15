"""Herramienta de diseño y exportación: portada, PDF de imprenta, PDF interior y EPUB."""
from __future__ import annotations

import html
import io
import json
import math
import re
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import Image as RLImage
from reportlab.platypus import KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer
from ebooklib import epub

from config import (
    COVER_DIR, EXPORT_DIR, FONT_FAMILIES, PALETTES, PARAGRAPH_STYLES,
    TRIM_SIZES, normalize_format,
)

W, H = 1600, 2560

# Fuentes libres (OFL) para embeber en el PDF: KDP exige fuentes embebidas.
_FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
_FONT_FILES = [
    ("NotoSerif", "NotoSerif-Regular.ttf"),
    ("NotoSerif-Bold", "NotoSerif-Bold.ttf"),
    ("NotoSans", "NotoSans-Regular.ttf"),
    ("NotoSans-Bold", "NotoSans-Bold.ttf"),
]
_FONTS_READY = False


def _register_fonts() -> None:
    """Registra las fuentes TTF locales en ReportLab (embebidas como subconjunto)."""
    global _FONTS_READY
    if _FONTS_READY:
        return
    for name, fn in _FONT_FILES:
        p = _FONT_DIR / fn
        if not p.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont(name, str(p)))
        except Exception:
            pass
    _FONTS_READY = True


def _has_font(name: str) -> bool:
    try:
        pdfmetrics.getFont(name)
        return True
    except Exception:
        return False


def _family_for(spec: dict) -> dict:
    """Familia PDF con fuentes embebidas si están disponibles; si no, base-14."""
    _register_fonts()
    if spec.get("font_family") == "sans":
        if _has_font("NotoSans"):
            return {"pdf": "NotoSans", "bold": "NotoSans-Bold"}
        return FONT_FAMILIES["sans"]
    if _has_font("NotoSerif"):
        return {"pdf": "NotoSerif", "bold": "NotoSerif-Bold"}
    return FONT_FAMILIES["serif"]


def _meta(project: dict) -> dict:
    meta = project.get("meta") or {}
    if isinstance(meta, str):
        try:
            meta = json.loads(meta)
        except json.JSONDecodeError:
            meta = {}
    return meta if isinstance(meta, dict) else {}


def format_spec(project: dict) -> dict:
    """Especificación de impresión efectiva del proyecto (siempre válida)."""
    return normalize_format(_meta(project).get("format"))


def estimate_pages(project: dict, chapters: list[dict] | None = None) -> int:
    """Estima páginas finales para ajustar márgenes interiores y lomo según KDP."""
    spec = format_spec(project)
    trim = TRIM_SIZES[spec["trim"]]
    chapters = chapters or []
    words = sum(len(re.findall(r"\b[\wÁÉÍÓÚÜÑáéíóúüñ]+\b", str(ch.get("content", "")))) for ch in chapters)
    if not words:
        words = int(project.get("target_words") or _meta(project).get("target_words") or 30000)
    # 320 palabras/página en 6x9 a 11 pt; se escala por área, cuerpo e interlineado.
    per_page = 320 * (trim["w"] * trim["h"]) / (6 * 9)
    per_page *= (11 / spec["font_size"]) ** 1.6
    per_page *= {"compact": 0.92, "normal": 1.0, "ample": 1.10}[spec["paragraph_style"]]
    return max(24, min(828, round(words / max(80, per_page))))


def _kdp_inside_margin(pages: int) -> float:
    """Margen interior mínimo de KDP en pulgadas, según recuento de páginas."""
    for limit, margin in ((150, 0.375), (300, 0.5), (500, 0.625), (700, 0.75), (828, 0.875)):
        if pages <= limit:
            return margin
    return 0.875


def _font(size: int, bold: bool = False):
    candidates = [
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for c in candidates:
        try:
            return ImageFont.truetype(c, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _hex(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _wrap(draw, text: str, font, max_width: int) -> list[str]:
    words, lines, cur = (text or "").split(), [], ""
    for w in words:
        trial = f"{cur} {w}".strip()
        if draw.textbbox((0, 0), trial, font=font)[2] <= max_width:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _draw_text_block(draw, y, text, font, fill, width, page_w=None, align="center", line_gap=1.22):
    page_w = page_w or W
    lines = _wrap(draw, text, font, width)
    for line in lines:
        bbox = draw.textbbox((0, 0), line, font=font)
        tw = bbox[2] - bbox[0]
        x = (page_w - tw) // 2 if align == "center" else 120
        draw.text((x, y), line, font=font, fill=fill)
        y += int(font.size * line_gap)
    return y


def compose_cover(
    project: dict,
    *,
    palette: str = "cool",
    style: str = "minimal",
    subtitle_override: str = "",
    ai_image: bytes | None = None,
    out_name: str | None = None,
) -> Path:
    """Genera la portada con el ratio del tamaño de impresión elegido."""
    pal = PALETTES.get(palette, PALETTES["cool"])
    bg, ink, accent = _hex(pal["bg"]), _hex(pal["ink"]), _hex(pal["accent"])
    primary = _hex(pal["primary"])
    spec = format_spec(project)
    trim = TRIM_SIZES[spec["trim"]]
    page_h = H
    page_w = max(1200, round(page_h * trim["w"] / trim["h"]))

    if ai_image:
        img = Image.open(io.BytesIO(ai_image)).convert("RGB")
        ratio = max(page_w / img.width, page_h / img.height)
        img = img.resize((int(img.width * ratio) + 1, int(img.height * ratio) + 1), Image.LANCZOS)
        left, top = (img.width - page_w) // 2, (img.height - page_h) // 2
        img = img.crop((left, top, left + page_w, top + page_h))
        shade = Image.new("RGBA", (page_w, page_h), (0, 0, 0, 0))
        d = ImageDraw.Draw(shade)
        for y in range(page_h):
            a = int(205 * (1 - y / page_h) ** 1.5)
            d.line([(0, y), (page_w, y)], fill=(8, 10, 16, a))
        img = Image.alpha_composite(img.convert("RGBA"), shade).convert("RGB")
        band = Image.new("RGBA", (page_w, page_h), (0, 0, 0, 0))
        bd = ImageDraw.Draw(band)
        bd.rectangle((0, round(page_h * 0.10), page_w, round(page_h * 0.44)), fill=(6, 8, 14, 120))
        img = Image.alpha_composite(img.convert("RGBA"), band).convert("RGB")
    else:
        img = Image.new("RGB", (page_w, page_h), bg)
        d = ImageDraw.Draw(img)
        if style == "artistic":
            for y in range(page_h):
                t = y / page_h
                c = tuple(int(bg[i] * (1 - t) + primary[i] * t) for i in range(3))
                d.line([(0, y), (page_w, y)], fill=c, width=1)
            d.ellipse((page_w * 0.30, page_h * 0.52, page_w * 0.70, page_h * 0.86), fill=accent)
            d.polygon([(0, page_h * 0.78), (page_w * 0.5, page_h * 0.60), (page_w, page_h * 0.80), (page_w, page_h), (0, page_h)], fill=primary)
        elif style == "neon":
            for i in range(18):
                r = 180 + i * 70
                d.ellipse((page_w // 2 - r, int(page_h * 0.34) - r, page_w // 2 + r, int(page_h * 0.34) + r), outline=accent, width=4)
            d.rectangle((0, int(page_h * 0.72), page_w, page_h), fill=(14, 14, 22))
        elif style == "textured":
            for y in range(0, page_h, 7):
                c = tuple(min(255, max(0, v + int(8 * math.sin(y / 37)))) for v in bg)
                d.line([(0, y), (page_w, y)], fill=c, width=7)
            d.ellipse((-220, page_h - 900, 700, page_h + 100), fill=primary)
        elif style == "typographic":
            d.rectangle((0, 0, page_w, page_h), fill=bg)
            d.rectangle((110, 150, 300, 168), fill=accent)
        else:
            d.rectangle((0, 0, page_w, 220), fill=primary)
            d.rectangle((0, page_h - 220, page_w, page_h), fill=accent)
            d.ellipse((page_w - 420, 340, page_w + 180, 940), fill=accent)

    d = ImageDraw.Draw(img)
    title = (project.get("title") or "Sin título").strip()
    author = (project.get("author") or "Autor").strip()
    subtitle = subtitle_override or (project.get("subtitle") or "").strip()

    scale = page_w / W
    title_font = _font(round((118 if len(title) < 34 else 88) * scale), bold=True)
    sub_font = _font(round(46 * scale))
    author_font = _font(round(52 * scale), bold=True)
    small_font = _font(round(30 * scale))

    top = 340 if style != "typographic" else 300
    if ai_image:
        top = 260
    d.rectangle((120, top - 70, 340, top - 56), fill=accent if ai_image else primary)
    text_ink = (255, 255, 255) if ai_image or style == "neon" else ink
    sub_ink = (235, 238, 245) if ai_image or style == "neon" else tuple(int(v * 0.72) for v in ink)

    y = _draw_text_block(d, top, title, title_font, text_ink, page_w - 240, page_w=page_w)
    y += 46
    if subtitle:
        y = _draw_text_block(d, y, subtitle, sub_font, sub_ink, page_w - 260, page_w=page_w)
    y = page_h - round(250 * scale)
    _draw_text_block(d, y, author, author_font, text_ink, page_w - 240, page_w=page_w)

    pid = str(project.get("id", "cover"))[:8]
    path = COVER_DIR / (out_name or f"{pid}_{palette}_{style}.png")
    img.save(path, "PNG", optimize=True)
    return path


def make_print_cover_pdf(cover: Path, project: dict, pages: int | None = None, path: Path | None = None) -> Path:
    """Portada de paperback en el tamaño elegido: contraportada + lomo + portada con sangrado."""
    spec = format_spec(project)
    trim = TRIM_SIZES[spec["trim"]]
    trim_w, trim_h = trim["w"] * inch, trim["h"] * inch
    pages = pages if pages is not None else estimate_pages(project)
    bleed = 0.125 * inch
    spine = max(0.06 * inch, pages * 0.002252 * inch) if pages >= 79 else 0.0
    total_w = bleed * 2 + trim_w * 2 + spine
    total_h = trim_h + bleed * 2
    path = path or EXPORT_DIR / f"{project.get('id', 'book')}_cover_print.pdf"
    _register_fonts()
    cover_font = "NotoSans-Bold" if _has_font("NotoSans-Bold") else "Helvetica-Bold"
    cover_font_r = "NotoSans" if _has_font("NotoSans") else "Helvetica"
    c = pdfcanvas.Canvas(str(path), pagesize=(total_w, total_h))
    # Imagen de portada en CMYK: KDP imprime en CMYK; convertir evita el rechazo por RGB.
    cmyk_img = None
    try:
        with Image.open(cover) as raw:
            conv = raw.convert("CMYK")
            cmyk_img = io.BytesIO()
            conv.save(cmyk_img, "JPEG", quality=92)
            cmyk_img.seek(0)
    except Exception:
        cmyk_img = None
    if cmyk_img is not None:
        from reportlab.lib.utils import ImageReader
        c.drawImage(ImageReader(cmyk_img), bleed + trim_w + spine, bleed, width=trim_w, height=trim_h)
    else:
        c.drawImage(str(cover), bleed + trim_w + spine, bleed, width=trim_w, height=trim_h,
                    preserveAspectRatio=True, anchor="c")
    # Colores CMYK (KDP imprime en CMYK; el texto se define en CMYK).
    c.setFillColorCMYK(0.08, 0.10, 0.14, 0.80)
    c.rect(bleed, bleed, trim_w, trim_h, stroke=0, fill=1)
    c.setFillColorCMYK(0, 0, 0, 0)
    c.setFont(cover_font, 18)
    c.drawString(bleed + 0.4 * inch, bleed + trim_h - 0.8 * inch, (project.get("title") or "")[:52])
    c.setFont(cover_font_r, 11)
    _m = _meta(project)
    back = ((_m.get("matter") or {}).get("back_blurb") or {}).get("text") or _m.get("back_blurb") or project.get("subtitle") or ""
    for i, line in enumerate(textwrap.wrap(back, 78)):
        c.drawString(bleed + 0.4 * inch, bleed + trim_h - 1.3 * inch - i * 16, line)
    if spine >= 0.12 * inch:
        c.saveState()
        c.translate(bleed + trim_w, bleed)
        c.rotate(90)
        c.setFont(cover_font, 9)
        c.drawCentredString(trim_h / 2, -spine / 2 - 3, (project.get("title") or "")[:48])
        c.restoreState()
    c.showPage()
    c.save()
    return path


def export_interior_pdf(
    project: dict, chapters: list[dict], path: Path | None = None, *, amazon: bool = False,
) -> Path:
    """Interior en el tamaño elegido. `amazon=True` aplica los márgenes interiores KDP."""
    from reportlab.platypus import BaseDocTemplate, Frame, NextPageTemplate, PageTemplate
    from reportlab.platypus.tableofcontents import TableOfContents

    spec = format_spec(project)
    trim = TRIM_SIZES[spec["trim"]]
    family = _family_for(spec)
    import reportlab.rl_config as _rl_config
    _rl_config.canvas_basefontname = family["pdf"]
    para_style = PARAGRAPH_STYLES[spec["paragraph_style"]]
    pages = estimate_pages(project, chapters)
    suffix = "_interior_kdp.pdf" if amazon else "_interior.pdf"
    path = path or EXPORT_DIR / f"{project.get('id', 'book')}{suffix}"
    inside = _kdp_inside_margin(pages)
    outside = 0.375 if amazon else 0.30
    side = inside + (0.12 if amazon else 0.30)
    vertical = max(0.55, min(0.85, side * 0.9)) if amazon else max(0.70, side)
    trim_w, trim_h = trim["w"] * inch, trim["h"] * inch

    class _BookDoc(BaseDocTemplate):
        def afterFlowable(self, flowable):
            if isinstance(flowable, Paragraph) and flowable.style.name == "H1":
                self.notify("TOCEntry", (0, flowable.getPlainText(), self.page))

    doc = _BookDoc(
        str(path), pagesize=(trim_w, trim_h),
        leftMargin=inside * inch, rightMargin=outside * inch,
        topMargin=vertical * inch, bottomMargin=vertical * inch,
        title=project.get("title", ""), author=project.get("author", ""),
    )
    frame = Frame(
        inside * inch, vertical * inch,
        trim_w - (inside + outside) * inch, trim_h - 2 * vertical * inch,
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="body",
    )

    styles = getSampleStyleSheet()
    size = spec["font_size"]
    leading = size * para_style["leading"]
    cover_title = ParagraphStyle(
        "CoverTitle", parent=styles["Title"], fontName=family["bold"], fontSize=size + 11,
        leading=(size + 11) * 1.25, alignment=TA_CENTER, spaceAfter=18,
    )
    h1 = ParagraphStyle(
        "H1", parent=styles["Heading1"], fontName=family["bold"], fontSize=size + 7,
        leading=(size + 7) * 1.3, spaceBefore=6, spaceAfter=16,
    )
    h2 = ParagraphStyle(
        "H2", parent=styles["Heading2"], fontName=family["bold"], fontSize=size + 2,
        leading=(size + 2) * 1.35, spaceBefore=12, spaceAfter=6,
    )
    body = ParagraphStyle(
        "Body", parent=styles["BodyText"], fontName=family["pdf"], fontSize=size,
        leading=leading, spaceAfter=para_style["space_after"], alignment=TA_JUSTIFY,
        firstLineIndent=size * 1.6,
    )
    body_first = ParagraphStyle(
        "BodyFirst", parent=body, firstLineIndent=0,
    )
    cap_style = ParagraphStyle(
        "Caption", parent=body, fontSize=max(8, size - 2), leading=max(10, size - 1),
        alignment=TA_CENTER, spaceBefore=4, spaceAfter=14,
    )
    story = [Spacer(1, 1.4 * inch), Paragraph(project.get("title", "Sin título"), cover_title)]
    if project.get("subtitle"):
        story.append(Paragraph(project["subtitle"], h2))
    story += [NextPageTemplate("later"), PageBreak()]
    # Página de copyright (KDP: portadilla, portada interior, copyright).
    meta = _meta(project)
    year = str(meta.get("copyright_year") or (project.get("created_at") or "")[:4] or "2026")
    isbn = str(meta.get("isbn") or "").strip()
    story.append(Paragraph("Copyright", h2))
    story.append(Paragraph(
        f"© {year} {project.get('author', 'Autor')}. Todos los derechos reservados.", body))
    if isbn:
        story.append(Paragraph(f"ISBN: {isbn}", body))
    story.append(Paragraph(
        "Ninguna parte de este libro puede reproducirse sin permiso escrito del autor, "
        "salvo citas breves en reseñas o medios.", body))
    story.append(PageBreak())
    matter = meta.get("matter") or {}
    for key in ("introduction", "preface", "dedication", "epigraph"):
        sec = matter.get(key) or {}
        txt = (sec.get("text") or "").strip()
        if not txt and key == "dedication" and meta.get("dedication"):
            txt = meta["dedication"]
        if txt:
            story += [Paragraph(sec.get("title") or key.title(), h2),
                      Paragraph(txt.replace("\n\n", "<br/><br/>").replace("\n", "<br/>"), body),
                      PageBreak()]
    story += [Paragraph("Índice", h1)]
    toc = TableOfContents()
    toc.levelStyles = [ParagraphStyle(
        "TOC0", parent=body, fontName=family["pdf"], fontSize=size,
        leading=leading, leftIndent=0, firstLineIndent=0, spaceAfter=4,
    )]
    toc.dotsMinLevel = 0
    story.append(toc)
    story.append(PageBreak())
    for ch in chapters:
        story.append(Paragraph(f"{ch['no']}. {ch['title']}", h1))
        first = True
        for para in str(ch.get("content", "")).split("\n\n"):
            para = para.strip()
            if not para:
                continue
            if para.startswith("#"):
                story.append(Paragraph(para.lstrip("# ").strip(), h2))
                first = True
            else:
                story.append(Paragraph(para.replace("\n", "<br/>"), body_first if first else body))
                first = False
        # Visuales pedidos por el autor tras un audio: se exportan dentro del capítulo.
        max_w = (trim["w"] - inside - outside) * inch
        for v in ch.get("visuals") or []:
            try:
                img_path = Path(v["path"])
                if not img_path.exists():
                    continue
                with Image.open(img_path) as raw:
                    iw, ih = raw.size
                width = max_w * min(1, max(20, int(v.get("width_pct", 100)))) / 100
                img = RLImage(str(img_path))
                img.drawWidth = width
                img.drawHeight = width * ih / iw
                group = [img]
                if v.get("caption"):
                    group.append(Paragraph(html.escape(v["caption"]), cap_style))
                story.append(KeepTogether(group))
            except Exception:
                continue
        story.append(PageBreak())

    for key in ("acknowledgments", "about_author", "glossary", "bibliography", "index", "appendix", "cta"):
        sec = matter.get(key) or {}
        txt = (sec.get("text") or "").strip()
        if txt:
            story += [Paragraph(sec.get("title") or key.title(), h1),
                      Paragraph(txt.replace("\n\n", "<br/><br/>").replace("\n", "<br/>"), body),
                      PageBreak()]

    def _footer(canv, doc_):
        canv.saveState()
        canv.setFont(family["pdf"], max(8, size - 2))
        canv.drawCentredString(trim_w / 2, 0.32 * inch, str(doc_.page))
        canv.restoreState()

    def _no_footer(canv, doc_):
        pass

    doc.addPageTemplates([
        PageTemplate(id="first", frames=[frame], onPage=_no_footer),
        PageTemplate(id="later", frames=[frame], onPage=_footer),
    ])
    doc.multiBuild(story)
    _strip_unused_base14(path)
    return path


_BASE14 = {"Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique",
           "Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic",
           "Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique",
           "Symbol", "ZapfDingbats"}


def _strip_unused_base14(path: Path) -> None:
    """Quita recursos de fuentes base-14 que reportlab lista pero no usa (KDP exige fuentes embebidas)."""
    try:
        from pypdf import PdfReader, PdfWriter
        from pypdf.generic import NameObject, DictionaryObject
    except Exception:
        return
    try:
        reader = PdfReader(str(path))
        writer = PdfWriter()
        for page in reader.pages:
            res = page.get("/Resources", {})
            fonts = res.get("/Font", {})
            if not fonts:
                writer.add_page(page)
                continue
            data = page.get_contents().get_data() if page.get_contents() else b""
            used = {m.decode() for m in re.findall(rb"/(F\d+)\s+[\d.]+\s+Tf", data)}
            keep = {}
            for key, ref in fonts.items():
                obj = ref.get_object()
                base = str(obj.get("/BaseFont", "")).lstrip("/")
                if base in _BASE14 and str(key).lstrip("/") not in used:
                    continue
                keep[key] = ref
            if keep:
                res[NameObject("/Font")] = DictionaryObject(keep)
            else:
                del res[NameObject("/Font")]
            writer.add_page(page)
        with open(path, "wb") as fh:
            writer.write(fh)
    except Exception:
        return


def prepend_cover(cover: Path, interior: Path, trim: dict) -> Path:
    """PDF digital: portada como primera página + interior."""
    from reportlab.pdfgen.canvas import Canvas
    from reportlab.lib.utils import ImageReader
    from pypdf import PdfReader, PdfWriter
    w, h = trim["w"] * inch, trim["h"] * inch
    cover_pdf = EXPORT_DIR / f"{interior.stem}_coverpage.pdf"
    c = Canvas(str(cover_pdf), pagesize=(w, h))
    c.drawImage(ImageReader(str(cover)), 0, 0, width=w, height=h)
    c.showPage()
    c.save()
    writer = PdfWriter()
    for p in PdfReader(str(cover_pdf)).pages:
        writer.add_page(p)
    for p in PdfReader(str(interior)).pages:
        writer.add_page(p)
    out = EXPORT_DIR / f"{interior.stem}_digital.pdf"
    with open(out, "wb") as fh:
        writer.write(fh)
    return out


def export_epub(project: dict, chapters: list[dict], cover: Path | None) -> Path:
    spec = format_spec(project)
    family = FONT_FAMILIES[spec["font_family"]]["css"]
    para = PARAGRAPH_STYLES[spec["paragraph_style"]]
    css = (
        f"body {{ font-family: {family}; font-size: {spec['font_size']}pt; "
        f"line-height: {para['leading']}; }} "
        f"p {{ margin: 0 0 {para['space_after']}pt 0; text-align: justify; }} "
        "p.caption { text-align: center; font-size: 0.85em; color: #666; margin-top: 2pt; } "
        "img.visual { display: block; margin: 12pt auto; max-width: 100%; height: auto; }"
    )
    path = EXPORT_DIR / f"{project.get('id', 'book')}.epub"
    book = epub.EpubBook()
    book.set_identifier(str(project.get("id", "libroia")))
    book.set_title(project.get("title", "Sin título"))
    book.set_language("es")
    book.add_author(project.get("author", "Autor"))
    meta = _meta(project)
    if meta.get("subtitle") or project.get("subtitle"):
        book.add_metadata("DC", "description", str(meta.get("subtitle") or project.get("subtitle")))
    if meta.get("subject"):
        book.add_metadata("DC", "subject", str(meta["subject"]))
    book.add_metadata("DC", "publisher", str(meta.get("publisher") or "Independently published"))
    book.add_metadata("DC", "date", str(meta.get("copyright_year") or (project.get("created_at") or "")[:4] or "2026"))
    book.add_metadata("DC", "rights", "Todos los derechos reservados.")
    if str(meta.get("isbn") or "").strip():
        book.add_metadata("DC", "identifier", str(meta["isbn"]).strip(), {"id": "isbn"})
    # Accesibilidad (W3C EPUB a11y 1.2): descubribilidad y lectura asistida.
    book.add_metadata("DC", "accessMode", "textual")
    book.add_metadata("DC", "accessModeSufficient", "textual")
    book.add_metadata("DC", "accessibilityFeature", "tableOfContents")
    book.add_metadata("DC", "accessibilityFeature", "structuralNavigation")
    book.add_metadata("DC", "accessibilityHazard", "none")
    stylesheet = epub.EpubItem(
        uid="format_css", file_name="style.css", media_type="text/css", content=css,
    )
    book.add_item(stylesheet)
    if cover and cover.exists():
        book.set_cover("cover.png", cover.read_bytes())
    chapters_objs = []
    matter = meta.get("matter") or {}

    def _matter_item(key: str, idx: str):
        sec = matter.get(key) or {}
        txt = (sec.get("text") or "").strip()
        if not txt:
            return None
        it = epub.EpubHtml(title=sec.get("title") or key.title(), file_name=f"{idx}.xhtml", lang="es")
        body = "".join(f"<p>{html.escape(p.strip()).replace(chr(10), '<br/>')}</p>"
                       for p in txt.split("\n\n") if p.strip())
        it.add_link(href="style.css", rel="stylesheet", type="text/css")
        it.content = f"<h1>{html.escape(sec.get('title') or key.title())}</h1>{body}"
        book.add_item(it)
        return it

    front_objs = []
    year = str(meta.get("copyright_year") or (project.get("created_at") or "")[:4] or "2026")
    cp = epub.EpubHtml(title="Copyright", file_name="copyright.xhtml", lang="es")
    cp.add_link(href="style.css", rel="stylesheet", type="text/css")
    cp.content = (f"<h1>Copyright</h1><p>© {year} {html.escape(project.get('author', 'Autor'))}. "
                  "Todos los derechos reservados.</p>"
                  "<p>Ninguna parte de este libro puede reproducirse sin permiso escrito del autor, "
                  "salvo citas breves en reseñas o medios.</p>")
    book.add_item(cp)
    front_objs.append(cp)
    for i, key in enumerate(("introduction", "preface", "dedication", "epigraph")):
        it = _matter_item(key, f"front{i}")
        if it:
            front_objs.append(it)
    for ch in chapters:
        c = epub.EpubHtml(title=ch["title"], file_name=f"cap{ch['no']}.xhtml", lang="es")
        paras = "".join(
            f"<p>{html.escape(p.strip()).replace(chr(10), '<br/>')}</p>"
            for p in str(ch.get("content", "")).split("\n\n") if p.strip()
        )
        visuals_html = ""
        for i, v in enumerate(ch.get("visuals") or []):
            img_path = Path(v["path"])
            if not img_path.exists():
                continue
            media = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
            fname = f"images/visual_{ch['no']}_{i}{img_path.suffix.lower()}"
            item = epub.EpubImage(uid=f"visual_{ch['no']}_{i}", file_name=fname,
                                  media_type=media, content=img_path.read_bytes())
            book.add_item(item)
            width = min(100, max(20, int(v.get("width_pct", 100))))
            caption = html.escape(v.get("caption") or "")
            visuals_html += (
                f'<img class="visual" src="{fname}" alt="{html.escape(v.get("alt") or "")}" '
                f'style="width:{width}%"/>'
                + (f'<p class="caption">{caption}</p>' if caption else "")
            )
        c.add_link(href="style.css", rel="stylesheet", type="text/css")
        c.content = f"<h1>{html.escape(str(ch['no']))}. {html.escape(ch['title'])}</h1>{paras}{visuals_html}"
        book.add_item(c)
        chapters_objs.append(c)
    back_objs = []
    for i, key in enumerate(("acknowledgments", "about_author", "glossary", "bibliography", "index", "appendix", "cta")):
        it = _matter_item(key, f"back{i}")
        if it:
            back_objs.append(it)
    book.toc = tuple(front_objs + chapters_objs + back_objs)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = ["nav"] + front_objs + chapters_objs + back_objs
    epub.write_epub(str(path), book)
    return path
