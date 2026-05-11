from __future__ import annotations

import asyncio
import json
import logging
import os
import re

import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))

# Allow overriding the model via env var.
# gemini-2.0-flash has no free tier (limit=0). gemini-2.5-flash-lite is the current
# free-tier-eligible replacement; override with GEMINI_MODEL for paid plans.
_MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")

# Force JSON output and temperature=0 for deterministic, reproducible extractions.
# Without temperature=0, Gemini samples probabilistically — identical documents can
# produce different field values across runs, causing the Python rule engine to reach
# different outcomes and scores each time.
JSON_GENERATION_CONFIG = genai.GenerationConfig(
    response_mime_type="application/json",
    temperature=0,
)

model = genai.GenerativeModel(_MODEL_NAME)


def _read_file(path: str) -> bytes:
    """Read file bytes — runs in a thread pool to avoid blocking the event loop."""
    with open(path, "rb") as f:
        return f.read()


async def extract_application_form(pdf_path: str) -> dict:
    """
    Send the application form PDF directly to Gemini Vision.
    Returns a flat dict of all application fields, or {} on failure (rules degrade to MANUAL).
    """
    if not os.path.exists(pdf_path):
        logger.error("Application form PDF not found: %s", pdf_path)
        return {}

    doc_data = await asyncio.to_thread(_read_file, pdf_path)

    prompt = """You are a TfL PHV licence application data extractor.
Analyse this application form PDF and extract every field listed below into a single flat JSON object.

Fields to extract (use exactly these key names):
  full_name              - applicant's full legal name
  date_of_birth          - YYYY-MM-DD format
  address                - full postal address
  nationality            - stated nationality
  area_applied_for       - MUST be exactly "All London" or "Suburban" (null if absent)
  submitted_date         - YYYY-MM-DD format
  mandatory_questions_met - boolean (true if applicant answered yes to all mandatory questions)
  supporting_docs_list   - array of document type strings the applicant declared they are submitting
  photo_provided         - boolean (true if a photograph is declared/attached)
  driving_licence_type   - "DVLA" if UK/GB issued, "EEA" if EEA-issued, otherwise "other"
  passport_nationality   - nationality as shown on passport
  passport_type          - "UK" if passport is British/GBR/United Kingdom, "EEA" if EEA member state, "other" otherwise
  lived_abroad_3months_10yrs - boolean (true if applicant declares living abroad 3+ months in last 10 years)
  certificate_good_conduct   - string description if provided, otherwise null
  dbs_application_method - how the DBS check was applied for (e.g. "TfL online", "post"), null if absent
  dbs_exempt             - boolean (true if applicant claims DBS exemption)
  hmrc_applicable        - boolean (true if applicant states they currently hold or recently held a PHV/taxi licence; false for first-time applicants)
  hmrc_tax_code_provided - boolean (true if a code is present)
  hmrc_tax_code_value    - the 9-character alphanumeric code string, null if absent
  medical_exempt         - boolean or null: true if applicant explicitly answers Yes to being exempt from providing the medical declaration form; false if applicant explicitly answers No; null if the question is not present or not answered on this form. IMPORTANT: the presence of a "TPH204 Medical Declaration" or any medical declaration as a supporting document means the applicant is NOT exempt (they are providing the form because they are required to) — do NOT set this to true based on a medical document being listed
  medical_exemption_reason - reason string if exempt, otherwise null
  license_number         - DVLA driving licence number
  license_issue_date     - YYYY-MM-DD format — use field 4b (date entitlement to drive category first granted), NOT field 4a (photocard print/issue date)
  license_expiry_date    - YYYY-MM-DD format
  passport_number        - passport document number
  passport_expiry_date   - YYYY-MM-DD format
  address_proof_date     - YYYY-MM-DD format of address proof document
  address_proof_issuer   - issuer of address proof document
  personal_section_supporting_doc        - exact document name declared as supporting evidence in the Personal Details section (e.g. "Driver Photograph")
  driving_licence_section_supporting_doc - exact document name declared as supporting evidence in the Driving Licence Details section (e.g. "Driving Licence Attachment")
  leave_status_section_supporting_doc    - exact document name declared as supporting evidence in the Leave Status Details section (e.g. "Water Bill", "Doctor Bill", "Bank Statement")
  criminal_record_section_supporting_doc - exact document name declared as supporting evidence in the Criminal Record Check Details section (e.g. "DBS Certificate Disclosure", "DBS Enhanced Disclosure")
  dvla_share_code                - the applicant's DVLA share code string (null if absent)
  topo_exempt                    - boolean or null: true if applicant explicitly answers Yes to TOPO exemption; false if applicant explicitly answers No; null if the TOPO exemption question is not present or not answered on this form
  topo_exemption_reason          - reason string if exempt from TOPO assessment, otherwise null
  seru_exempt                    - boolean or null: true if applicant explicitly answers Yes to SERU exemption; false if applicant explicitly answers No; null if the SERU exemption question is not present or not answered on this form
  seru_exemption_reason          - reason string if exempt from SERU assessment, otherwise null
  elt_exempt                     - boolean or null: true if applicant explicitly answers Yes to ELT/English Language Test exemption; false if applicant explicitly answers No; null if the ELT exemption question is not present or not answered on this form
  elt_exemption_reason           - reason string if exempt from ELT assessment, otherwise null
  dbs_update_service_subscription - how the applicant confirmed their DBS Update Service subscription (string, e.g. "registered", "subscription confirmed"), null if absent
  elr_evidence_provided          - boolean (true if applicant declares or attaches English language requirement evidence)

Rules:
- If a passport shows "BRITISH CITIZEN", "GBR", or "United Kingdom" as issuing state, set passport_type to "UK".
- If the driving licence is issued by DVLA (Great Britain/Northern Ireland), set driving_licence_type to "DVLA".
- Use null for any field not found. Return ONLY valid JSON with no markdown fences."""

    try:
        response = await asyncio.to_thread(
            model.generate_content,
            [{"mime_type": "application/pdf", "data": doc_data}, prompt],
            generation_config=JSON_GENERATION_CONFIG,
        )
        text_response = response.text.strip()
        if "```json" in text_response:
            text_response = text_response.split("```json")[1].split("```")[0].strip()
        elif "```" in text_response:
            text_response = text_response.split("```")[1].split("```")[0].strip()
        if not text_response.startswith("{"):
            match = re.search(r"\{.*\}", text_response, re.DOTALL)
            if match:
                text_response = match.group(0)
        return json.loads(text_response)
    except json.JSONDecodeError as exc:
        raw = response.text[:500] if "response" in dir() else "<no response>"
        logger.error("extract_application_form: non-JSON from Gemini for %s: %s | raw: %s", pdf_path, exc, raw)
        return {}
    except Exception as exc:
        logger.error("extract_application_form: failed for %s: %s", pdf_path, exc)
        return {}


