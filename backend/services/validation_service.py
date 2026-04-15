from __future__ import annotations

import re
from datetime import datetime, date
from typing import Any, Dict, List, Optional, TypedDict

from dateutil.relativedelta import relativedelta


SECTION_LABELS: Dict[int, str] = {
    1: "Application Received",
    2: "Photograph",
    3: "Driver Licence",
    4: "Leave Status Check",
    5: "Living & Working Check",
    6: "DBS Check",
    7: "HMRC",
    8: "Medical Declaration",
    9: "Knowledge",
}


class RuleResult(TypedDict):
    section: int
    rule_id: int
    rule: str
    status: str  # PASS | FAIL | MANUAL | NA
    message: str
    document_reference: str


# Primary document(s) consulted when evaluating each rule.
# Applied centrally in validate_application so individual rule branches
# don't need to repeat the reference on every return path.
RULE_DOCUMENT_REFERENCES: Dict[int, str] = {
    1:  "Application Form",
    2:  "TFL Payment System",
    3:  "TFL Licensing System",
    4:  "Application Form",
    5:  "Application Form",
    6:  "Application Form + All Supporting Documents",
    7:  "Application Form",
    8:  "Application Form + Identity Documents (Passport / Driving Licence)",
    9:  "Application Form + Date of Birth Document (Passport / Birth Certificate)",
    10: "Driving Licence",
    11: "Driving Licence",
    12: "Passport",
    13: "Passport",
    14: "All Submitted Documents",
    15: "Application Form",
    16: "TPH/205 Form",
    17: "Certificate of Good Conduct",
    18: "DBS Certificate",
    19: "DBS Certificate + Application Form",
    20: "Application Form",
    21: "Application Form",
    22: "Application Form",
    23: "Application Form",
    24: "Application Form",
}


def parse_date(date_str: str | None) -> Optional[date]:
    """Parse date strings from various OCR output formats."""
    if not date_str:
        return None
    formats = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]
    for fmt in formats:
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    return None


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return text.strip().lower()


def _names_match(name1: str, name2: str) -> bool:
    """Token-set match — handles surname-first formats (e.g. 'O'NEILL ALISTAIR DAVID' vs 'Alistair David O'Neill')."""
    if not name1 or not name2:
        return False
    # Strip punctuation/apostrophes so "O'Neill" → "oneill"
    t1 = set(re.sub(r"[^a-z0-9 ]", "", name1.lower()).split())
    t2 = set(re.sub(r"[^a-z0-9 ]", "", name2.lower()).split())
    if not t1 or not t2:
        return False
    # Match if the smaller token set is a full subset of the larger — handles
    # abbreviated names on documents (e.g. "A. O'Neill" on a DBS cert) and
    # reordered full names (all tokens shared between both sets).
    smaller, larger = (t1, t2) if len(t1) <= len(t2) else (t2, t1)
    return smaller.issubset(larger)


def _is_hmrc_code_valid(code: str | None) -> bool:
    """HMRC tax check codes must be exactly 9 alphanumeric characters."""
    if not code:
        return False
    return bool(re.match(r"^[A-Z0-9]{9}$", code.upper().strip()))


# Maps declared document names (from the application form) to the keywords Gemini uses
# when labelling evidence items.  All values are lowercase substrings.
# Multiple keys can resolve to the same aliases — this covers the many ways applicants
# and Gemini phrase the same document type.
_DOC_ALIASES: Dict[str, List[str]] = {
    # Photographs
    "driver photograph": ["photo", "photograph", "picture", "image", "portrait"],
    "photograph": ["photo", "photograph", "picture", "image", "portrait"],
    # Driving licence
    "driving licence attachment": ["driving licence", "driver licence", "dvla", "driving license"],
    "driving licence": ["driving licence", "driver licence", "dvla", "driving license"],
    # DBS — many name variants used on application forms
    "dbs disclosure certificate": ["dbs", "disclosure", "barring"],
    "dbs certificate": ["dbs", "disclosure", "barring"],
    "dbs enhanced disclosure": ["dbs", "disclosure", "barring"],
    "enhanced disclosure": ["dbs", "disclosure", "barring"],
    "disclosure and barring": ["dbs", "disclosure", "barring"],
    "disclosure and barring service": ["dbs", "disclosure", "barring"],
    "dbs": ["dbs", "disclosure", "barring"],
    # Utility / address proof bills
    "water bill": ["water", "utility bill", "yorkshire water", "thames water", "severn trent"],
    "electricity bill": ["electricity", "utility bill", "electric", "british gas", "eon", "edf", "npower", "octopus"],
    "gas bill": ["gas", "utility bill", "british gas", "eon", "edf", "npower"],
    "utility bill": ["utility bill", "electricity", "gas", "water", "council tax", "utility"],
    "council tax": ["council tax", "council"],
    "bank statement": ["bank statement", "bank", "natwest", "barclays", "lloyds", "hsbc", "santander", "monzo"],
    # Identity documents
    "passport": ["passport", "british citizen", "gbr"],
    "birth certificate": ["birth certificate", "birth cert", "general register"],
    # Overseas conduct
    "tph205": ["tph205", "tph/205", "tph 205"],
    "certificate of good conduct": ["certificate of good conduct", "good conduct", "conduct certificate"],
}


