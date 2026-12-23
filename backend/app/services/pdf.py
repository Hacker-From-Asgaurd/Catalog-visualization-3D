from io import BytesIO
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import registerFontFamily
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.models import Quotation
from app.services.calculator import PROVISIONAL_NOTICE

FONTS_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FONT_REGULAR = "DejaVuSans"
FONT_BOLD = "DejaVuSans-Bold"

_fonts_registered = False


def ensure_fonts_registered() -> None:
    global _fonts_registered
    if _fonts_registered:
        return
    regular_path = FONTS_DIR / "DejaVuSans.ttf"
    bold_path = FONTS_DIR / "DejaVuSans-Bold.ttf"
    pdfmetrics.registerFont(TTFont(FONT_REGULAR, str(regular_path)))
    pdfmetrics.registerFont(TTFont(FONT_BOLD, str(bold_path)))
    registerFontFamily(FONT_REGULAR, normal=FONT_REGULAR, bold=FONT_BOLD)
    _fonts_registered = True


def _fmt_money(currency: str, amount) -> str:
    return f"{currency}{float(amount):,.2f}"


def generate_quotation_pdf(quotation: Quotation) -> bytes:
    ensure_fonts_registered()

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title=f"Quotation {quotation.quote_number}",
    )

    styles = getSampleStyleSheet()
    style_title = ParagraphStyle(
        "QuoteTitle",
        parent=styles["Normal"],
        fontName=FONT_BOLD,
        fontSize=16,
        leading=20,
        textColor=colors.HexColor("#111827"),
    )
    style_sub = ParagraphStyle(
        "QuoteSub",
        parent=styles["Normal"],
        fontName=FONT_REGULAR,
        fontSize=9.5,
        leading=13,
        textColor=colors.HexColor("#374151"),
    )
    style_notice = ParagraphStyle(
        "QuoteNotice",
        parent=styles["Normal"],
        fontName=FONT_BOLD,
        fontSize=9,
        leading=12,
        textColor=colors.HexColor("#92400E"),
    )
    style_section = ParagraphStyle(
        "QuoteSection",
        parent=styles["Normal"],
        fontName=FONT_BOLD,
        fontSize=11,
        leading=14,
        textColor=colors.HexColor("#1F2937"),
        spaceBefore=6,
        spaceAfter=4,
    )
    style_cell = ParagraphStyle(
        "QuoteCell",
        parent=styles["Normal"],
        fontName=FONT_REGULAR,
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor("#111827"),
    )
    style_cell_bold = ParagraphStyle(
        "QuoteCellBold",
        parent=style_cell,
        fontName=FONT_BOLD,
    )

    snapshot = quotation.settings_snapshot or {}
    showroom_name = snapshot.get("showroom_name", "Tile Showroom")
    currency = snapshot.get("currency_symbol", "₹")

    story = []

    # Header
    story.append(Paragraph(showroom_name, style_title))
    story.append(Spacer(1, 2 * mm))
    created_str = quotation.created_at.strftime("%Y-%m-%d %H:%M UTC") if quotation.created_at else ""
    meta_lines = [
        f"<b>Quotation No:</b> {quotation.quote_number} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Date:</b> {created_str}",
    ]
    if quotation.customer_name or quotation.customer_phone:
        cust = " ".join(filter(None, [quotation.customer_name, f"({quotation.customer_phone})" if quotation.customer_phone else None]))
        meta_lines.append(f"<b>Customer:</b> {cust}")
    if quotation.notes:
        meta_lines.append(f"<b>Notes:</b> {quotation.notes}")

    for line in meta_lines:
        story.append(Paragraph(line, style_sub))

    story.append(Spacer(1, 3 * mm))

    # Mandatory provisional banner
    notice_table = Table([[Paragraph(PROVISIONAL_NOTICE, style_notice)]], colWidths=[182 * mm])
    notice_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF3C7")),
                ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#F59E0B")),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(notice_table)

    # Stock warnings if any
    warnings = quotation.stock_warnings_json or []
    if warnings:
        story.append(Spacer(1, 2.5 * mm))
        warn_text = "<br/>".join(w.get("message", "") for w in warnings)
        warn_table = Table([[Paragraph(f"<b>Stock Warning:</b><br/>{warn_text}", style_notice)]], colWidths=[182 * mm])
        warn_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEE2E2")),
                    ("BOX", (0, 0), (-1, -1), 0.75, colors.HexColor("#EF4444")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 8),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(warn_table)

    # Room Subtotals (if multi-room)
    rooms = getattr(quotation, "rooms", []) or []
    if rooms:
        story.append(Spacer(1, 3 * mm))
        story.append(Paragraph("Room Subtotals", style_section))
        rm_data = [
            [
                Paragraph("<b>Room</b>", style_cell_bold),
                Paragraph("<b>Type</b>", style_cell_bold),
                Paragraph("<b>Room Subtotal (Incl. Tax)</b>", style_cell_bold),
            ]
        ]
        for r in rooms:
            rm_data.append(
                [
                    Paragraph(r.name, style_cell),
                    Paragraph(r.room_type, style_cell),
                    Paragraph(_fmt_money(currency, r.subtotal_amount), style_cell_bold),
                ]
            )
        rm_table = Table(rm_data, colWidths=[90 * mm, 46 * mm, 46 * mm])
        rm_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        story.append(rm_table)

    # Surfaces table
    story.append(Spacer(1, 3 * mm))
    story.append(Paragraph("Surfaces Breakdown", style_section))
    surf_data = [
        [
            Paragraph("<b>Surface</b>", style_cell_bold),
            Paragraph("<b>Size (mm)</b>", style_cell_bold),
            Paragraph("<b>Pattern / Dir.</b>", style_cell_bold),
            Paragraph("<b>Origin / Joint</b>", style_cell_bold),
            Paragraph("<b>Tiles (Full / Cut)</b>", style_cell_bold),
            Paragraph("<b>Net m²</b>", style_cell_bold),
        ]
    ]
    for s in quotation.surfaces:
        pattern = getattr(s, "pattern", None) or "straight"
        direction = getattr(s, "direction", None) or s.orientation
        origin = getattr(s, "layout_origin", None) or "bottom-left"
        surf_data.append(
            [
                Paragraph(f"{s.label} ({s.surface_type})", style_cell),
                Paragraph(f"{s.length_mm} × {s.width_mm}", style_cell),
                Paragraph(f"{pattern} / {direction} ({s.orientation})", style_cell),
                Paragraph(f"{origin} / {s.joint_mm} mm", style_cell),
                Paragraph(f"{s.tile_count_n} ({s.full_tiles} / {s.cut_tiles})", style_cell),
                Paragraph(f"{float(s.net_area_m2):.2f}", style_cell),
            ]
        )

    surf_table = Table(surf_data, colWidths=[44 * mm, 28 * mm, 36 * mm, 28 * mm, 28 * mm, 18 * mm])
    surf_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F3F4F6")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(surf_table)

    # Itemized quotation lines
    story.append(Spacer(1, 4 * mm))
    story.append(Paragraph("Itemized Quotation", style_section))

    line_data = [
        [
            Paragraph("<b>Description</b>", style_cell_bold),
            Paragraph("<b>Qty</b>", style_cell_bold),
            Paragraph("<b>Rate</b>", style_cell_bold),
            Paragraph("<b>Tax %</b>", style_cell_bold),
            Paragraph("<b>Line Total</b>", style_cell_bold),
        ]
    ]
    for line in quotation.lines:
        qty_str = f"{float(line.quantity):g} {line.unit}"
        line_data.append(
            [
                Paragraph(line.description, style_cell),
                Paragraph(qty_str, style_cell),
                Paragraph(_fmt_money(currency, line.unit_price), style_cell),
                Paragraph(f"{float(line.tax_pct):.2f}%", style_cell),
                Paragraph(_fmt_money(currency, line.line_total), style_cell_bold),
            ]
        )

    line_table = Table(line_data, colWidths=[86 * mm, 24 * mm, 26 * mm, 18 * mm, 28 * mm])
    line_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    # Fix header text color for Paragraph cells
    line_data[0] = [
        Paragraph('<font color="#FFFFFF"><b>Description</b></font>', style_cell_bold),
        Paragraph('<font color="#FFFFFF"><b>Qty</b></font>', style_cell_bold),
        Paragraph('<font color="#FFFFFF"><b>Rate</b></font>', style_cell_bold),
        Paragraph('<font color="#FFFFFF"><b>Tax %</b></font>', style_cell_bold),
        Paragraph('<font color="#FFFFFF"><b>Line Total</b></font>', style_cell_bold),
    ]
    line_table = Table(line_data, colWidths=[86 * mm, 24 * mm, 26 * mm, 18 * mm, 28 * mm])
    line_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F2937")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(line_table)

    # Summary Totals
    story.append(Spacer(1, 4 * mm))
    totals_data = [
        [Paragraph("Subtotal (before tax)", style_cell), Paragraph(_fmt_money(currency, quotation.subtotal_before_tax), style_cell)],
        [Paragraph("Discount", style_cell), Paragraph(_fmt_money(currency, quotation.total_discount), style_cell)],
        [Paragraph("Tax", style_cell), Paragraph(_fmt_money(currency, quotation.total_tax), style_cell)],
        [Paragraph("<b>Grand Total</b>", style_cell_bold), Paragraph(f"<b>{_fmt_money(currency, quotation.grand_total)}</b>", style_cell_bold)],
    ]
    totals_table = Table(totals_data, colWidths=[45 * mm, 35 * mm], hAlign="RIGHT")
    totals_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#D1D5DB")),
                ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#F3F4F6")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    story.append(totals_table)

    story.append(Spacer(1, 6 * mm))
    story.append(Paragraph(PROVISIONAL_NOTICE, style_sub))

    doc.build(story)
    return buffer.getvalue()