async def extract_evidence_document(pdf_path: str) -> list[dict]:
    """
    Send a supporting document PDF directly to Gemini Vision.
    The PDF may be a multi-document bundle (one document per page / section).
    Returns a list of {"type": str, "fields": {...}} dicts — one entry per document found.
    Returns [{"type": "unknown", "fields": {}}] on failure so callers always get a list.
    """
    if not os.path.exists(pdf_path):
        logger.error("Evidence document PDF not found: %s", pdf_path)
        return [{"type": "unknown", "fields": {}}]

    doc_data = await asyncio.to_thread(_read_file, pdf_path)

    prompt = """You are a TfL PHV licence document analyser.
This PDF may contain ONE document or MULTIPLE documents (one per page or section).

Identify EVERY distinct document present and extract identity fields from each one.

Use ONLY these exact type labels for each document (choose the best match):
  passport, driving licence, dbs certificate, birth certificate,
  utility bill, water bill, electricity bill, council tax, bank statement,
  tph205, certificate of good conduct

Return ONLY a valid JSON array (no markdown fences). Each element must have this exact shape:
{
  "type": "<one of the labels above>",
  "fields": {
    "full_name": "<full legal name as shown, or null>",
    "date_of_birth": "<YYYY-MM-DD or null>",
    "doc_number": "<document/reference number or null>",
    "expiry_date": "<YYYY-MM-DD or null>",
    "issue_date_4a": "<YYYY-MM-DD or null — driving licences only: field 4a, the date the current photocard was printed/issued>",
    "issue_date_4b": "<YYYY-MM-DD or null — driving licences only: field 4b, the date the entitlement to drive the category was first granted (i.e. when they originally passed their test)>",
    "issuer": "<issuing authority or null>",
    "address": "<full address if shown, or null>",
    "nationality": "<nationality if shown, or null>"
  }
}

If only one document is present, return a single-element array.
Use null for any field not present on the document.
Return the array starting with [ and ending with ] — no outer object wrapper."""

    try:
        response = await asyncio.to_thread(
            model.generate_content,
            [{"mime_type": "application/pdf", "data": doc_data}, prompt],
            generation_config=JSON_GENERATION_CONFIG,
        )
        text_response = response.text.strip()
        if "```json" in text_response:
            text_response = text_response.split("```json")[1].split("```")[0].strip()
        elif "```" in text_response:
            text_response = text_response.split("```")[1].split("```")[0].strip()
        # Handle case where Gemini wraps the array in an object e.g. {"documents": [...]}
        if not text_response.startswith("["):
            arr_match = re.search(r"\[.*\]", text_response, re.DOTALL)
            if arr_match:
                text_response = arr_match.group(0)
        parsed = json.loads(text_response)
        # Normalise: if Gemini returned a single object instead of an array, wrap it
        if isinstance(parsed, dict):
            parsed = [parsed]
        # Ensure every entry has the expected shape
        result: list[dict] = []
        for entry in parsed:
            if not isinstance(entry, dict):
                continue
            if "fields" not in entry:
                entry["fields"] = {}
            if "type" not in entry:
                entry["type"] = "unknown"
            result.append(entry)
        return result if result else [{"type": "unknown", "fields": {}}]
    except json.JSONDecodeError as exc:
        raw = response.text[:500] if "response" in dir() else "<no response>"
        logger.error("extract_evidence_document: non-JSON from Gemini for %s: %s | raw: %s", pdf_path, exc, raw)
        return [{"type": "unknown", "fields": {}}]
    except Exception as exc:
        logger.error("extract_evidence_document: failed for %s: %s", pdf_path, exc)
        return [{"type": "unknown", "fields": {}}]


