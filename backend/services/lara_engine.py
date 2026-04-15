import os
import logging
import asyncio
from collections import Counter, defaultdict
from datetime import datetime as _dt
from functools import lru_cache
from typing import List, Dict, Any

from services.gemini_service import extract_application_form, extract_evidence_document
from services.validation_service import validate_application
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

logger = logging.getLogger(__name__)

# Global in-memory status store
lara_statuses: Dict[int, str] = {}


class LaraEngine:
    def __init__(self) -> None:
        pass

    async def process_full_validation(
        self, application_id: int, application_form_path: str, supporting_docs_paths: List[str]
    ) -> Dict[str, Any]:
        """
        Runs the full LARA validation pipeline:
        1. Gemini Vision extraction on application form.
        2. Gemini Vision extraction on each supporting document individually.
        3. Python deterministic rule engine (no Gemini rule fallback).
        4. PDF report generation.
        """
        self._set_status(application_id, "Extracting application form fields...")
        logger.info(f"Starting LARA validation for app {application_id}...")

        # 1. Extract application form fields via Gemini Vision
        app_fields = await extract_application_form(application_form_path)

        # 2. Extract each supporting document via Gemini Vision (sequential — API stability).
        # extract_evidence_document returns a list because a single PDF may be a multi-document
        # bundle (e.g. passport + driving licence + DBS cert all in one file).
        evidence: List[Dict[str, Any]] = []
        for i, path in enumerate(supporting_docs_paths, start=1):
            self._set_status(
                application_id,
                f"Analysing supporting document {i} of {len(supporting_docs_paths)}...",
            )
            docs = await extract_evidence_document(path)
            evidence.extend(docs)

        # 3. Build extracted_data in the shape validate_application expects
        extracted_data: Dict[str, Any] = {"application": app_fields, "evidence": evidence}

        # 4. Run deterministic rule engine — no Gemini rule fallback
        self._set_status(application_id, "Running validation rule engine...")
        python_validation = validate_application(
            extracted_data=extracted_data,
            gemini_rules_check=[],
        )

        analysis_result: Dict[str, Any] = {
            "decision": python_validation["decision"],
            "rules_check": python_validation["report"],
            "sections": python_validation["sections"],
            "extracted_data": extracted_data,
            "markdown_summary": self._build_markdown_summary(
                python_validation["report"],
                python_validation["decision"],
                app_fields,
            ),
        }

        # 5. Generate PDF report
        self._set_status(application_id, "Generating PDF validation report...")
        base, _ = os.path.splitext(application_form_path)
        report_pdf_path = f"{base}_validation_report.pdf"
        self.generate_pdf_report(analysis_result, report_pdf_path)

        self._set_status(application_id, "Validation complete!")
        return {
            "summary": analysis_result["markdown_summary"],
            "decision": analysis_result["decision"],
            "report_pdf_path": report_pdf_path,
            "data": analysis_result,
        }

    def _set_status(self, application_id: int, message: str) -> None:
        lara_statuses[application_id] = message
        logger.info(f"App {application_id} Status: {message}")

    @staticmethod
    def _build_markdown_summary(
        report: List[Dict[str, Any]],
        decision: str,
        app: Dict[str, Any],
    ) -> str:
        """Build a strict bullet-format summary from the Python validation report."""
        counts = Counter(r.get("status", "MANUAL") for r in report)
        total = len(report)
        applicable = total - counts.get("NA", 0)
        passed = counts.get("PASS", 0)
        failed = counts.get("FAIL", 0)
        manual = counts.get("MANUAL", 0)

        applicant = app.get("full_name") or "Unknown Applicant"
        area = app.get("area_applied_for") or "Not specified"

        lines = [
            "## Key Findings",
            "",
            f"- **Applicant:** {applicant}",
            f"- **Area applied for:** {area}",
            f"- **Overall decision:** {decision}",
            f"- **Rules evaluated:** {total} total ({applicable} applicable, {counts.get('NA', 0)} N/A)",
            f"- **Passed:** {passed} of {applicable} applicable rules",
        ]

        if failed:
            lines.append(f"- **Failed:** {failed} rule{'s' if failed != 1 else ''} require attention")
        if manual:
            lines.append(f"- **Manual review required:** {manual} rule{'s' if manual != 1 else ''}")

        fails = [r for r in report if r.get("status") == "FAIL"]
        if fails:
            lines += ["", "## Discrepancies", ""]
            for r in fails:
                lines.append(
                    f"- **R{r.get('rule_id', '?')} — {r.get('rule', '')}:** {r.get('message', '')}"
                )

        return "\n".join(lines)

    @staticmethod
    def _status_color(status: str) -> colors.Color:
        """Map rule status to a reportlab Color."""
        mapping: Dict[str, colors.Color] = {
            "PASS": colors.HexColor("#22c55e"),
            "FAIL": colors.HexColor("#ef4444"),
            "MANUAL": colors.HexColor("#f59e0b"),
            "NA": colors.HexColor("#9ca3af"),
        }
        return mapping.get(status.upper(), colors.black)

    def generate_pdf_report(self, data: Dict[str, Any], output_path: str) -> None:
        """
        Generates a TFL-branded, section-grouped PDF validation report with
        coloured status badges, elaborated messages, and a summary statistics table.
        """
        # Palette
        TFL_NAVY = colors.HexColor("#0019a8")
        TFL_LIGHT = colors.HexColor("#e8eaf6")
        C_PASS = colors.HexColor("#16a34a")
        C_FAIL = colors.HexColor("#dc2626")
        C_MANUAL = colors.HexColor("#d97706")
        C_NA = colors.HexColor("#6b7280")
        C_WHITE = colors.white
        C_LIGHT_ROW = colors.HexColor("#f8f9ff")
        C_BORDER = colors.HexColor("#d1d5db")

        STATUS_COLORS = {"PASS": C_PASS, "FAIL": C_FAIL, "MANUAL": C_MANUAL, "NA": C_NA}

        PAGE_W, PAGE_H = letter
        L_MARGIN = R_MARGIN = 0.65 * inch
        CONTENT_W = PAGE_W - L_MARGIN - R_MARGIN

        doc = SimpleDocTemplate(
            output_path,
            pagesize=letter,
            leftMargin=L_MARGIN,
            rightMargin=R_MARGIN,
            topMargin=0.65 * inch,
            bottomMargin=0.75 * inch,
        )
        styles = getSampleStyleSheet()

        # Custom styles
        title_style = ParagraphStyle(
            "ReportTitle", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=16,
            textColor=C_WHITE, leading=20,
        )
        subtitle_style = ParagraphStyle(
            "ReportSubtitle", parent=styles["Normal"],
            fontName="Helvetica", fontSize=9,
            textColor=colors.HexColor("#c7d2fe"), leading=13,
        )
        section_label_style = ParagraphStyle(
            "SectionLabel", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=10,
            textColor=C_WHITE,
        )
        rule_question_style = ParagraphStyle(
            "RuleQuestion", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=9,
            textColor=colors.HexColor("#111827"), leading=13,
        )
        rule_message_style = ParagraphStyle(
            "RuleMessage", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8,
            textColor=colors.HexColor("#374151"), leading=12,
            leftIndent=0,
        )
        field_label_style = ParagraphStyle(
            "FieldLabel", parent=styles["Normal"],
            fontName="Helvetica-Bold", fontSize=8,
            textColor=colors.HexColor("#374151"),
        )
        field_value_style = ParagraphStyle(
            "FieldValue", parent=styles["Normal"],
            fontName="Helvetica", fontSize=8,
            textColor=colors.HexColor("#111827"),
        )

        decision = data.get("decision", "N/A")
        extracted_app = (data.get("extracted_data") or {}).get("application") or {}
        applicant_name = extracted_app.get("full_name") or "Unknown Applicant"
        generated_on = _dt.now().strftime("%d/%m/%Y %H:%M")

        story = []

        # ── Header banner ────────────────────────────────────────────────────
        header_tbl = Table(
            [[
                Paragraph("TFL LARA Validation Report", title_style),
                Paragraph(
                    f"Applicant: <b>{applicant_name}</b><br/>Generated: {generated_on}",
                    subtitle_style,
                ),
            ]],
            colWidths=[CONTENT_W * 0.55, CONTENT_W * 0.45],
        )
        header_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), TFL_NAVY),
            ("TOPPADDING", (0, 0), (-1, -1), 14),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
            ("LEFTPADDING", (0, 0), (0, -1), 14),
            ("RIGHTPADDING", (-1, 0), (-1, -1), 14),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ]))
        story.append(header_tbl)
        story.append(Spacer(1, 6))

        # ── Decision banner ──────────────────────────────────────────────────
        dec_color = C_PASS if decision == "Approved" else C_FAIL if decision == "Rejected" else C_MANUAL
        dec_tbl = Table(
            [[Paragraph(f"Overall Decision: {decision.upper()}", ParagraphStyle(
                "DecBanner", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=13, textColor=C_WHITE,
            ))]],
            colWidths=[CONTENT_W],
        )
        dec_tbl.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), dec_color),
            ("TOPPADDING", (0, 0), (-1, -1), 10),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ("LEFTPADDING", (0, 0), (-1, -1), 14),
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
        ]))
        story.append(dec_tbl)
        story.append(Spacer(1, 14))

        # ── Extracted key fields (4-column grid) ────────────────────────────
        if extracted_app:
            story.append(Paragraph(
                "Extracted Applicant Details",
                ParagraphStyle("FieldsHeading", parent=styles["Normal"],
                               fontName="Helvetica-Bold", fontSize=10,
                               textColor=TFL_NAVY, spaceAfter=4),
            ))
            raw_fields = [
                ("Full Name", extracted_app.get("full_name")),
                ("Date of Birth", extracted_app.get("date_of_birth")),
                ("Nationality", extracted_app.get("nationality")),
                ("Area Applied For", extracted_app.get("area_applied_for")),
                ("Driving Licence Type", extracted_app.get("driving_licence_type")),
                ("Passport Type", extracted_app.get("passport_type")),
                ("Submitted Date", extracted_app.get("submitted_date")),
                ("HMRC Tax Code", extracted_app.get("hmrc_tax_code_value")),
                ("Address", extracted_app.get("address")),
                ("Licence Number", extracted_app.get("license_number")),
                ("Passport Number", extracted_app.get("passport_number")),
                ("DBS Method", extracted_app.get("dbs_application_method")),
            ]
            # Build 4-column rows: label | value | label | value
            grid_rows: list = []
            for i in range(0, len(raw_fields), 2):
                left_label, left_val = raw_fields[i]
                if i + 1 < len(raw_fields):
                    right_label, right_val = raw_fields[i + 1]
                else:
                    right_label, right_val = "", ""
                grid_rows.append([
                    Paragraph(left_label, field_label_style),
                    Paragraph(str(left_val) if left_val else "—", field_value_style),
                    Paragraph(right_label, field_label_style),
                    Paragraph(str(right_val) if right_val else "—", field_value_style),
                ])
            col_w = CONTENT_W / 4
            fields_tbl = Table(grid_rows, colWidths=[col_w * 0.9, col_w * 1.1, col_w * 0.9, col_w * 1.1])
            fields_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), C_LIGHT_ROW),
                ("ROWBACKGROUNDS", (0, 0), (-1, -1), [C_WHITE, C_LIGHT_ROW]),
                ("GRID", (0, 0), (-1, -1), 0.4, C_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]))
            story.append(fields_tbl)
            story.append(Spacer(1, 18))

        # ── Section-grouped rules ────────────────────────────────────────────
        rules_check = data.get("rules_check", [])
        sections_map = data.get("sections", {})

        sections_grouped: Dict[int, list] = defaultdict(list)
        for rule in rules_check:
            sections_grouped[rule.get("section", 0)].append(rule)

        for sec_num in sorted(sections_grouped.keys()):
            sec_label = sections_map.get(sec_num, sections_map.get(str(sec_num), f"Section {sec_num}"))

            # Section header row
            sec_hdr = Table(
                [[Paragraph(f"Section {sec_num}  |  {sec_label}", section_label_style)]],
                colWidths=[CONTENT_W],
            )
            sec_hdr.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), TFL_NAVY),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ]))
            story.append(sec_hdr)

            # Rules in this section
            rule_rows: list = []

            col_hdr_style = ParagraphStyle(
                "ColHdr", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=8, textColor=C_WHITE,
            )
            badge_label_style = ParagraphStyle(
                "BadgeLabel", parent=styles["Normal"],
                fontName="Helvetica-Bold", fontSize=8,
                textColor=C_WHITE, alignment=1,
            )

            # Column header
            rule_rows.append([
                Paragraph("Status", col_hdr_style),
                Paragraph("Rule / Question", col_hdr_style),
                Paragraph("Finding", col_hdr_style),
            ])

            for check in sections_grouped[sec_num]:
                status = (check.get("status") or "MANUAL").upper()
                rule_text = check.get("rule") or "N/A"
                msg = check.get("message") or ""
                st_color = STATUS_COLORS.get(status, C_NA)

                badge_cell = Table(
                    [[Paragraph(status, badge_label_style)]],
                    colWidths=[0.72 * inch],
                )
                badge_cell.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), st_color),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                ]))

                rule_rows.append([
                    badge_cell,
                    Paragraph(rule_text, rule_question_style),
                    Paragraph(msg, rule_message_style),
                ])

            STATUS_COL_W = 0.82 * inch
            RULE_COL_W = CONTENT_W * 0.35
            MSG_COL_W = CONTENT_W - STATUS_COL_W - RULE_COL_W
            rules_tbl = Table(
                rule_rows,
                colWidths=[STATUS_COL_W, RULE_COL_W, MSG_COL_W],
            )
            rules_tbl.setStyle(TableStyle([
                # Header row (index 0)
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#374151")),
                ("TEXTCOLOR", (0, 0), (-1, 0), C_WHITE),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                # Alternating row backgrounds (data rows start at index 1)
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [C_WHITE, C_LIGHT_ROW]),
                ("GRID", (0, 0), (-1, -1), 0.4, C_BORDER),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("ALIGN", (0, 0), (0, -1), "CENTER"),
            ]))
            story.append(rules_tbl)
            story.append(Spacer(1, 12))

        # ── Summary statistics ───────────────────────────────────────────────
        if rules_check:
            story.append(Spacer(1, 4))
            story.append(Paragraph(
                "Validation Summary",
                ParagraphStyle("SummaryHdr", parent=styles["Normal"],
                               fontName="Helvetica-Bold", fontSize=10,
                               textColor=TFL_NAVY, spaceAfter=4),
            ))
            counts = Counter(r.get("status", "MANUAL") for r in rules_check)
            summary_data = [
                [
                    Paragraph("Total Rules", ParagraphStyle("SH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=C_WHITE, alignment=1)),
                    Paragraph("PASS", ParagraphStyle("SH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=C_WHITE, alignment=1)),
                    Paragraph("FAIL", ParagraphStyle("SH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=C_WHITE, alignment=1)),
                    Paragraph("MANUAL", ParagraphStyle("SH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=C_WHITE, alignment=1)),
                    Paragraph("N/A", ParagraphStyle("SH", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=C_WHITE, alignment=1)),
                ],
                [
                    Paragraph(str(len(rules_check)), ParagraphStyle("SV_tot", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, alignment=1)),
                    Paragraph(str(counts.get("PASS", 0)), ParagraphStyle("SV_pass", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=C_PASS, alignment=1)),
                    Paragraph(str(counts.get("FAIL", 0)), ParagraphStyle("SV_fail", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=C_FAIL, alignment=1)),
                    Paragraph(str(counts.get("MANUAL", 0)), ParagraphStyle("SV_man", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=C_MANUAL, alignment=1)),
                    Paragraph(str(counts.get("NA", 0)), ParagraphStyle("SV_na", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=C_NA, alignment=1)),
                ],
            ]
            sum_col_w = CONTENT_W / 5
            sum_tbl = Table(summary_data, colWidths=[sum_col_w] * 5)
            sum_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#374151")),
                ("BACKGROUND", (0, 1), (-1, 1), C_LIGHT_ROW),
                ("GRID", (0, 0), (-1, -1), 0.5, C_BORDER),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]))
            story.append(sum_tbl)

        # ── Page number footer ───────────────────────────────────────────────
        def _footer(canvas: Any, doc: Any) -> None:
            canvas.saveState()
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(colors.HexColor("#9ca3af"))
            canvas.drawString(L_MARGIN, 0.45 * inch, "TFL LARA Validation Report — CONFIDENTIAL")
            canvas.drawRightString(
                PAGE_W - R_MARGIN, 0.45 * inch,
                f"Page {doc.page}",
            )
            canvas.restoreState()

        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        logger.info(f"PDF report generated at: {output_path}")


@lru_cache(maxsize=None)
def get_lara_engine() -> LaraEngine:
    return LaraEngine()
