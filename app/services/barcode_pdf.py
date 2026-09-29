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
    """Рисует одну этикетку 58×40 мм — макет 1:1 как у Ozon.

    Геометрия снята с оригинальной этикетки Ozon (pt, страница 164.4×113.4):
    - Строка OZN{SKU}:  y 0..9.5,  x от 4.4
    - Полосы ШК:        y 9..83,   x 4.4..160 (ширина минус 2 поля по 4.4)
    - Артикул + название: y 83.7..104 (3-4 строки)
    """
    w, h = LABEL_W, LABEL_H
    m = 4.4  # поля, как у Ozon

    barcode_value = f"OZN{sku}" if sku else "0"
    barcode_value = barcode_value[:30]

    # --- Строка OZN{SKU} над ШК (у Ozon: y0=-1.6..9.5, шрифт ~7pt) ---
    c.setFont(_FONT_BOLD, 7.2)
    c.drawString(m, 105, barcode_value)

    # --- Полосы штрихкода: y 9..83 pt, вся ширина минус 2 поля ---
    bc = code128.Code128(barcode_value, barHeight=(69 - 9), barWidth=0.30 * mm, quiet=False)
    scale = (w - 2 * m) / bc.width
    c.saveState()
    c.translate(m, 44.4)
    c.scale(scale, 1)
    bc.drawOn(c, 0, 0)
    c.restoreState()

    # --- Артикул (как у Ozon: BRSR-... на первой строке) ---
    y = h - 69 - 5  # pt от низа: с зазором под ШК (ШК кончается на 69 от верха)
    c.setFont(_FONT_BOLD, 5.4)
    top_line = offer_id if offer_id else str(sku)
    c.drawString(m, y, top_line[:45])
    y -= 6.6

    # --- Название: 3 строки, перенос по ширине ---
    c.setFont(_FONT_BOLD, 5.2)
    title = (name or "").strip() or str(sku)
    for line in _wrap_text(title, _FONT_BOLD, 5.2, w - 2 * m, 3):
        c.drawString(m, y, line)
        y -= 6.0

    # --- Склад / продавец / срок годности (мелко, под названием) ---
    c.setFont(_FONT_BOLD, 4.8)
    for label in (LABEL_STOCK, LABEL_SELLER, LABEL_SHELF_LIFE):
        c.drawString(m, y, label)
        y -= 5.0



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