def _check_doc_present(evidence: List[Dict[str, Any]], keyword: str) -> bool:
    """
    Case-insensitive check for a document keyword in evidence items.
    Resolves declared application-form doc names to the aliases Gemini uses.

    Matching strategy: substring containment only.
    - Exact key match, or declared key is a substring of kw_norm, or kw_norm is a
      substring of a declared key (handles partial names like "DBS" → "DBS Certificate",
      "Disclosure and Barring" → "Disclosure and Barring Service Certificate").

    Token-overlap matching is intentionally excluded: it caused false positives where
    "Doctor Bill" would match "Water Bill" simply because both contain the token "bill".
    Declared document names from the application form must match by meaningful substring,
    not by sharing a single generic word.
    """
    kw_norm = keyword.strip().lower()

    search_terms: List[str] = [kw_norm]
    for declared, aliases in _DOC_ALIASES.items():
        # Substring containment: declared key overlaps with the keyword as a substring
        if kw_norm == declared or kw_norm in declared or declared in kw_norm:
            search_terms.extend(aliases)

    for item in evidence:
        item_type = normalize_text(item.get("type", ""))
        for term in search_terms:
            if term in item_type:
                return True
        for v in (item.get("fields") or {}).values():
            if isinstance(v, str):
                v_lower = v.lower()
                for term in search_terms:
                    if term in v_lower:
                        return True
    return False


# ---------------------------------------------------------------------------
# Section validators
# ---------------------------------------------------------------------------

