import os
import logging
import json
import asyncio
from collections import Counter, defaultdict
from functools import lru_cache
from typing import List, Dict, Any

from .adobe_ocr import get_ocr_service
from .gemini_service import model
from .validation_service import validate_application
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

logger = logging.getLogger(__name__)

# Global in-memory status store
lara_statuses: Dict[int, str] = {}


class LaraEngine:
    def __init__(self):
        self.ocr_service = get_ocr_service()

    async def process_full_validation(
        self, application_id: int, application_form_path: str, supporting_docs_paths: List[str]
    ) -> Dict[str, Any]:
        """
        Runs the full LARA validation pipeline:
        1. Adobe OCR extraction on all documents.
        2. Gemini field extraction + semantic rule evaluation.
        3. Python deterministic rule engine overrides Gemini's decision.
        4. PDF report generation.
        """
        self._set_status(application_id, "Starting LARA validation pipeline...")
        logger.info(f"Starting full LARA validation process for app {application_id}...")

        # 1. Extract text from all documents using Adobe OCR (sequential to avoid SDK threading bugs)
        extracted_texts = []
        all_file_paths = [application_form_path] + supporting_docs_paths

        for i, path in enumerate(all_file_paths):
            doc_label = "Application Form" if i == 0 else f"Supporting Document {i}"
            self._set_status(application_id, f"Extracting text from {doc_label}...")
            try:
                text = await asyncio.to_thread(self.ocr_service.extract_text, path)
                extracted_texts.append(text)
                self._save_ocr_log(path, text)
            except Exception as e:
                logger.error(f"Error during Adobe OCR extraction on {path}: {e}")
                self._set_status(application_id, f"Error: Extraction failed for {doc_label}")
                raise

        app_text = extracted_texts[0]
        proofs_text = "\n\n--- NEXT DOCUMENT ---\n\n".join(extracted_texts[1:])

        # 2. Gemini extraction + semantic rule evaluation
        self._set_status(application_id, "Performing AI field extraction and semantic validation...")
        analysis_result = await self.analyze_with_gemini(app_text, proofs_text)

        # 3. Python deterministic rule engine overrides Gemini's decision
        python_validation = validate_application(
            extracted_data=analysis_result.get("extracted_data", {}),
            gemini_rules_check=analysis_result.get("rules_check", []),
        )
        analysis_result["decision"] = python_validation["decision"]
        analysis_result["rules_check"] = python_validation["report"]
        analysis_result["sections"] = python_validation["sections"]

        # 4. Generate PDF report
        self._set_status(application_id, "Generating final PDF validation report...")
        base, _ = os.path.splitext(application_form_path)
        report_pdf_path = f"{base}_validation_report.pdf"
        self.generate_pdf_report(analysis_result, report_pdf_path)

        self._set_status(application_id, "Validation complete!")
        return {
            "summary": analysis_result.get("markdown_summary", ""),
            "decision": analysis_result.get("decision", "Review"),
            "report_pdf_path": report_pdf_path,
            "data": analysis_result,
        }

    def _set_status(self, application_id: int, message: str) -> None:
        lara_statuses[application_id] = message
        logger.info(f"App {application_id} Status: {message}")

    def _save_ocr_log(self, original_path: str, text: str) -> None:
        try:
            log_path = original_path.replace(".pdf", ".ocr.txt")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(text)
            logger.info(f"Saved OCR log to: {log_path}")
        except Exception as e:
            logger.error(f"Failed to save OCR log for {original_path}: {e}")

    async def analyze_with_gemini(self, app_text: str, proofs_text: str) -> Dict[str, Any]:
        """
        Sends aggregate text to Gemini for field extraction and semantic rule evaluation.
        The Python rule engine will override Gemini's decision — Gemini's rules_check is
        used only as a fallback for ambiguous cross-document semantic checks.
        """
        prompt = f"""
You are an expert TfL LARA PHV driver licence validator.

CONTEXT:
Validate a primary Application Form against Supporting Evidence documents for a PHV driver licence.

PRIMARY APPLICATION FORM TEXT:
{app_text}

SUPPORTING EVIDENCE TEXT:
{proofs_text}

EXTRACTION MANDATE:
Extract all available fields into extracted_data.application:
  full_name, date_of_birth, address, nationality,
  area_applied_for ("All London" or "Suburban"),
  submitted_date, mandatory_questions_met (bool),
  supporting_docs_list (array of declared doc types),
  photo_provided (bool), min_age_declaration,
  driving_licence_type ("DVLA" or "EEA" or other),
  passport_nationality, passport_type ("UK" or "EEA" or other),
  lived_abroad_3months_10yrs (bool),
  tph205_declared (bool), certificate_good_conduct,
  dbs_application_method, dbs_exempt (bool),
  hmrc_applicable (bool — true if the applicant answers YES to holding or recently holding a PHV/taxi licence; false for first-time applicants),
  hmrc_tax_code_provided (bool), hmrc_tax_code_value,
  medical_exempt (bool), medical_exemption_reason,
  study_option_area, license_number, license_issue_date,
  license_expiry_date, passport_number, passport_expiry_date,
  address_proof_date, address_proof_issuer

IMPORTANT passport_type rule: if the passport shows nationality "BRITISH CITIZEN" or issuing state "GBR" or "United Kingdom", set passport_type to "UK". If EEA member state, set to "EEA". Only set "other" if neither UK nor EEA.
IMPORTANT driving_licence_type rule: if the licence is issued by DVLA (Great Britain/UK), set driving_licence_type to "DVLA". If issued by an EEA authority, set to "EEA".

Also extract extracted_data.evidence as an array of objects, one per physical document found in the evidence text.
Use these exact type labels where applicable: "passport", "driving licence", "dbs certificate", "birth certificate", "water bill", "utility bill", "tph205".
  {{ "type": "<document type>", "fields": {{ "full_name": "...", "date_of_birth": "...", ... }} }}

RULE EVALUATION MANDATE:
Evaluate all 23 TfL LARA rules and return rules_check as a list:
  section (int 1-9), rule_id (int 1-23), rule (string), status ("PASS"|"FAIL"|"MANUAL"|"NA"), message (string)

Rule IDs and sections:
S1: 1-Application Received (R1-R7), S2: 2-Photograph (R8), S3: 3-Driver Licence (R9-R10),
S4: 4-Leave Status Check (R11-R13), S5: 5-Living & Working Check (R14-R16),
S6: 6-DBS Check (R17-R18), S7: 7-HMRC (R19-R20),
S8: 8-Medical Declaration (R21-R22), S9: 9-Knowledge (R23)

OUTPUT FORMAT:
Return ONLY a JSON object with this exact structure:
{{
    "decision": "Approved" | "Review" | "Rejected",
    "markdown_summary": "Concise markdown report with ## Key Findings and ## Discrepancies sections.",
    "extracted_data": {{
        "application": {{ ... all extracted fields above ... }},
        "evidence": [ {{ "type": "...", "fields": {{...}} }}, ... ]
    }},
    "rules_check": [
        {{ "section": 1, "rule_id": 1, "rule": "...", "status": "PASS", "message": "..." }},
        ...
    ]
}}
"""
        try:
            response = model.generate_content(prompt)
            text_response = response.text.strip()

            if "```json" in text_response:
                text_response = text_response.split("```json")[1].split("```")[0].strip()
            elif "```" in text_response:
                text_response = text_response.split("```")[1].split("```")[0].strip()

            return json.loads(text_response)
        except json.JSONDecodeError as e:
            logger.error(f"Gemini returned malformed JSON — falling back to manual review: {e}")
            return {
                "decision": "Review",
                "markdown_summary": "AI returned malformed response. Please review documents manually.",
                "extracted_data": {},
                "rules_check": [],
            }
        except Exception:
            logger.exception("Gemini analysis failed unexpectedly — falling back to manual review")
            return {
                "decision": "Review",
                "markdown_summary": "AI analysis unavailable. Please review documents manually.",
                "extracted_data": {},
                "rules_check": [],
            }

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
        Generates a TfL-branded, section-grouped PDF validation report with
        coloured status badges, elaborated messages, and a summary statistics table.
        """
        from datetime import datetime as _dt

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
        STATUS_HEX = {"PASS": "#16a34a", "FAIL": "#dc2626", "MANUAL": "#d97706", "NA": "#6b7280"}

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
                Paragraph("TfL LARA Validation Report", title_style),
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
            # Column header
            rule_rows.append([
                Paragraph("Status", ParagraphStyle(
                    "ColHdr", parent=styles["Normal"],
                    fontName="Helvetica-Bold", fontSize=8, textColor=C_WHITE,
                )),
                Paragraph("Rule / Question", ParagraphStyle(
                    "ColHdr", parent=styles["Normal"],
                    fontName="Helvetica-Bold", fontSize=8, textColor=C_WHITE,
                )),
                Paragraph("Finding", ParagraphStyle(
                    "ColHdr", parent=styles["Normal"],
                    fontName="Helvetica-Bold", fontSize=8, textColor=C_WHITE,
                )),
            ])

            for check in sections_grouped[sec_num]:
                status = (check.get("status") or "MANUAL").upper()
                rule_text = check.get("rule") or "N/A"
                msg = check.get("message") or ""
                st_hex = STATUS_HEX.get(status, "#6b7280")
                st_color = STATUS_COLORS.get(status, C_NA)

                badge_style = ParagraphStyle(
                    f"Badge_{status}", parent=styles["Normal"],
                    fontName="Helvetica-Bold", fontSize=8,
                    textColor=C_WHITE, alignment=1,
                )
                badge_cell = Table(
                    [[Paragraph(status, badge_style)]],
                    colWidths=[0.72 * inch],
                )
                badge_cell.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), st_color),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                    ("LEFTPADDING", (0, 0), (-1, -1), 2),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                    ("ROUNDEDCORNERS", [3, 3, 3, 3]),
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
            canvas.drawString(L_MARGIN, 0.45 * inch, "TfL LARA Validation Report — CONFIDENTIAL")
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