async def extract_document_info(file_path: str, document_type: str) -> dict:
    """Extract structured data from a document using Gemini AI."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    doc_data = await asyncio.to_thread(_read_file, file_path)

    prompt = f"""
    You are a professional document analysis agent.
    Analyze the following {document_type} and extract relevant information in JSON format.

    For a 'License': extract 'license_number', 'expiry_date', 'issue_date', 'date_of_birth', 'full_name'.
    For a 'Passport': extract 'passport_number', 'expiry_date', 'date_of_birth', 'nationality', 'full_name'.
    For an 'AddressProof': extract 'document_date', 'address', 'full_name', 'issuer'.
    For an 'ApplicationForm': extract 'full_name', 'date_of_birth', 'address', 'license_number', 'passport_number'.

    Return ONLY valid JSON.
    """

    mime_type = "image/jpeg"
    if file_path.endswith(".pdf"):
        mime_type = "application/pdf"
    elif file_path.endswith(".png"):
        mime_type = "image/png"

    try:
        response = await asyncio.to_thread(
            model.generate_content,
            [prompt, {"mime_type": mime_type, "data": doc_data}],
            generation_config=JSON_GENERATION_CONFIG,
        )

        text_response = response.text.strip()

        # Strip markdown code fences if the model ignores response_mime_type.
        if "```json" in text_response:
            text_response = text_response.split("```json")[1].split("```")[0].strip()
        elif "```" in text_response:
            text_response = text_response.split("```")[1].split("```")[0].strip()

        # Fallback: extract the first {...} block in case of surrounding prose.
        if not text_response.startswith("{"):
            match = re.search(r"\{.*\}", text_response, re.DOTALL)
            if match:
                text_response = match.group(0)

        return json.loads(text_response)
    except json.JSONDecodeError as exc:
        logger.error(
            "Gemini returned non-JSON for %s (%s): %s | raw: %.500s",
            file_path,
            document_type,
            exc,
            response.text if "response" in dir() else "<no response>",
        )
        return {"error": "Failed to parse Gemini response as JSON"}
    except Exception as exc:
        logger.error("Gemini extraction failed for %s (%s): %s", file_path, document_type, exc)
        return {"error": str(exc)}