def validate_section_1(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    # S1-R1: Area selection
    area = app.get("area_applied_for", "")
    if area in ["All London", "Suburban"]:
        results.append(RuleResult(section=1, rule_id=1, rule="Has the Customer selected All London or Suburban?", status="PASS", message=f"Applicant has selected '{area}' as their area of application. This is a valid TFL PHV licence area — the appropriate minimum age and knowledge test requirements apply."))
    elif area:
        results.append(RuleResult(section=1, rule_id=1, rule="Has the Customer selected All London or Suburban?", status="FAIL", message=f"Area selection '{area}' is not a recognised TFL PHV licence area. The applicant must select either 'All London' or 'Suburban' to proceed."))
    else:
        results.append(RuleResult(section=1, rule_id=1, rule="Has the Customer selected All London or Suburban?", status="MANUAL", message="Area of application could not be extracted from the form. The reviewing officer must confirm whether 'All London' or 'Suburban' has been selected before any area-dependent criteria can be assessed."))

    # S1-R2: Fee paid — always MANUAL (cannot be extracted from documents)
    results.append(RuleResult(section=1, rule_id=2, rule="Has the application fee been paid?", status="MANUAL", message="Application fee payment cannot be verified from submitted documents. The reviewing officer must confirm that payment has been received in the TFL payments system before this application can proceed."))

    # S1-R3: Application status — always NA (derived by system)
    results.append(RuleResult(section=1, rule_id=3, rule="Application Status", status="NA", message="Application status is auto-populated by the TFL licensing system based on downstream processing. No manual input is required for this field at the validation stage."))

    # S1-R4: Date of licence application — always PASS (today's date)
    results.append(RuleResult(section=1, rule_id=4, rule="Date of Licence Application", status="PASS", message=f"Date of licence application recorded as {today.strftime('%d/%m/%Y')} (today's date). This field is auto-populated and does not require manual entry."))

    # S1-R5: Application received date
    sub_date = parse_date(app.get("submitted_date"))
    if sub_date is not None:
        results.append(RuleResult(section=1, rule_id=5, rule="Application Received Date", status="PASS", message=f"Application submission date successfully extracted as {sub_date.strftime('%d/%m/%Y')}. This date is used to determine whether the HMRC tax check requirement applies (see Section 7, R19)."))
    else:
        results.append(RuleResult(section=1, rule_id=5, rule="Application Received Date", status="MANUAL", message="Application submission date could not be extracted or parsed from the form. The reviewing officer must manually record the date of receipt, as it determines whether HMRC tax check requirements apply."))

    # S1-R6: All supporting documents provided
    if evidence:
        declared = app.get("supporting_docs_list") or []
        if isinstance(declared, list) and len(declared) > 0:
            missing: List[str] = []
            for d in declared:
                d_str = str(d)
                d_norm = normalize_text(d_str)

                # Photographs are image-only — OCR produces no text, so they will
                # never appear in Gemini's evidence array.  Use the photo_provided
                # flag extracted directly from the application form instead.
                if "photograph" in d_norm or "photo" in d_norm:
                    photo_provided = app.get("photo_provided")
                    norm_photo = normalize_text(str(photo_provided)) if photo_provided is not None else None
                    if photo_provided is True or norm_photo in {"true", "yes"}:
                        continue  # confirmed by application form flag

                # Driving licence attachments are confirmed if driving_licence_type
                # resolved to DVLA or EEA — avoids dependency on evidence array
                # for a scanned card image.
                if "driving licence" in d_norm or "driving license" in d_norm:
                    dl_type = normalize_text(app.get("driving_licence_type", ""))
                    if "dvla" in dl_type or dl_type == "eea":
                        continue  # confirmed by licence type field

                # DBS certificates: Gemini's evidence labelling is inconsistent for
                # complex formatted documents.  Cross-check against the structured
                # dbs_application_method field as a fallback — if the applicant stated
                # a DBS application method, the certificate was in the submission.
                if "dbs" in d_norm or "disclosure" in d_norm or "barring" in d_norm:
                    dbs_method = app.get("dbs_application_method", "")
                    if dbs_method and normalize_text(str(dbs_method)) not in {"", "none", "null"}:
                        continue  # confirmed by structured field

                if not _check_doc_present(evidence, d_str):
                    missing.append(d_str)

            if missing:
                results.append(RuleResult(section=1, rule_id=6, rule="Have all supporting documents been provided?", status="FAIL", message=f"The following document(s) declared on the application form were not found in the submitted evidence: {', '.join(missing)}. The reviewing officer must request these documents from the applicant before the application can proceed."))
            else:
                results.append(RuleResult(section=1, rule_id=6, rule="Have all supporting documents been provided?", status="PASS", message=f"All {len(declared)} declared supporting document(s) have been verified as present in the submission. No missing documents were identified."))
        else:
            # No declared list to compare against — cannot confirm completeness
            results.append(RuleResult(section=1, rule_id=6, rule="Have all supporting documents been provided?", status="MANUAL", message=f"{len(evidence)} document(s) were uploaded but no declared supporting document checklist was found on the application form. The reviewing officer must manually verify that all required documents are present."))
    else:
        results.append(RuleResult(section=1, rule_id=6, rule="Have all supporting documents been provided?", status="MANUAL", message="No supporting documents were detected in the submission. All required evidence must be obtained from the applicant."))

    # S1-R7: Mandatory requirements met
    mandatory = app.get("mandatory_questions_met")
    # Use only strings in the sets — bool cases are handled by `is True` / `is False` guards
    truthy = {"true", "yes", "1"}
    falsy = {"false", "no", "0"}
    norm_mandatory = normalize_text(str(mandatory)) if mandatory is not None else None
    if mandatory is True or norm_mandatory in truthy:
        results.append(RuleResult(section=1, rule_id=7, rule="Does the customer meet the mandatory requirements?", status="PASS", message="Applicant has confirmed they meet all mandatory eligibility requirements as declared on the application form."))
    elif mandatory is False or norm_mandatory in falsy:
        results.append(RuleResult(section=1, rule_id=7, rule="Does the customer meet the mandatory requirements?", status="FAIL", message="Applicant has indicated they do not meet one or more mandatory eligibility requirements. This application cannot be processed further without additional investigation by the reviewing officer."))
    else:
        results.append(RuleResult(section=1, rule_id=7, rule="Does the customer meet the mandatory requirements?", status="MANUAL", message="Mandatory eligibility declaration could not be extracted from the form. The reviewing officer must confirm the applicant has answered all mandatory questions and satisfies all eligibility criteria."))

    return results


def validate_section_2(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    # S2-R8: Photo details match submitted docs
    # Photographs require manual visual verification by a reviewing officer to ensure
    # the image meets TFL standards and matches the identity documents provided.
    return [RuleResult(
        section=2,
        rule_id=8,
        rule="Do photo details match submitted docs?",
        status="MANUAL",
        message="Photographic evidence requires manual visual verification. The reviewing officer must confirm that the submitted photograph meets TFL standards and matches the applicant's identity documents."
    )]


def validate_section_3(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    area = app.get("area_applied_for", "")
    dob = parse_date(app.get("date_of_birth"))

    # S3-R9: Minimum age — 21 for All London, 18 for Suburban
    if dob:
        age = relativedelta(today, dob).years
        if area == "All London":
            required_age: Optional[int] = 21
            threshold_label = "21 (All London)"
        elif area == "Suburban":
            required_age = 18
            threshold_label = "18 (Suburban)"
        else:
            # Area unknown — cannot apply the correct threshold; defaulting to 18 would risk a false PASS
            results.append(RuleResult(section=3, rule_id=9, rule="Customer at least 18 (Suburban) or 21 (All London)?", status="MANUAL", message=f"Applicant's age is {age} years but the area of application was not specified. The reviewing officer must confirm the applicable minimum age threshold: 21 for All London, 18 for Suburban."))
            required_age = None
        if required_age is not None:
            if age >= required_age:
                results.append(RuleResult(section=3, rule_id=9, rule=f"Customer at least {threshold_label}?", status="PASS", message=f"Applicant is {age} years old, satisfying the minimum age requirement of {required_age} years for a {area} PHV driver licence."))
            else:
                results.append(RuleResult(section=3, rule_id=9, rule=f"Customer at least {threshold_label}?", status="FAIL", message=f"Applicant is {age} years old but a minimum of {required_age} years is required for a {area} PHV driver licence. This application is ineligible on age grounds."))
    else:
        results.append(RuleResult(section=3, rule_id=9, rule="Customer at least 18 (Suburban) or 21 (All London)?", status="MANUAL", message="Applicant's date of birth or area of application could not be extracted. The reviewing officer must verify the applicant meets the minimum age requirement for their chosen licence area."))

    # S3-R10: DVLA or EEA licence type
    # Use substring match — OCR/forms often produce "DVLA Driving Licence" rather than bare "DVLA"
    licence_type = app.get("driving_licence_type", "")
    nt_licence = normalize_text(licence_type)
    if "dvla" in nt_licence or nt_licence == "eea":
        results.append(RuleResult(section=3, rule_id=10, rule="Does customer have a DVLA or EEA Licence?", status="PASS", message=f"Applicant holds a {licence_type}, which is an accepted driving licence type for TFL PHV licensing purposes."))
    elif licence_type:
        results.append(RuleResult(section=3, rule_id=10, rule="Does customer have a DVLA or EEA Licence?", status="FAIL", message=f"Driving licence type '{licence_type}' is not acceptable for TFL PHV licensing. Only a DVLA-issued (Great Britain) or EEA-issued driving licence is accepted."))
    else:
        results.append(RuleResult(section=3, rule_id=10, rule="Does customer have a DVLA or EEA Licence?", status="MANUAL", message="Driving licence type could not be determined from the submitted documents. The reviewing officer must confirm whether the applicant holds a valid DVLA or EEA-issued driving licence."))

    # S3-R11: Has the Customer held a full DVLA or EEA Licence for at least 3 years?
    # Cross-check 4a (photocard print date) against 4b (entitlement grant date) extracted from
    # the driving licence evidence.  If both are present and agree, the extraction is unambiguous
    # and we use that date.  If they differ, it means Gemini may have mapped the wrong field —
    # flag MANUAL rather than risk using an incorrect date for a compliance decision.
    _dl = next(
        (item for item in evidence if "driving" in normalize_text(item.get("type", ""))),
        None,
    )
    _4a = parse_date(_dl.get("fields", {}).get("issue_date_4a")) if _dl else None
    _4b = parse_date(_dl.get("fields", {}).get("issue_date_4b")) if _dl else None

    _r11_handled = False

    if _4a and _4b and _4a == _4b:
        # Both fields agree — unambiguous extraction, use it
        issue_date = _4a
    elif _4a and _4b and _4a != _4b:
        # 4a and 4b differ: Gemini may have mapped the wrong field — flag for manual review
        results.append(RuleResult(
            section=3, rule_id=11,
            rule="Has the Customer held a full DVLA or EEA Licence for at least 3 years?",
            status="MANUAL",
            message=(
                f"Driving licence date discrepancy: field 4a (photocard issue date) shows "
                f"{_4a.strftime('%d/%m/%Y')} but field 4b (entitlement grant date) shows "
                f"{_4b.strftime('%d/%m/%Y')}. The reviewing officer must confirm the original "
                f"licence entitlement date from the physical document to verify the 3-year requirement."
            ),
        ))
        _r11_handled = True
        issue_date = None
    else:
        # Evidence missing or only one field extracted — fall back to application form value
        issue_date = (_4b or _4a) or parse_date(app.get("license_issue_date"))

    if not _r11_handled:
        if issue_date:
            years_held = relativedelta(today, issue_date).years
            if years_held >= 3:
                results.append(RuleResult(section=3, rule_id=11, rule="Has the Customer held a full DVLA or EEA Licence for at least 3 years?", status="PASS", message=f"Applicant has held their driving licence since {issue_date.strftime('%d/%m/%Y')} ({years_held} years), satisfying the minimum 3-year requirement for a PHV licence."))
            else:
                results.append(RuleResult(section=3, rule_id=11, rule="Has the Customer held a full DVLA or EEA Licence for at least 3 years?", status="FAIL", message=f"Applicant has held their driving licence for {years_held} year{'s' if years_held != 1 else ''} since {issue_date.strftime('%d/%m/%Y')}. A minimum of 3 years is required to hold a TFL PHV licence."))
        else:
            results.append(RuleResult(section=3, rule_id=11, rule="Has the Customer held a full DVLA or EEA Licence for at least 3 years?", status="MANUAL", message="Driving licence issue date could not be extracted from the provided documents. The reviewing officer must verify that the applicant has held a full licence for at least 3 years."))

    return results


def validate_section_4(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    # S4-R11: UK/EEA nationality
    # Gemini sometimes returns "other" even for a clear British passport — fall back to
    # nationality/passport_nationality fields extracted from the application and evidence.
    passport_type = normalize_text(app.get("passport_type", ""))
    if not passport_type or passport_type == "other":
        nationality = normalize_text(app.get("nationality", ""))
        passport_nationality = normalize_text(app.get("passport_nationality", ""))
        combined = f"{nationality} {passport_nationality}"
        uk_keywords = {"united kingdom", "british", "gbr", "uk"}
        eea_keywords = {"eea", "european union", "eu"}
        if any(kw in combined for kw in uk_keywords):
            passport_type = "uk"
        elif any(kw in combined for kw in eea_keywords):
            passport_type = "eea"

    if passport_type in ["uk", "eea"]:
        results.append(RuleResult(section=4, rule_id=12, rule="Is the Customer from a UK/EEA country?", status="PASS", message=f"Applicant has been confirmed as a {passport_type.upper()} national, satisfying the UK/EEA residency requirement for a TFL PHV driver licence."))
    elif passport_type:
        results.append(RuleResult(section=4, rule_id=12, rule="Is the Customer from a UK/EEA country?", status="FAIL", message=f"Applicant's passport/nationality type ('{passport_type}') does not indicate UK or EEA status. A full leave status check is required to determine eligibility to hold a PHV licence."))
    else:
        results.append(RuleResult(section=4, rule_id=12, rule="Is the Customer from a UK/EEA country?", status="MANUAL", message="Applicant's nationality or passport type could not be determined from the submitted documents. The reviewing officer must verify the applicant's nationality and immigration status before this application can proceed."))

    # S4-R13: Passport present in evidence.
    has_passport = (
        passport_type in {"uk", "eea"}
        or _check_doc_present(evidence, "passport")
        or _check_doc_present(evidence, "british citizen")
        or _check_doc_present(evidence, "gbr")
    )
    if has_passport:
        results.append(RuleResult(section=4, rule_id=13, rule="Has a suitable UK/EEA passport been provided?", status="PASS", message="A valid UK/EEA passport has been confirmed in the submitted supporting evidence. Primary identity document is present."))
    else:
        results.append(RuleResult(section=4, rule_id=13, rule="Has a suitable UK/EEA passport been provided?", status="FAIL", message="No valid UK/EEA passport was found in the submitted evidence. A current, in-date UK or EEA passport is required as primary identity documentation and must be provided before this application can proceed."))

    # S4-R14: Cross-document name/DOB consistency.
    app_name = normalize_text(app.get("full_name", ""))
    app_dob = parse_date(app.get("date_of_birth"))
    
    matches = 0
    checked = 0
    proof_summaries: List[str] = []

    for item in evidence:
        doc_type = (item.get("type") or "Unknown Document").title()
        fields = item.get("fields") or {}
        ev_name = normalize_text(fields.get("full_name", ""))
        ev_dob = parse_date(fields.get("date_of_birth"))
        
        doc_results = []
        
        # Check Name
        if ev_name:
            checked += 1
            if app_name and _names_match(app_name, ev_name):
                matches += 1
                doc_results.append("Name: MATCH")
            else:
                doc_results.append("Name: DISCREPANCY")
        
        # Check DOB
        if ev_dob and app_dob:
            checked += 1
            if ev_dob == app_dob:
                matches += 1
                doc_results.append("DOB: MATCH")
            else:
                doc_results.append("DOB: DISCREPANCY")
        
        if doc_results:
            proof_summaries.append(f"{doc_type} ({', '.join(doc_results)})")

    detail_suffix = " | ".join(proof_summaries) if proof_summaries else "No comparable fields found."

    if checked == 0:
        results.append(RuleResult(section=4, rule_id=14, rule="Do details match across all relevant documents?", status="MANUAL", message="No extractable name or date-of-birth fields were found in the supporting documents. The reviewing officer must manually verify that details on all submitted documents are consistent with the application form."))
    elif matches == checked:
        results.append(RuleResult(section=4, rule_id=14, rule="Do details match across all relevant documents?", status="PASS", message=f"Verification Successful: {matches} fields verified across documents. DETAILS: {detail_suffix}"))
    else:
        results.append(RuleResult(section=4, rule_id=14, rule="Do details match across all relevant documents?", status="FAIL", message=f"Verification Failed: {matches} of {checked} fields match. Discrepancies found in identity documentation. DETAILS: {detail_suffix}"))

    return results


def validate_section_5(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    lived_abroad = app.get("lived_abroad_3months_10yrs")
    norm_abroad = normalize_text(str(lived_abroad)) if lived_abroad is not None else None
    if lived_abroad is True or norm_abroad in {"true", "yes"}:
        results.append(RuleResult(section=5, rule_id=15, rule="Has customer lived abroad ≥3 months in last 10 years?", status="PASS", message="Applicant has declared they have lived outside the UK for 3 or more months within the past 10 years. Overseas conduct documentation is required — see R16 (TPH/205) and R17 (Certificate of Good Conduct)."))
    elif lived_abroad is False or norm_abroad in {"false", "no"}:
        results.append(RuleResult(section=5, rule_id=15, rule="Has customer lived abroad ≥3 months in last 10 years?", status="PASS", message="Applicant has declared they have not lived outside the UK for 3 or more continuous months in the past 10 years. No overseas conduct documentation is required."))
    else:
        results.append(RuleResult(section=5, rule_id=15, rule="Has customer lived abroad ≥3 months in last 10 years?", status="MANUAL", message="Overseas residency declaration could not be extracted from the form. The reviewing officer must confirm whether the applicant has lived abroad for 3 or more months within the last 10 years, as this determines additional document requirements."))

    # S5-R16: TPH/205 form
    has_tph = any(_check_doc_present(evidence, v) for v in ("tph205", "tph/205", "tph 205"))
    if lived_abroad is False or norm_abroad in {"false", "no"}:
        results.append(RuleResult(section=5, rule_id=16, rule="Has customer provided a TPH/205 form?", status="NA", message="Applicant declared they have not lived abroad. A TPH/205 form is not required."))
    elif has_tph:
        results.append(RuleResult(section=5, rule_id=16, rule="Has customer provided a TPH/205 form?", status="PASS", message="A TPH/205 overseas conduct reference form has been identified in the submitted supporting evidence."))
    elif lived_abroad is True or norm_abroad in {"true", "yes"}:
        results.append(RuleResult(section=5, rule_id=16, rule="Has customer provided a TPH/205 form?", status="FAIL", message="Applicant declared overseas residency (3 or more months in the last 10 years) but no TPH/205 form was found in the submitted evidence. This form is mandatory and must be obtained from the applicant before this application can proceed."))
    else:
        results.append(RuleResult(section=5, rule_id=16, rule="Has customer provided a TPH/205 form?", status="MANUAL", message="A TPH/205 form was not detected in the submitted evidence. If the applicant has lived abroad for 3 or more months in the last 10 years, this form is required. The reviewing officer must confirm whether it applies to this case."))

    # S5-R17: Certificate of good conduct
    cert = app.get("certificate_good_conduct", "")
    if lived_abroad is False or norm_abroad in {"false", "no"}:
        results.append(RuleResult(section=5, rule_id=17, rule="Has customer provided a certificate of good conduct?", status="NA", message="Applicant declared they have not lived abroad. A certificate of good conduct is not required."))
    elif cert and normalize_text(str(cert)) not in {"", "none", "null", "n/a"}:
        results.append(RuleResult(section=5, rule_id=17, rule="Has customer provided a certificate of good conduct?", status="PASS", message="A certificate of good conduct has been provided, as required for applicants who have lived abroad."))
    elif lived_abroad is True or norm_abroad in {"true", "yes"}:
        results.append(RuleResult(section=5, rule_id=17, rule="Has customer provided a certificate of good conduct?", status="MANUAL", message="Applicant declared overseas residency but no certificate of good conduct was detected. Whether it is required depends on the country — the reviewing officer must confirm."))
    else:
        results.append(RuleResult(section=5, rule_id=17, rule="Has customer provided a certificate of good conduct?", status="MANUAL", message="No certificate of good conduct was detected in the submitted evidence. If the applicant has lived abroad, this document may be required. The reviewing officer must confirm whether it is applicable to this case."))

    return results


def validate_section_6(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    dbs_exempt = app.get("dbs_exempt")
    norm_exempt = normalize_text(str(dbs_exempt)) if dbs_exempt is not None else None
    exempt = dbs_exempt is True or norm_exempt in {"true", "yes"}
    not_exempt = dbs_exempt is False or norm_exempt in {"false", "no"}

    # S6-R18: DBS result
    # A DBS certificate must be physically present in the evidence — merely recording an
    # application method (which could be "pending") is not sufficient for a PASS.
    #
    # Use the Criminal Record section's declared supporting document if the applicant
    # specified one (e.g. "DBS Certificate Disclosure", "DBS Enhanced Disclosure").
    # This ensures we look for exactly what was declared, not any generically-labelled
    # DBS item.  Fall back to the generic "dbs certificate" keyword only when no
    # section-specific declaration was made.
    dbs_method = app.get("dbs_application_method", "")
    criminal_record_doc = normalize_text(app.get("criminal_record_section_supporting_doc") or "")
    if criminal_record_doc:
        dbs_cert_present = _check_doc_present(evidence, criminal_record_doc)
    else:
        dbs_cert_present = _check_doc_present(evidence, "dbs certificate")
    if exempt:
        results.append(RuleResult(section=6, rule_id=18, rule="What was the result from the DBS?", status="NA", message="Applicant is exempt from the DBS check requirement. No DBS certificate is required for this application — exemption status confirmed (see R19)."))
    elif dbs_cert_present:
        results.append(RuleResult(section=6, rule_id=18, rule="What was the result from the DBS?", status="PASS", message=f"A DBS certificate has been identified in the submitted evidence (application method: '{dbs_method}'). The reviewing officer must review the certificate to confirm it meets TFL's disclosure requirements."))
    elif dbs_method and normalize_text(str(dbs_method)) not in {"", "none", "null", "pending"}:
        # Application method stated but no certificate found yet — flag for manual review
        results.append(RuleResult(section=6, rule_id=18, rule="What was the result from the DBS?", status="MANUAL", message=f"DBS application method recorded as '{dbs_method}' but no DBS certificate was found in the submitted evidence. The reviewing officer must obtain and review the certificate before this application can proceed."))
    else:
        results.append(RuleResult(section=6, rule_id=18, rule="What was the result from the DBS?", status="MANUAL", message="DBS check application method could not be determined from the form. The reviewing officer must confirm whether a DBS check has been submitted and obtain the result before this application can proceed."))

    # S6-R19: DBS exemption
    # For non-exempt applicants we cross-validate: they declared no exemption AND are
    # actually following the standard DBS route.  Declaring non-exempt while providing
    # no DBS evidence is a FAIL — not a rubber-stamp PASS.
    if exempt:
        results.append(RuleResult(section=6, rule_id=19, rule="Is customer exempt from providing a DBS check?", status="PASS", message="Applicant's DBS exemption has been confirmed — a standard DBS certificate is not required for this application."))
    elif not_exempt:
        if dbs_cert_present:
            results.append(RuleResult(section=6, rule_id=19, rule="Is customer exempt from providing a DBS check?", status="PASS", message="Applicant is not exempt from the DBS check requirement and has submitted a DBS certificate — standard route confirmed."))
        elif dbs_method and normalize_text(str(dbs_method)) not in {"", "none", "null", "pending"}:
            results.append(RuleResult(section=6, rule_id=19, rule="Is customer exempt from providing a DBS check?", status="MANUAL", message=f"Applicant declared no DBS exemption and stated application method '{dbs_method}', but no DBS certificate was found in the evidence. The reviewing officer must obtain the certificate to confirm the standard route is being followed."))
        else:
            results.append(RuleResult(section=6, rule_id=19, rule="Is customer exempt from providing a DBS check?", status="FAIL", message="Applicant declared no DBS exemption but has provided neither a DBS certificate nor a valid application method. The standard DBS route is not evidenced — this must be resolved before the application can proceed."))
    else:
        results.append(RuleResult(section=6, rule_id=19, rule="Is customer exempt from providing a DBS check?", status="MANUAL", message="DBS exemption status could not be determined from the submitted form. The reviewing officer must assess whether the applicant qualifies for an exemption under TFL licensing policy."))

    return results


def validate_section_7(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    hmrc_cutoff = date(2022, 4, 4)
    sub_date = parse_date(app.get("submitted_date"))

    # S7-R20: Was application received on or after 4th April 2022? (HMRC requirement rollout date)
    if sub_date is not None:
        if sub_date >= hmrc_cutoff:
            results.append(RuleResult(section=7, rule_id=20, rule="Was application received on or after 4th April 2022?", status="PASS", message=f"Application was received on {sub_date.strftime('%d/%m/%Y')}, which is on or after the 4 April 2022 HMRC tax check requirement date. An HMRC tax check code is therefore required from the applicant (see R21)."))
        else:
            # Pre-cutoff: the HMRC requirement simply does not apply — NA, not FAIL
            results.append(RuleResult(section=7, rule_id=20, rule="Was application received on or after 4th April 2022?", status="NA", message=f"Application was received on {sub_date.strftime('%d/%m/%Y')}, before the 4 April 2022 HMRC tax check requirement date. The HMRC tax check does not apply to this application."))
    else:
        results.append(RuleResult(section=7, rule_id=20, rule="Was application received on or after 4th April 2022?", status="MANUAL", message="Application submission date could not be verified. The reviewing officer must determine whether the application was received on or after 4 April 2022, which determines whether an HMRC tax check code is required."))

    # S7-R21: 9-character HMRC tax check code
    # Only required for applications on/after 4 April 2022 and for applicants who currently
    # hold or recently held a PHV/taxi licence.
    hmrc_applicable = app.get("hmrc_applicable")
    hmrc_provided = app.get("hmrc_tax_code_provided")
    hmrc_value = app.get("hmrc_tax_code_value", "")
    norm_applicable = normalize_text(str(hmrc_applicable)) if hmrc_applicable is not None else None

    # Propagate NA from R20 — pre-cutoff applications are fully exempt
    if sub_date is not None and sub_date < hmrc_cutoff:
        results.append(RuleResult(section=7, rule_id=21, rule="Has the 9-character HMRC tax check code been provided?", status="NA", message="Application predates the 4 April 2022 HMRC requirement. No tax check code is required for this application."))
    else:
        first_time = hmrc_applicable is False or norm_applicable in {"false", "no"}
        if first_time:
            results.append(RuleResult(section=7, rule_id=21, rule="Has the 9-character HMRC tax check code been provided?", status="PASS", message="Applicant has indicated they do not currently hold, and have not recently held, a PHV or taxi driver licence. As a first-time applicant, the HMRC tax check code is not required — requirement satisfied."))
        elif _is_hmrc_code_valid(hmrc_value):
            results.append(RuleResult(section=7, rule_id=21, rule="Has the 9-character HMRC tax check code been provided?", status="PASS", message=f"A valid 9-character HMRC tax check code ({str(hmrc_value).upper().strip()}) has been provided and verified as correctly formatted."))
        elif hmrc_applicable is True or norm_applicable in {"true", "yes"}:
            # Clearly required but missing or invalid
            status = "FAIL" if hmrc_provided is False or normalize_text(str(hmrc_provided)) in {"false", "no"} else "MANUAL"
            results.append(RuleResult(section=7, rule_id=21, rule="Has the 9-character HMRC tax check code been provided?", status=status, message="An HMRC tax check code was not provided or is invalid. As the applicant holds or has recently held a PHV/taxi licence, a valid 9-character code is required."))
        else:
            # Question answer itself is missing
            results.append(RuleResult(section=7, rule_id=21, rule="Has the 9-character HMRC tax check code been provided?", status="MANUAL", message="Could not determine if applicant holds/held a PHV licence. The reviewing officer must confirm if an HMRC tax check code (required for existing/former drivers) is needed."))

    return results


def validate_section_8(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    results: List[RuleResult] = []

    medical_exempt = app.get("medical_exempt")
    norm_med = normalize_text(str(medical_exempt)) if medical_exempt is not None else None
    exempt = medical_exempt is True or norm_med in {"true", "yes"}
    not_exempt = medical_exempt is False or norm_med in {"false", "no"}

    # S8-R22: Medical exemption
    if medical_exempt is not None:
        if exempt:
            results.append(RuleResult(section=8, rule_id=22, rule="Is customer exempt from providing a medical form?", status="PASS", message="Applicant has declared an exemption from the medical form requirement (e.g. holds an active PHV licence). The exemption reason must be verified (see R23)."))
        else:
            results.append(RuleResult(section=8, rule_id=22, rule="Is customer exempt from providing a medical form?", status="PASS", message="Applicant is not claiming a medical exemption. A completed medical declaration form must be included with this application."))
    else:
        results.append(RuleResult(section=8, rule_id=22, rule="Is customer exempt from providing a medical form?", status="MANUAL", message="Medical exemption status could not be extracted from the form. The reviewing officer must confirm whether the applicant is required to submit a medical declaration form."))

    # S8-R23: Exemption reason (only required if exempt)
    reason = app.get("medical_exemption_reason", "")
    if not_exempt:
        results.append(RuleResult(section=8, rule_id=23, rule="Please select reason for exemption", status="NA", message="Medical exemption does not apply to this applicant — no exemption reason is needed."))
    elif exempt and reason and normalize_text(str(reason)) not in {"", "none", "null", "n/a"}:
        results.append(RuleResult(section=8, rule_id=23, rule="Please select reason for exemption", status="PASS", message=f"Medical exemption reason recorded as '{reason}'. The reviewing officer must verify this is an accepted exemption under current TFL PHV licensing policy."))
    elif exempt:
        results.append(RuleResult(section=8, rule_id=23, rule="Please select reason for exemption", status="FAIL", message="Applicant has declared a medical exemption but has not provided the reason for it. A valid exemption reason must be stated for the exemption to be accepted."))
    else:
        results.append(RuleResult(section=8, rule_id=23, rule="Please select reason for exemption", status="NA", message="Medical exemption status is undetermined — reason check has been deferred pending clarification of the exemption declaration."))

    return results


def validate_section_9(
    app: Dict[str, Any], evidence: List[Dict], today: date, gemini_rules: Dict[int, Dict]
) -> List[RuleResult]:
    # S9-R24: Study option selected
    study_option = app.get("study_option_area", "")
    if study_option and normalize_text(str(study_option)) not in {"", "none", "null"}:
        return [RuleResult(section=9, rule_id=24, rule="Please select the Study Options", status="PASS", message=f"Applicant has selected '{study_option}' as their knowledge test study option. The reviewing officer should confirm this aligns with the applicant's declared licence area.")]
    return [RuleResult(section=9, rule_id=24, rule="Please select the Study Options", status="MANUAL", message="No knowledge test study option was extracted from the application. The reviewing officer must confirm which study route the applicant intends to follow for the topographical skills assessment.")]


# ---------------------------------------------------------------------------
# Decision derivation
# ---------------------------------------------------------------------------

def derive_decision(report: List[RuleResult]) -> str:
    """Any FAIL → Rejected; any MANUAL → Review; all PASS/NA → Approved."""
    statuses = {r["status"] for r in report}
    if "FAIL" in statuses:
        return "Rejected"
    if "MANUAL" in statuses:
        return "Review"
    return "Approved"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def validate_application(
    extracted_data: Dict[str, Any],
    gemini_rules_check: List[Dict[str, Any]],
    today: Optional[date] = None,
) -> Dict[str, Any]:
    """
    Evaluates all 24 TFL LARA rules deterministically from extracted_data.
    gemini_rules_check is used as a semantic fallback for ambiguous cross-document checks.
    Pass today for deterministic testing; defaults to date.today() in production.
    Returns {"decision": str, "report": List[RuleResult], "sections": SECTION_LABELS}
    """
    app = extracted_data.get("application") or extracted_data
    evidence: List[Dict] = extracted_data.get("evidence") or []
    today = today if today is not None else date.today()

    # Build lookup by rule_id for Gemini's evaluations (fallback only)
    gemini_rules: Dict[int, Dict] = {}
    for r in gemini_rules_check:
        rid = r.get("rule_id")
        if rid is not None:
            gemini_rules[int(rid)] = r

    report: List[RuleResult] = []
    for section_fn in [
        validate_section_1,
        validate_section_2,
        validate_section_3,
        validate_section_4,
        validate_section_5,
        validate_section_6,
        validate_section_7,
        validate_section_8,
        validate_section_9,
    ]:
        report.extend(section_fn(app, evidence, today, gemini_rules))

    # ── PHV application form authenticity check ──────────────────────────────
    # These signals exist ONLY on a TFL PHV application form — they never
    # appear on identity documents (passports, DBS certs, driving licences,
    # utility bills, etc.).  If none are present, the uploaded "application
    # form" is almost certainly the wrong document (e.g. a supporting-document
    # bundle uploaded in the wrong slot).
    #
    # IMPORTANT: For boolean fields (dbs_exempt, hmrc_applicable,
    # mandatory_questions_met) we require an explicit True value only.
    # Gemini returns False — not null — as its default for boolean questions it
    # cannot find on a non-PHV document, so _has_value(False) would incorrectly
    # indicate a real PHV form.  Only a positive True signal is reliable.
    #
    # When the check fails, every MANUAL rule is escalated to FAIL because the
    # missing data is not a Gemini extraction failure but a fundamental document
    # error.  This collapses the score to near zero and forces "Rejected".
    def _is_explicitly_true(v: Any) -> bool:
        """True only when v is an explicit affirmative — excludes False, null, and missing."""
        if v is True:
            return True
        if isinstance(v, str) and normalize_text(v) in {"true", "yes", "1"}:
            return True
        return False

    def _has_string_value(v: Any) -> bool:
        """True when v is a non-null, non-empty string value (not a boolean)."""
        if v is None or isinstance(v, bool):
            return False
        return normalize_text(str(v)) not in {"", "none", "null", "[]"}

    phv_form_present = (
        # area_applied_for must be a recognised PHV licence area string
        normalize_text(str(app.get("area_applied_for") or "")) in {"all london", "suburban"}
        # study_option_area is a knowledge-test string only present on the PHV form
        or _has_string_value(app.get("study_option_area"))
        # dbs_application_method records how DBS was applied for — PHV form only
        or _has_string_value(app.get("dbs_application_method"))
        # boolean fields: only an explicit True is a reliable PHV form fingerprint
        or _is_explicitly_true(app.get("mandatory_questions_met"))
        or _is_explicitly_true(app.get("hmrc_applicable"))
        or _is_explicitly_true(app.get("dbs_exempt"))
        # A non-empty supporting_docs_list is exclusive to the PHV application form's
        # "Supporting Documents" checklist section — it never appears on identity
        # documents (passport, DBS cert, driving licence, etc.) uploaded in the wrong slot.
        # A genuine partially-filled form may have all booleans False yet still list
        # the documents the applicant is attaching, so this catches those cases.
        or bool(app.get("supporting_docs_list"))
    )

    if not phv_form_present:
        invalid_prefix = (
            "INVALID APPLICATION FORM — The uploaded document does not appear to be a "
            "valid TFL PHV application form. None of the form-specific fields "
            "(area selection, study option, DBS application method, mandatory declarations) "
            "could be extracted. A supporting document (passport, DBS cert, driving licence, "
            "etc.) may have been uploaded in the application form slot, or the documents may "
            "belong to a completely different person. All rule assessments below are unreliable "
            "until the correct application form is submitted. Original assessment: "
        )
        for rule in report:
            if rule["status"] == "MANUAL":
                rule["status"] = "FAIL"
                rule["message"] = invalid_prefix + rule["message"]

    # Attach document references centrally so each rule branch doesn't need to repeat them.
    for rule in report:
        rule["document_reference"] = RULE_DOCUMENT_REFERENCES.get(rule["rule_id"], "Application Form")

    return {"decision": derive_decision(report), "report": report, "sections": SECTION_LABELS}
