import os
import logging
import json
import asyncio
from typing import List, Dict, Any
from .adobe_ocr import get_ocr_service
from .gemini_service import model
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

logger = logging.getLogger(__name__)

# Global in-memory status store
lara_statuses: Dict[int, str] = {}

class LaraEngine:
    def __init__(self):
        self.ocr_service = get_ocr_service()

    async def process_full_validation(self, application_id: int, application_form_path: str, supporting_docs_paths: List[str]) -> Dict[str, Any]:
        """
        Runs the full LARA validation pipeline:
        1. Adobe OCR extraction on all documents.
        2. Gemini semantic analysis and cross-validation.
        3. Report generation.
        """
        self._set_status(application_id, "Starting LARA validation pipeline...")
        logger.info(f"Starting full LARA validation process for app {application_id}...")

        # 1. Extract text from all documents using Adobe OCR
        # We run them sequentially to avoid Adobe SDK threading bugs
        extracted_texts = []
        all_file_paths = [application_form_path] + supporting_docs_paths
        
        for i, path in enumerate(all_file_paths):
            doc_label = "Application Form" if i == 0 else f"Supporting Document {i}"
            self._set_status(application_id, f"Extracting text from {doc_label}...")
            
            try:
                # We can still use to_thread so we don't block the main event loop
                text = await asyncio.to_thread(self.ocr_service.extract_text, path)
                extracted_texts.append(text)
                
                # Save OCR Log
                self._save_ocr_log(path, text)
            except Exception as e:
                logger.error(f"Error during Adobe OCR extraction on {path}: {e}")
                self._set_status(application_id, f"Error: Extraction failed for {doc_label}")
                raise

        # Separate application text from proof texts
        app_text = extracted_texts[0]
        proofs_text = "\n\n--- NEXT DOCUMENT ---\n\n".join(extracted_texts[1:])

        # 2. Gemini Analysis
        self._set_status(application_id, "Performing AI Semantic Validation & rules cross-referencing...")
        analysis_result = await self.analyze_with_gemini(app_text, proofs_text)
        
        # 3. Generate PDF Report path
        self._set_status(application_id, "Generating final PDF validation report...")
        report_pdf_path = application_form_path.replace(".pdf", "_validation_report.pdf")
        self.generate_pdf_report(analysis_result, report_pdf_path)

        self._set_status(application_id, "Validation complete!")
        return {
            "summary": analysis_result.get("markdown_summary", ""),
            "decision": analysis_result.get("decision", "REVIEW"),
            "report_pdf_path": report_pdf_path,
            "data": analysis_result
        }

    def _set_status(self, application_id: int, message: str):
        lara_statuses[application_id] = message
        logger.info(f"App {application_id} Status: {message}")

    def _save_ocr_log(self, original_path: str, text: str):
        try:
            log_path = original_path.replace(".pdf", ".ocr.txt")
            with open(log_path, "w", encoding="utf-8") as f:
                f.write(text)
            logger.info(f"Saved OCR log to: {log_path}")
        except Exception as e:
            logger.error(f"Failed to save OCR log for {original_path}: {e}")

    async def analyze_with_gemini(self, app_text: str, proofs_text: str) -> Dict[str, Any]:
        """
        Sends aggregate text to Gemini for cross-document validation.
        """
        prompt = f"""
        You are an expert UK Taxi Licensing (LARA) Document Validator.
        Your task is to validate a primary 'Application Form' against several 'Supporting Evidence' documents.

        CONTEXT:
        The Supporting Evidence may contain multiple documents (Driving License, Passport, Utility Bills, etc.), 
        sometimes merged into a single text stream.

        PRIMARY APPLICATION FORM TEXT:
        {app_text}

        SUPPORTING EVIDENCE TEXT:
        {proofs_text}

        GOAL:
        1. Identify the types of supporting documents provided.
        2. Extract key data points (Name, Address, License Number, DOB, etc.) from both sources.
        3. Compare the Application Form data against the Supporting Evidence.
        4. Validate against UK rules:
           - Driving License >= 3 years old.
           - Documents not expired.
           - Address matches proof.
           - Identity matches.

        OUTPUT FORMAT:
        Return ONLY a JSON object with the following structure:
        {{
            "decision": "Approved" | "Review" | "Rejected",
            "markdown_summary": "A concise markdown report with ## Alignments and ## Discrepancies sections.",
            "extracted_data": {{
                "application": {{ ... extracted fields ... }},
                "evidence": [ {{ "type": "...", "fields": {{...}} }}, ... ]
            }},
            "rules_check": [
                {{ "rule": "...", "status": "PASS" | "FAIL" | "REVIEW", "message": "..." }}
            ]
        }}
        """

        try:
            response = model.generate_content(prompt)
            text_response = response.text.strip()
            
            # Extract JSON
            if "```json" in text_response:
                text_response = text_response.split("```json")[1].split("```")[0].strip()
            elif "```" in text_response:
                text_response = text_response.split("```")[1].split("```")[0].strip()

            return json.loads(text_response)
        except Exception as e:
            logger.error(f"Gemini analysis failed: {e}")
            return {
                "decision": "Review",
                "markdown_summary": "Error during AI analysis. Please check documents manually.",
                "rules_check": []
            }

    def generate_pdf_report(self, data: Dict[str, Any], output_path: str):
        """
        Generates a professional PDF report using reportlab.
        """
        doc = SimpleDocTemplate(output_path, pagesize=letter)
        styles = getSampleStyleSheet()
        story = []

        # Title
        story.append(Paragraph("LARA Document Validation Report", styles['Title']))
        story.append(Spacer(1, 12))

        # Status
        status_style = ParagraphStyle(
            'StatusStyle',
            parent=styles['Heading2'],
            textColor=colors.green if data.get('decision') == 'Approved' else colors.red
        )
        story.append(Paragraph(f"Decision: {data.get('decision', 'N/A')}", status_style))
        story.append(Spacer(1, 12))

        # Markdown Summary (simplified rendering for PDF)
        story.append(Paragraph("Validation Summary", styles['Heading2']))
        summary_text = data.get('markdown_summary', '').replace('##', '').replace('*', '')
        for line in summary_text.split('\n'):
            if line.strip():
                story.append(Paragraph(line, styles['Normal']))
        
        story.append(Spacer(1, 12))

        # Rules Check Section (Point-by-point instead of Table)
        story.append(Paragraph("Detailed Rules Check", styles['Heading2']))
        story.append(Spacer(1, 6))

        for check in data.get('rules_check', []):
            rule_text = f"<b>Rule:</b> {check.get('rule', 'N/A')}"
            status = check.get('status', 'REVIEW')
            msg = check.get('message', '')
            
            # Color coding for status
            status_color = "#22c55e" if status == "PASS" else "#ef4444" if status == "FAIL" else "#f59e0b"
            status_html = f"<font color='{status_color}'><b>[{status}]</b></font>"
            
            story.append(Paragraph(f"{status_html} {rule_text}", styles['Normal']))
            if msg:
                story.append(Paragraph(f"<i>Details:</i> {msg}", ParagraphStyle('DetailStyle', parent=styles['Normal'], leftIndent=20, fontSize=9)))
            
            story.append(Spacer(1, 8))

        doc.build(story)
        logger.info(f"PDF report generated at: {output_path}")

_lara_engine = None

def get_lara_engine():
    global _lara_engine
    if _lara_engine is None:
        _lara_engine = LaraEngine()
    return _lara_engine
