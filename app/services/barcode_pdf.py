# -*- coding: utf-8 -*-
"""PDF-этикетки со штрихкодом товара (58×40 мм) для термопринтера.

Каждая страница PDF = одна этикетка 58×40 мм (Code128 OZN{SKU} + название).
Печать на термопринтере этикеток: одна страница — одна этикетка.
"""
import io
import os
from pathlib import Path
from urllib.parse import quote

from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdf_canvas
from reportlab.graphics.barcode import code128

# Размер этикетки
LABEL_W = 58 * mm
LABEL_H = 40 * mm

# Подпись продавца под названием (переопределяется env: LABEL_STOCK / LABEL_SELLER)
LABEL_STOCK = os.getenv("LABEL_STOCK", "Склад Михайловск")
LABEL_SELLER = os.getenv("LABEL_SELLER", "ИП Бражников С.Н.")
LABEL_SHELF_LIFE = os.getenv("LABEL_SHELF_LIFE", "Срок годности: не ограничен")

# Кириллический шрифт (Helvetica встроенный кириллицу не поддерживает)
_FONT_REG = _FONT_BOLD = "Helvetica"  # fallback
_fonts_dir = Path(__file__).resolve().parent.parent / "static" / "fonts"
try:
    pdfmetrics.registerFont(TTFont("DejaVu", str(_fonts_dir / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("DejaVu-Bold", str(_fonts_dir / "DejaVuSans-Bold.ttf")))
    _FONT_REG = "DejaVu"
    _FONT_BOLD = "DejaVu-Bold"
except Exception:
    pass  # останется Helvetica — кириллица заменится квадратами, но PDF сгенерится


def _wrap_text(text: str, font: str, size: float, max_width: float, max_lines: int) -> list[str]:
    """Переносит текст по фактической ширине строки (не по числу символов)."""
    words = text.split()
    lines: list[str] = []
    cur = ""
    for word in words:
        candidate = f"{cur} {word}".strip()
        if pdfmetrics.stringWidth(candidate, font, size) <= max_width or not cur:
            cur = candidate
        else:
            lines.append(cur)
            cur = word
            if len(lines) >= max_lines:
                break
    if cur and len(lines) < max_lines:
        lines.append(cur)
    # Если не влезло — обрезаем последнюю строку с «…»
    if len(lines) == max_lines:
        rest = " ".join(words[len(" ".join(lines).split()):])
        if rest:
            last = lines[-1]
            while last and pdfmetrics.stringWidth(last + "…", font, size) > max_width:
                last = last[:-1]
            lines[-1] = last.rstrip() + "…"
    return lines


def _draw_label(c: pdf_canvas.Canvas, sku: str, name: str, offer_id: str = "") -> None:
    """Рисует одну этикетку 58×40 мм на текущей странице."""
    w, h = LABEL_W, LABEL_H
    margin = 2 * mm          # поля этикетки
    text_w = w - margin * 2  # доступная ширина текста

    # --- Название (2 строки, перенос по ширине) ---
    c.setFont(_FONT_BOLD, 5.2)
    y = h - 6 * mm
    title_lines = _wrap_text((name or "").strip() or str(sku), _FONT_BOLD, 5.2, text_w, 2)
    for line in title_lines:
        c.drawString(margin, y, line)
        y -= 2.5 * mm

    # --- Склад и продавец под названием ---
    y -= 0.6 * mm
    c.setFont(_FONT_BOLD, 4.6)
    c.drawString(margin, y, LABEL_STOCK)
    y -= 2.1 * mm
    c.setFont(_FONT_BOLD, 4.4)
    c.drawString(margin, y, LABEL_SELLER)
    y -= 2.1 * mm
    c.setFont(_FONT_BOLD, 4.4)
    c.drawString(margin, y, LABEL_SHELF_LIFE)

    # --- Штрихкод Code128 OZN{SKU}: шире, почти на всю этикетку ---
    barcode_value = f"OZN{sku}" if sku else "0"
    barcode_value = barcode_value[:30]
    bc = code128.Code128(
        barcode_value,
        barHeight=13 * mm,
        barWidth=0.34 * mm,
        quiet=False,
    )
    bc_w = bc.width
    scale = (w - 5 * mm) / bc_w  # с полями ~2.5 мм с каждой стороны
    c.saveState()
    c.translate((w - bc_w * scale) / 2, 7 * mm)
    c.scale(scale, 1)
    bc.drawOn(c, 0, 0)
    c.restoreState()

    # --- Подпись ШК внизу ---
    c.setFont(_FONT_BOLD, 6.2)
    label = barcode_value
    if offer_id and str(offer_id) != str(sku):
        label = f"{barcode_value} / {offer_id}"
    c.drawCentredString(w / 2, 3 * mm, label[:40])


def labels_pdf(items: list[dict]) -> bytes:
    """Генерирует многостраничный PDF: страница = этикетка 58×40 мм.

    items: [{sku, name, offer_id?}, ...]
    """
    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf, pagesize=(LABEL_W, LABEL_H))
    for i, it in enumerate(items):
        if i > 0:
            c.showPage()
        _draw_label(c, it.get("sku", ""), it.get("name", ""), it.get("offer_id", ""))
    c.save()
    return buf.getvalue()


def pdf_response(items: list[dict], filename: str):
    """FastAPI-ответ с PDF."""
    from fastapi.responses import Response

    data = labels_pdf(items)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{quote(filename)}"'},
    )
