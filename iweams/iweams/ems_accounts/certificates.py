"""Draws the participation certificate PDF."""
import io
from html import escape

from django.conf import settings
from reportlab.lib.colors import HexColor
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

NAVY, GREEN, GOLD = HexColor("#10254A"), HexColor("#1F7A46"), HexColor("#F2A900")


def _line(pdf, text, size, y, colour=NAVY, font="Helvetica", width=640):
    style = ParagraphStyle("line", fontName=font, fontSize=size, leading=size * 1.2, alignment=TA_CENTER, textColor=colour)
    # Characters the built-in fonts can't draw are replaced, not left as black boxes.
    safe = text.encode("cp1252", "replace").decode("cp1252")
    paragraph = Paragraph(escape(safe), style)
    _, height = paragraph.wrap(width, 200)
    paragraph.drawOn(pdf, (landscape(A4)[0] - width) / 2, y - height)
    return y - height


def participation_pdf(certificate, verify_url):
    out = io.BytesIO()
    width, height = landscape(A4)
    pdf = canvas.Canvas(out, pagesize=(width, height))
    pdf.setTitle(f"Certificate: {certificate.title}")
    pdf.setFillColor(NAVY)
    pdf.rect(0, height - 26, width, 26, stroke=0, fill=1)
    pdf.setFillColor(GOLD)
    pdf.rect(0, height - 32, width, 6, stroke=0, fill=1)
    pdf.setFillColor(NAVY)
    pdf.rect(0, 0, width, 12, stroke=0, fill=1)

    y = _line(pdf, settings.COLLEGE_NAME, 20, height - 74, GREEN, "Helvetica-Bold")
    y = _line(pdf, "Certificate of participation", 36, y - 24, NAVY, "Helvetica-Bold")
    y = _line(pdf, "This certifies that", 14, y - 32)
    y = _line(pdf, certificate.recipient_name, 30, y - 12, NAVY, "Helvetica-Bold")
    y = _line(pdf, "took part in", 14, y - 14)
    y = _line(pdf, certificate.title, 22, y - 12, GREEN, "Helvetica-Bold")
    if certificate.awarded_on:
        _line(pdf, f"held on {certificate.awarded_on:%d %B %Y}", 14, y - 12)
    _line(pdf, f"Certificate number {certificate.code}", 10, 72)
    _line(pdf, f"Check this certificate at {verify_url}", 10, 56)
    pdf.showPage()
    pdf.save()
    return out.getvalue()
