"""Export the same permission-filtered sessions shown by the tracker."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.http import HttpResponse
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from core.forms.tracker import SCALE

COLUMNS = ["Mentee", "Mentor", "Grade", "School", "Session", "Date", "Theme / topic",
           "Beginning mood", "Ending mood"]
LEGEND = "    ".join(f"{i} {label}" for i, label in enumerate(SCALE, 1))


def fields(record):
    return [str(record.mentee), str(record.mentor), record.grade, record.school,
            record.get_session_type_display(), record.date, record.topic,
            record.get_beginning_mood_display(), record.get_ending_mood_display()]


def excel(cohort, records, output):
    book = Workbook()
    sheet = book.active
    sheet.title = "Mentee tracker"
    measures = list(dict.fromkeys(r["name"] for session in records for r in session.ratings))
    headers = COLUMNS + measures + ["Average", "Mentor remarks", "Action plan", "Term", "Activity"]
    widths = [24, 24, 14, 28, 18, 16, 30, 25, 25] + [23] * len(measures) + [14, 45, 45, 22, 28]
    for i, width in enumerate(widths, 1):
        sheet.column_dimensions[get_column_letter(i)].width = width

    def write(row, values, background, foreground, bold=False):
        for n, value in enumerate(values, 1):
            cell = sheet.cell(row, n, value)
            if isinstance(value, str):
                cell.data_type = "s"  # User-supplied titles and notes must remain literal.
            cell.font = Font(name="Calibri", size=11, bold=bold, color=foreground)
            cell.fill = PatternFill("solid", fgColor=background)
            cell.alignment = Alignment(vertical="center", wrap_text=True)
            if row > 3 and n == 6:
                cell.number_format = "dd mmm yyyy"
            if row > 3 and n == len(headers) - 4:
                cell.number_format = "0.00"

    for row, label in enumerate([f"DREAMS Mentee Tracker · {cohort.name}", LEGEND], 1):
        sheet.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(headers))
        write(row, [label], "E3F5EC", "124735", True)
        sheet.row_dimensions[row].height = 28
    write(3, headers, "14664B", "FFFFFF", True)
    sheet.row_dimensions[3].height = 52
    for index, record in enumerate(records, 4):
        scores = {r["name"]: r["score"] for r in record.ratings}
        values = fields(record) + [scores.get(name) for name in measures] + [
            round(record.average, 2), record.remarks, record.action_plan, record.term.name,
            record.activity.title if record.activity else "",
        ]
        write(index, values, "F0F7F4" if index % 2 else "FFFFFF", "19362D")
        for rating in record.ratings:
            if rating.get("observation"):
                column = len(COLUMNS) + measures.index(rating["name"]) + 1
                sheet.cell(index, column).comment = Comment(rating["observation"], str(record.mentor))
        lines = max(len(str(v)) // width + str(v).count("\n") + 1 for v, width in zip(values, widths))
        sheet.row_dimensions[index].height = min(400, max(48, 18 * (lines + 1)))
    sheet.freeze_panes = "C4"
    sheet.auto_filter.ref = f"A3:{get_column_letter(len(headers))}{len(records)+3}"
    sheet.sheet_view.showGridLines = False
    sheet.print_title_rows = "1:3"
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.paperSize = sheet.PAPERSIZE_A3
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0
    book.save(output)


def pdf(cohort, records, output):
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    face = "Helvetica"
    if font.exists():
        face = "TrackerSans"
        if face not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(face, str(font)))
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=38, rightMargin=38,
                            topMargin=42, bottomMargin=45, title="DREAMS Mentee Tracker")
    body = ParagraphStyle("body", fontName=face, fontSize=10, leading=15, textColor=colors.HexColor("#163D30"))
    heading = ParagraphStyle("heading", parent=body, fontSize=17, leading=23, spaceAfter=9)
    small = ParagraphStyle("small", parent=body, fontSize=9, leading=13, spaceAfter=8)
    story = []

    def para(value, style=body):
        return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)

    def table(rows, widths):
        data = [[para(v) for v in row] for row in rows]
        block = Table(data, colWidths=widths, splitInRow=1)
        block.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.HexColor("#F3F8F5"), colors.white]),
            ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#DEF2E7")),
            ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        story.extend([block, Spacer(1, 14)])

    story.append(para(f"DREAMS Mentee Tracker · {cohort.name}", heading))
    if not records:
        story.append(para("No evaluations match this selection."))
    for i, record in enumerate(records):
        if i:
            story.extend([PageBreak(), para(f"DREAMS Mentee Tracker · {cohort.name}", heading)])
        story.append(para(f"{record.term.name} · {record.date:%d %b %Y} · {record.topic}", heading))
        table(list(zip(COLUMNS, fields(record))) + [("Activity", record.activity.title if record.activity else "—")],
              [118, 385])
        story.append(para(LEGEND, small))
        table([(r["name"], str(r["score"]), r["description"] +
                ("\nMentor observation: " + r["observation"] if r.get("observation") else ""))
               for r in record.ratings] +
              [("Average", f"{record.average:.2f}", "Out of 5")], [156, 46, 301])
        for label, text in [("Mentor remarks", record.remarks), ("Action plan", record.action_plan)]:
            story.extend([para(label, heading), para(text), Spacer(1, 12)])

    def footer(canvas, document):
        canvas.setFont(face, 8)
        canvas.drawRightString(A4[0] - 42, 24, f"DREAMS   /   {document.page}")

    doc.build(story, onFirstPage=footer, onLaterPages=footer)


def export_tracker(cohort, records, kind):
    output = BytesIO()
    if kind == "xlsx":
        excel(cohort, records, output)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        pdf(cohort, records, output)
        mime = "application/pdf"
    response = HttpResponse(output.getvalue(), content_type=mime)
    response["Content-Disposition"] = f'attachment; filename="mentee-tracker-{cohort.pk}.{kind}"'
    response["Cache-Control"] = "private, no-store"
    return response
