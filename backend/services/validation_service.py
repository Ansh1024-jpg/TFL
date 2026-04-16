from __future__ import annotations

import re
from datetime import datetime, date
from typing import Any, Dict, List, Optional, TypedDict

from dateutil.relativedelta import relativedelta


SECTION_LABELS: Dict[int, str] = {
    1:  "Application Received",
    2:  "DVLA Check Code",
    3:  "HMRC",
    4:  "Driver Assessment Exemption",
    5:  "Personal Information",
    6:  "Driver Licence Survey",
    7:  "Leave Status Check",
    8:  "Living & Working Check",
    9:  "DBS Check Survey",
    10: "HMRC (Full Review)",
    11: "Medical Declaration Check",
    12: "Payment",
    13: "ELR Evidence Review",
}


class RuleResult(TypedDict):
    section: int
    rule_id: int
    rule: str
    status: str  # PASS | FAIL | MANUAL | NA
    message: str
    document_reference: str


# Primary document(s) consulted when evaluating each rule.
RULE_DOCUMENT_REFERENCES: Dict[int, str] = {
    1:  "TfL Payment System",
    2:  "TfL Licensing System",
    3:  "TfL Licensing System",
    4:  "Application Form",
    5:  "Application Form + All Supporting Documents",
    6:  "Application Form",
    7:  "Application Form",
    8:  "DVLA Database",
    9:  "Driving Licence",
    10: "Application Form",
    11: "Application Form",
    12: "Application Form",
    13: "Application Form",
    14: "Application Form",
    15: "Application Form",
    16: "Application Form",
    17: "Application Form",
    18: "Application Form + All Supporting Documents",
    19: "Application Form + Date of Birth Document",
    20: "Driving Licence",
    21: "Driving Licence",
    22: "Application Form + Passport",
    23: "Passport",
    24: "All Submitted Documents",
    25: "Application Form",
    26: "Supporting Documents",
    27: "Application Form + Supporting Documents",
    28: "Application Form",
    29: "DBS Certificate",
    30: "Application Form",
    31: "Application Form",
    32: "Application Form",
    33: "Application Form",
    34: "Application Form",
    35: "TfL Payment System",
    36: "Supporting Documents",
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
    """Token-set match — handles surname-first formats and abbreviated names."""
    if not name1 or not name2:
        return False
    t1 = set(re.sub(r"[^a-z0-9 ]", "", name1.lower()).split())
    t2 = set(re.sub(r"[^a-z0-9 ]", "", name2.lower()).split())
    if not t1 or not t2:
        return False
    smaller, larger = (t1, t2) if len(t1) <= len(t2) else (t2, t1)
    return smaller.issubset(larger)


def _is_hmrc_code_valid(code: str | None) -> bool:
    """HMRC tax check codes must be exactly 9 alphanumeric characters."""
    if not code:
        return False
    return bool(re.match(r"^[A-Z0-9]{9}$", code.upper().strip()))


# Maps declared document names to the keywords Gemini uses when labelling evidence.
_DOC_ALIASES: Dict[str, List[str]] = {
    "driver photograph":          ["photo", "photograph", "picture", "image", "portrait"],
    "photograph":                 ["photo", "photograph", "picture", "image", "portrait"],
    "driving licence attachment": ["driving licence", "driver licence", "dvla", "driving license"],
    "driving licence":            ["driving licence", "driver licence", "dvla", "driving license"],
    "dbs disclosure certificate": ["dbs", "disclosure", "barring"],
    "dbs certificate":            ["dbs", "disclosure", "barring"],
    "dbs enhanced disclosure":    ["dbs", "disclosure", "barring"],
    "enhanced disclosure":        ["dbs", "disclosure", "barring"],
    "disclosure and barring":     ["dbs", "disclosure", "barring"],
    "disclosure and barring service": ["dbs", "disclosure", "barring"],
    "dbs":                        ["dbs", "disclosure", "barring"],
    "water bill":                 ["water", "utility bill", "yorkshire water", "thames water", "severn trent"],
    "electricity bill":           ["electricity", "utility bill", "electric", "british gas", "eon", "edf", "npower", "octopus"],
    "gas bill":                   ["gas", "utility bill", "british gas", "eon", "edf", "npower"],
    "utility bill":               ["utility bill", "electricity", "gas", "water", "council tax", "utility"],
    "council tax":                ["council tax", "council"],
    "bank statement":             ["bank statement", "bank", "natwest", "barclays", "lloyds", "hsbc", "santander", "monzo"],
    "passport":                   ["passport", "british citizen", "gbr"],
    "birth certificate":          ["birth certificate", "birth cert", "general register"],
    "tph205":                     ["tph205", "tph/205", "tph 205"],
    "certificate of good conduct": ["certificate of good conduct", "good conduct", "conduct certificate"],
    "english language":           ["english language", "elr", "b1", "ielts", "oet", "trinity", "language test"],
}


def _check_doc_present(evidence: List[Dict[str, Any]], keyword: str) -> bool:
    """Case-insensitive substring check for a document keyword in evidence items."""
    kw_norm = keyword.strip().lower()
    search_terms: List[str] = [kw_norm]
    for declared, aliases in _DOC_ALIASES.items():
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


def _check_identity_consistency(
    app: Dict[str, Any],
    evidence: List[Dict[str, Any]],
    section: int,
    rule_id: int,
    rule_label: str,
) -> RuleResult:
    """
    Cross-document name and DOB consistency check.
    Shared by Section 5 R18 (Personal Information) and Section 7 R24 (Leave Status).
    Compares application form name/DOB against every evidence document that carries
    extractable identity fields.
    """
    app_name_raw: str = (app.get("full_name") or "").strip()
    app_name = normalize_text(app_name_raw)
    app_dob = parse_date(app.get("date_of_birth"))
    app_dob_raw: str = (app.get("date_of_birth") or "").strip()

    matches = 0
    checked = 0
    proof_summaries: List[str] = []

    for item in evidence:
        doc_type = (item.get("type") or "Unknown Document").title()
        fields = item.get("fields") or {}
        ev_name_raw: str = (fields.get("full_name") or "").strip()
        ev_name = normalize_text(ev_name_raw)
        ev_dob = parse_date(fields.get("date_of_birth"))
        ev_dob_raw: str = (fields.get("date_of_birth") or "").strip()
        doc_results = []

        if ev_name:
            checked += 1
            if app_name and _names_match(app_name, ev_name):
                matches += 1
                doc_results.append("Name: MATCH")
            else:
                form_label = f'"{app_name_raw}"' if app_name_raw else "not on form"
                doc_label = f'"{ev_name_raw}"' if ev_name_raw else "not on document"
                doc_results.append(f"Name: DISCREPANCY [form: {form_label} | doc: {doc_label}]")

        if ev_dob and app_dob:
            checked += 1
            if ev_dob == app_dob:
                matches += 1
                doc_results.append("DOB: MATCH")
            else:
                form_dob = app_dob_raw if app_dob_raw else str(app_dob)
                doc_dob = ev_dob_raw if ev_dob_raw else str(ev_dob)
                doc_results.append(f"DOB: DISCREPANCY [form: {form_dob} | doc: {doc_dob}]")

        if doc_results:
            proof_summaries.append(f"{doc_type} ({', '.join(doc_results)})")

    detail_suffix = " | ".join(proof_summaries) if proof_summaries else "No comparable fields found."

    if checked == 0:
        return RuleResult(section=section, rule_id=rule_id, rule=rule_label, status="MANUAL",
                          message="No extractable name or date-of-birth fields were found in the supporting documents. "
                                  "The reviewing officer must manually verify that details on all submitted documents "
                                  "are consistent with the application form.", document_reference="")
    if matches == checked:
        return RuleResult(section=section, rule_id=rule_id, rule=rule_label, status="PASS",
                          message=f"Verification Successful: {matches} fields verified across documents. DETAILS: {detail_suffix}",
                          document_reference="")
    return RuleResult(section=section, rule_id=rule_id, rule=rule_label, status="FAIL",
                      message=f"Verification Failed: {matches} of {checked} fields match. Discrepancies found. DETAILS: {detail_suffix}",
                      document_reference="")


def _validate_assessment_exemption(
    app: Dict[str, Any],
    exempt_field: str,
    reason_field: str,
    assessment_name: str,
    rule_id_exempt: int,
    rule_id_reason: int,
    section: int,
) -> List[RuleResult]:
    """
    Generic handler for TOPO / SERU / ELT assessment exemption rule pairs.
    Each assessment produces two rules: (1) Is exempt? (2) Reason if exempt.
    """
    results: List[RuleResult] = []
    exempt_val = app.get(exempt_field)
    reason_val = app.get(reason_field, "")
    norm_exempt = normalize_text(str(exempt_val)) if exempt_val is not None else None
    is_exempt = exempt_val is True or norm_exempt in {"true", "yes"}
    is_not_exempt = exempt_val is False or norm_exempt in {"false", "no"}

    exempt_rule = f"Is the customer exempt from having to undertake {assessment_name} assessment?"
    reason_rule = f"Select reason for Exemption for {assessment_name}"

    if is_exempt:
        results.append(RuleResult(
            section=section, rule_id=rule_id_exempt, rule=exempt_rule, status="PASS",
            message=f"Applicant has declared an exemption from the {assessment_name} assessment requirement. "
                    f"The exemption reason must be verified (see next rule).", document_reference=""))
    elif is_not_exempt:
        results.append(RuleResult(
            section=section, rule_id=rule_id_exempt, rule=exempt_rule, status="PASS",
            message=f"Applicant has declared they are not exempt from the {assessment_name} assessment. "
                    f"Standard {assessment_name} assessment requirements apply.", document_reference=""))
    else:
        results.append(RuleResult(
            section=section, rule_id=rule_id_exempt, rule=exempt_rule, status="MANUAL",
            message=f"{assessment_name} exemption status could not be extracted from the form. "
                    f"The reviewing officer must confirm whether the applicant is required to undertake the {assessment_name} assessment.",
            document_reference=""))

    if is_not_exempt or (not is_exempt and not is_not_exempt):
        # Not exempt or status unknown → reason check not applicable
        na_msg = (
            f"Applicant is not exempt from the {assessment_name} assessment — no exemption reason is required."
            if is_not_exempt
            else f"{assessment_name} exemption status is undetermined — reason check deferred pending clarification."
        )
        results.append(RuleResult(
            section=section, rule_id=rule_id_reason, rule=reason_rule, status="NA",
            message=na_msg, document_reference=""))
    elif reason_val and normalize_text(str(reason_val)) not in {"", "none", "null", "n/a"}:
        results.append(RuleResult(
            section=section, rule_id=rule_id_reason, rule=reason_rule, status="PASS",
            message=f"{assessment_name} exemption reason recorded as '{reason_val}'. "
                    f"The reviewing officer must confirm this is an accepted exemption under current TfL PHV licensing policy.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=section, rule_id=rule_id_reason, rule=reason_rule, status="FAIL",
            message=f"Applicant has declared a {assessment_name} exemption but has not provided the reason. "
                    f"A valid exemption reason must be stated for the exemption to be accepted.",
            document_reference=""))

    return results


def _hmrc_rules(
    app: Dict[str, Any],
    today: date,
    section: int,
    rule_id_cutoff: int,
    rule_id_code: int,
) -> List[RuleResult]:
    """
    Shared HMRC two-rule block used in both Section 3 (initial review) and
    Section 10 (full review).  rule_id_cutoff / rule_id_code set the IDs.
    """
    results: List[RuleResult] = []
    hmrc_cutoff = date(2022, 4, 4)
    sub_date = parse_date(app.get("submitted_date"))

    if sub_date is not None:
        if sub_date >= hmrc_cutoff:
            results.append(RuleResult(
                section=section, rule_id=rule_id_cutoff,
                rule="Was application received on or after 4th April 2022?",
                status="PASS",
                message=f"Application was received on {sub_date.strftime('%d/%m/%Y')}, which is on or after the "
                        f"4 April 2022 HMRC tax check requirement date. An HMRC tax check code is required (see next rule).",
                document_reference=""))
        else:
            results.append(RuleResult(
                section=section, rule_id=rule_id_cutoff,
                rule="Was application received on or after 4th April 2022?",
                status="NA",
                message=f"Application was received on {sub_date.strftime('%d/%m/%Y')}, before the 4 April 2022 "
                        f"HMRC tax check requirement date. The HMRC tax check does not apply to this application.",
                document_reference=""))
    else:
        results.append(RuleResult(
            section=section, rule_id=rule_id_cutoff,
            rule="Was application received on or after 4th April 2022?",
            status="MANUAL",
            message="Application submission date could not be verified. The reviewing officer must determine whether "
                    "the application was received on or after 4 April 2022, which determines whether an HMRC tax check code is required.",
            document_reference=""))

    # Code check — propagate NA from cutoff rule for pre-cutoff applications
    hmrc_applicable = app.get("hmrc_applicable")
    hmrc_value = app.get("hmrc_tax_code_value", "")
    hmrc_provided = app.get("hmrc_tax_code_provided")
    norm_applicable = normalize_text(str(hmrc_applicable)) if hmrc_applicable is not None else None

    if sub_date is not None and sub_date < hmrc_cutoff:
        results.append(RuleResult(
            section=section, rule_id=rule_id_code,
            rule="Has the 9-character HMRC tax check code been provided?",
            status="NA",
            message="Application predates the 4 April 2022 HMRC requirement. No tax check code is required.",
            document_reference=""))
    else:
        first_time = hmrc_applicable is False or norm_applicable in {"false", "no"}
        if first_time:
            results.append(RuleResult(
                section=section, rule_id=rule_id_code,
                rule="Has the 9-character HMRC tax check code been provided?",
                status="PASS",
                message="Applicant has indicated they do not currently hold, and have not recently held, a PHV or taxi "
                        "driver licence. As a first-time applicant, the HMRC tax check code is not required.",
                document_reference=""))
        elif _is_hmrc_code_valid(hmrc_value):
            results.append(RuleResult(
                section=section, rule_id=rule_id_code,
                rule="Has the 9-character HMRC tax check code been provided?",
                status="PASS",
                message=f"A valid 9-character HMRC tax check code ({str(hmrc_value).upper().strip()}) has been "
                        f"provided and verified as correctly formatted.",
                document_reference=""))
        elif hmrc_applicable is True or norm_applicable in {"true", "yes"}:
            status = "FAIL" if hmrc_provided is False or normalize_text(str(hmrc_provided)) in {"false", "no"} else "MANUAL"
            results.append(RuleResult(
                section=section, rule_id=rule_id_code,
                rule="Has the 9-character HMRC tax check code been provided?",
                status=status,
                message="An HMRC tax check code was not provided or is invalid. As the applicant holds or has recently "
                        "held a PHV/taxi licence, a valid 9-character code is required.",
                document_reference=""))
        else:
            results.append(RuleResult(
                section=section, rule_id=rule_id_code,
                rule="Has the 9-character HMRC tax check code been provided?",
                status="MANUAL",
                message="Could not determine if applicant holds or previously held a PHV/taxi licence. The reviewing "
                        "officer must confirm if an HMRC tax check code is required for this applicant.",
                document_reference=""))

    return results


# ---------------------------------------------------------------------------
# Section validators
# ---------------------------------------------------------------------------

def validate_section_1(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 1 — Application Received (R1–R6)."""
    results: List[RuleResult] = []
    truthy = {"true", "yes", "1"}
    falsy  = {"false", "no", "0"}

    # R1: Fee paid — cannot be verified from documents
    results.append(RuleResult(
        section=1, rule_id=1, rule="Has the application fee been paid?", status="MANUAL",
        message="Application fee payment cannot be verified from submitted documents. The reviewing officer must "
                "confirm that payment has been received in the TfL payments system before this application can proceed.",
        document_reference=""))

    # R2: Application status — auto-populated by system
    results.append(RuleResult(
        section=1, rule_id=2, rule="Application Status", status="NA",
        message="Application status is auto-populated by the TfL licensing system based on downstream processing. "
                "No manual input is required at the validation stage.",
        document_reference=""))

    # R3: Date of licence application — always today
    results.append(RuleResult(
        section=1, rule_id=3, rule="Date of Licence Application", status="PASS",
        message=f"Date of licence application recorded as {today.strftime('%d/%m/%Y')} (today's date). "
                f"This field is auto-populated and does not require manual entry.",
        document_reference=""))

    # R4: Application received date
    sub_date = parse_date(app.get("submitted_date"))
    if sub_date is not None:
        results.append(RuleResult(
            section=1, rule_id=4, rule="Application Received Date", status="PASS",
            message=f"Application submission date successfully extracted as {sub_date.strftime('%d/%m/%Y')}. "
                    f"This date is used to determine whether the HMRC tax check requirement applies.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=1, rule_id=4, rule="Application Received Date", status="MANUAL",
            message="Application submission date could not be extracted or parsed from the form. "
                    "The reviewing officer must manually record the date of receipt.",
            document_reference=""))

    # R5: All supporting documents provided
    if evidence:
        declared = app.get("supporting_docs_list") or []
        if isinstance(declared, list) and len(declared) > 0:
            missing: List[str] = []
            for d in declared:
                d_str = str(d)
                d_norm = normalize_text(d_str)
                if "photograph" in d_norm or "photo" in d_norm:
                    photo_provided = app.get("photo_provided")
                    norm_photo = normalize_text(str(photo_provided)) if photo_provided is not None else None
                    if photo_provided is True or norm_photo in truthy:
                        continue
                if "driving licence" in d_norm or "driving license" in d_norm:
                    dl_type = normalize_text(app.get("driving_licence_type", ""))
                    if "dvla" in dl_type or dl_type == "eea":
                        continue
                if "dbs" in d_norm or "disclosure" in d_norm or "barring" in d_norm:
                    dbs_method = app.get("dbs_application_method", "")
                    if dbs_method and normalize_text(str(dbs_method)) not in {"", "none", "null"}:
                        continue
                if not _check_doc_present(evidence, d_str):
                    missing.append(d_str)
            if missing:
                results.append(RuleResult(
                    section=1, rule_id=5, rule="Have all the required documents been provided?", status="FAIL",
                    message=f"The following declared document(s) were not found in the submitted evidence: "
                            f"{', '.join(missing)}. These must be obtained from the applicant before the application can proceed.",
                    document_reference=""))
            else:
                results.append(RuleResult(
                    section=1, rule_id=5, rule="Have all the required documents been provided?", status="PASS",
                    message=f"All {len(declared)} declared supporting document(s) have been verified as present. "
                            f"No missing documents were identified.",
                    document_reference=""))
        else:
            results.append(RuleResult(
                section=1, rule_id=5, rule="Have all the required documents been provided?", status="MANUAL",
                message=f"{len(evidence)} document(s) were uploaded but no declared supporting document checklist was found "
                        f"on the application form. The reviewing officer must manually verify that all required documents are present.",
                document_reference=""))
    else:
        results.append(RuleResult(
            section=1, rule_id=5, rule="Have all the required documents been provided?", status="MANUAL",
            message="No supporting documents were detected in the submission. All required evidence must be obtained from the applicant.",
            document_reference=""))

    # R6: Mandatory requirements met
    mandatory = app.get("mandatory_questions_met")
    norm_mandatory = normalize_text(str(mandatory)) if mandatory is not None else None
    if mandatory is True or norm_mandatory in truthy:
        results.append(RuleResult(
            section=1, rule_id=6, rule="Does the customer meet the mandatory requirements?", status="PASS",
            message="Applicant has confirmed they meet all mandatory eligibility requirements as declared on the application form.",
            document_reference=""))
    elif mandatory is False or norm_mandatory in falsy:
        results.append(RuleResult(
            section=1, rule_id=6, rule="Does the customer meet the mandatory requirements?", status="FAIL",
            message="Applicant has indicated they do not meet one or more mandatory eligibility requirements. "
                    "This application cannot be processed further without additional investigation.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=1, rule_id=6, rule="Does the customer meet the mandatory requirements?", status="MANUAL",
            message="Mandatory eligibility declaration could not be extracted from the form. "
                    "The reviewing officer must confirm the applicant satisfies all eligibility criteria.",
            document_reference=""))

    return results


def validate_section_2(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 2 — DVLA Check Code (R7–R9)."""
    results: List[RuleResult] = []

    # R7: DVLA share code provided
    share_code = app.get("dvla_share_code")
    norm_code = normalize_text(str(share_code)) if share_code is not None else ""
    if share_code and norm_code not in {"", "none", "null"}:
        results.append(RuleResult(
            section=2, rule_id=7, rule="Has a DVLA share code been provided?", status="PASS",
            message=f"A DVLA share code has been provided by the applicant. "
                    f"The reviewing officer must use this code to perform a DVLA check (see R8).",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=2, rule_id=7, rule="Has a DVLA share code been provided?", status="MANUAL",
            message="No DVLA share code was found on the application form. The reviewing officer must obtain the "
                    "applicant's DVLA share code to carry out the required DVLA licence check.",
            document_reference=""))

    # R8: DVLA check outcome — successful (requires live DVLA lookup, always MANUAL)
    results.append(RuleResult(
        section=2, rule_id=8,
        rule="Record DVLA Check Outcome — DVLA check successful",
        status="MANUAL",
        message="The DVLA check outcome must be recorded by the reviewing officer after using the applicant's "
                "share code to access the DVLA driver record. This check cannot be completed automatically.",
        document_reference=""))

    # R9: DVLA Licence Type
    licence_type = app.get("driving_licence_type", "")
    nt_licence = normalize_text(licence_type)
    if "dvla" in nt_licence or nt_licence == "eea":
        results.append(RuleResult(
            section=2, rule_id=9,
            rule="Record DVLA Check Outcome — DVLA Licence Type",
            status="PASS",
            message=f"Driving licence type recorded as '{licence_type}', which is an accepted licence type for TfL PHV licensing.",
            document_reference=""))
    elif licence_type:
        results.append(RuleResult(
            section=2, rule_id=9,
            rule="Record DVLA Check Outcome — DVLA Licence Type",
            status="FAIL",
            message=f"Driving licence type '{licence_type}' is not acceptable for TfL PHV licensing. "
                    f"Only a DVLA-issued (Great Britain) or EEA-issued licence is accepted.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=2, rule_id=9,
            rule="Record DVLA Check Outcome — DVLA Licence Type",
            status="MANUAL",
            message="Driving licence type could not be determined from the submitted documents. "
                    "The reviewing officer must confirm the licence type from the DVLA check result.",
            document_reference=""))

    return results


def validate_section_3(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 3 — HMRC Initial Review (R10–R11)."""
    return _hmrc_rules(app, today, section=3, rule_id_cutoff=10, rule_id_code=11)


def validate_section_4(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 4 — Driver Assessment Exemption (R12–R17)."""
    results: List[RuleResult] = []
    results.extend(_validate_assessment_exemption(
        app, "topo_exempt", "topo_exemption_reason", "TOPO",
        rule_id_exempt=12, rule_id_reason=13, section=4))
    results.extend(_validate_assessment_exemption(
        app, "seru_exempt", "seru_exemption_reason", "SERU",
        rule_id_exempt=14, rule_id_reason=15, section=4))
    results.extend(_validate_assessment_exemption(
        app, "elt_exempt", "elt_exemption_reason", "ELT",
        rule_id_exempt=16, rule_id_reason=17, section=4))
    return results


def validate_section_5(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 5 — Personal Information (R18)."""
    result = _check_identity_consistency(
        app, evidence, section=5, rule_id=18,
        rule_label="Do these personal details match those as stated on the submitted docs?")
    return [result]


def validate_section_6(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 6 — Driver Licence Survey (R19–R21)."""
    results: List[RuleResult] = []

    # R19: Customer at least 21 (PHV always requires 21 regardless of area)
    dob = parse_date(app.get("date_of_birth"))
    if dob:
        age = relativedelta(today, dob).years
        if age >= 21:
            results.append(RuleResult(
                section=6, rule_id=19, rule="Is the Customer at least 21 years of age?", status="PASS",
                message=f"Applicant is {age} years old, satisfying the minimum age requirement of 21 years for a TfL PHV driver licence.",
                document_reference=""))
        else:
            results.append(RuleResult(
                section=6, rule_id=19, rule="Is the Customer at least 21 years of age?", status="FAIL",
                message=f"Applicant is {age} years old but a minimum of 21 years is required for a TfL PHV driver licence. "
                        f"This application is ineligible on age grounds.",
                document_reference=""))
    else:
        results.append(RuleResult(
            section=6, rule_id=19, rule="Is the Customer at least 21 years of age?", status="MANUAL",
            message="Applicant's date of birth could not be extracted from the submitted documents. "
                    "The reviewing officer must verify the applicant is at least 21 years of age.",
            document_reference=""))

    # R20: DVLA or EEA licence
    licence_type = app.get("driving_licence_type", "")
    nt_licence = normalize_text(licence_type)
    if "dvla" in nt_licence or nt_licence == "eea":
        results.append(RuleResult(
            section=6, rule_id=20, rule="Does the Customer have a DVLA or EEA licence?", status="PASS",
            message=f"Applicant holds a {licence_type}, which is an accepted driving licence type for TfL PHV licensing.",
            document_reference=""))
    elif licence_type:
        results.append(RuleResult(
            section=6, rule_id=20, rule="Does the Customer have a DVLA or EEA licence?", status="FAIL",
            message=f"Driving licence type '{licence_type}' is not acceptable for TfL PHV licensing. "
                    f"Only a DVLA-issued (Great Britain) or EEA-issued driving licence is accepted.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=6, rule_id=20, rule="Does the Customer have a DVLA or EEA licence?", status="MANUAL",
            message="Driving licence type could not be determined from the submitted documents. "
                    "The reviewing officer must confirm whether the applicant holds a valid DVLA or EEA-issued driving licence.",
            document_reference=""))

    # R21: All sides of the driving licence provided
    # PASS if a driving licence is found in evidence with both side-specific date fields
    # extracted (4a = photocard front, 4b = entitlement date from back of card).
    # MANUAL if the licence is present but side data is inconclusive.
    # FAIL if no driving licence document was found in the evidence at all.
    dl_docs = [
        doc for doc in evidence
        if "driving" in normalize_text(doc.get("type", ""))
        or "licence" in normalize_text(doc.get("type", ""))
    ]
    if dl_docs:
        # Check whether both sides are readable: front (4a) and back (4b) dates
        dl_fields = dl_docs[0].get("fields", {})
        has_4a = bool(dl_fields.get("issue_date_4a"))
        has_4b = bool(dl_fields.get("issue_date_4b"))
        if has_4a and has_4b:
            results.append(RuleResult(
                section=6, rule_id=21,
                rule="Have all sides of the Licence been provided?",
                status="PASS",
                message="Both sides of the driving licence have been identified in the submitted evidence "
                        "(photocard front and entitlement date from the rear of the card are both present).",
                document_reference="Driving Licence"))
        else:
            missing = []
            if not has_4a:
                missing.append("photocard front (field 4a)")
            if not has_4b:
                missing.append("rear of card / entitlement date (field 4b)")
            results.append(RuleResult(
                section=6, rule_id=21,
                rule="Have all sides of the Licence been provided?",
                status="MANUAL",
                message=f"A driving licence was found in the submitted evidence but data from the following "
                        f"side(s) could not be confirmed: {', '.join(missing)}. The reviewing officer must "
                        f"verify that both sides of the licence have been submitted.",
                document_reference="Driving Licence"))
    else:
        results.append(RuleResult(
            section=6, rule_id=21,
            rule="Have all sides of the Licence been provided?",
            status="FAIL",
            message="No driving licence document was found in the submitted evidence. "
                    "Both sides of a valid driving licence must be provided for a TfL PHV application.",
            document_reference="Driving Licence"))

    return results


def validate_section_7(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 7 — Leave Status Check (R22–R24)."""
    results: List[RuleResult] = []

    # R22: Customer from EEA country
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

    if passport_type in {"uk", "eea"}:
        results.append(RuleResult(
            section=7, rule_id=22,
            rule="Is the Customer from a European Economic Area (EEA) country?",
            status="PASS",
            message=f"Applicant has been confirmed as a {passport_type.upper()} national, satisfying the EEA/UK "
                    f"residency requirement for a TfL PHV driver licence.",
            document_reference=""))
    elif passport_type:
        results.append(RuleResult(
            section=7, rule_id=22,
            rule="Is the Customer from a European Economic Area (EEA) country?",
            status="FAIL",
            message=f"Applicant's passport/nationality type ('{passport_type}') does not indicate UK or EEA status. "
                    f"A full leave status check is required to determine eligibility.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=7, rule_id=22,
            rule="Is the Customer from a European Economic Area (EEA) country?",
            status="MANUAL",
            message="Applicant's nationality or passport type could not be determined from the submitted documents. "
                    "The reviewing officer must verify the applicant's nationality and immigration status.",
            document_reference=""))

    # R23: Suitable UK/CEA passport provided
    has_passport = (
        passport_type in {"uk", "eea"}
        or _check_doc_present(evidence, "passport")
        or _check_doc_present(evidence, "british citizen")
        or _check_doc_present(evidence, "gbr")
    )
    if has_passport:
        results.append(RuleResult(
            section=7, rule_id=23,
            rule="Has a suitable copy of a UK/CEA passport been provided?",
            status="PASS",
            message="A valid UK/CEA passport has been confirmed in the submitted supporting evidence. "
                    "Primary identity document is present.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=7, rule_id=23,
            rule="Has a suitable copy of a UK/CEA passport been provided?",
            status="FAIL",
            message="No valid UK/CEA passport was found in the submitted evidence. A current, in-date UK or EEA "
                    "passport is required as primary identity documentation.",
            document_reference=""))

    # R24: Details match across all relevant documents
    result24 = _check_identity_consistency(
        app, evidence, section=7, rule_id=24,
        rule_label="Does the details match across all relevant documents?")
    results.append(result24)

    return results


def validate_section_8(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 8 — Living and Working Check (R25–R27)."""
    results: List[RuleResult] = []
    truthy = {"true", "yes"}
    falsy  = {"false", "no"}

    lived_abroad = app.get("lived_abroad_3months_10yrs")
    norm_abroad = normalize_text(str(lived_abroad)) if lived_abroad is not None else None

    # R25: Lived abroad 3+ months in last 10 years
    if lived_abroad is True or norm_abroad in truthy:
        results.append(RuleResult(
            section=8, rule_id=25,
            rule="Has the customer lived abroad for 3 or more continuous months in the last 10 years?",
            status="PASS",
            message="Applicant has declared they have lived outside the UK for 3 or more continuous months "
                    "within the past 10 years. Overseas conduct documentation is required — see R26 (TPH/205) and R27.",
            document_reference=""))
    elif lived_abroad is False or norm_abroad in falsy:
        results.append(RuleResult(
            section=8, rule_id=25,
            rule="Has the customer lived abroad for 3 or more continuous months in the last 10 years?",
            status="PASS",
            message="Applicant has declared they have not lived outside the UK for 3 or more continuous months "
                    "in the past 10 years. No overseas conduct documentation is required.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=8, rule_id=25,
            rule="Has the customer lived abroad for 3 or more continuous months in the last 10 years?",
            status="MANUAL",
            message="Overseas residency declaration could not be extracted from the form. The reviewing officer must "
                    "confirm whether the applicant has lived abroad for 3 or more continuous months within the last 10 years.",
            document_reference=""))

    # R26: TPH/205 form
    has_tph = any(_check_doc_present(evidence, v) for v in ("tph205", "tph/205", "tph 205"))
    if lived_abroad is False or norm_abroad in falsy:
        results.append(RuleResult(
            section=8, rule_id=26, rule="Has the customer provided a TPH/205 form?", status="NA",
            message="Applicant declared they have not lived abroad. A TPH/205 form is not required.",
            document_reference=""))
    elif has_tph:
        results.append(RuleResult(
            section=8, rule_id=26, rule="Has the customer provided a TPH/205 form?", status="PASS",
            message="A TPH/205 overseas conduct reference form has been identified in the submitted supporting evidence.",
            document_reference=""))
    elif lived_abroad is True or norm_abroad in truthy:
        results.append(RuleResult(
            section=8, rule_id=26, rule="Has the customer provided a TPH/205 form?", status="FAIL",
            message="Applicant declared overseas residency but no TPH/205 form was found in the submitted evidence. "
                    "This form is mandatory and must be obtained before this application can proceed.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=8, rule_id=26, rule="Has the customer provided a TPH/205 form?", status="MANUAL",
            message="A TPH/205 form was not detected in the submitted evidence. If the applicant has lived abroad "
                    "for 3 or more months in the last 10 years, this form is required.",
            document_reference=""))

    # R27: Certificate of good conduct (optional depending on country of residence)
    cert = app.get("certificate_good_conduct", "")
    if lived_abroad is False or norm_abroad in falsy:
        results.append(RuleResult(
            section=8, rule_id=27, rule="Has the customer provided a certificate of good conduct?", status="NA",
            message="Applicant declared they have not lived abroad. A certificate of good conduct is not required.",
            document_reference=""))
    elif cert and normalize_text(str(cert)) not in {"", "none", "null", "n/a"}:
        results.append(RuleResult(
            section=8, rule_id=27, rule="Has the customer provided a certificate of good conduct?", status="PASS",
            message="A certificate of good conduct has been provided, as required for applicants who have lived abroad.",
            document_reference=""))
    elif lived_abroad is True or norm_abroad in truthy:
        results.append(RuleResult(
            section=8, rule_id=27, rule="Has the customer provided a certificate of good conduct?", status="MANUAL",
            message="Applicant declared overseas residency but no certificate of good conduct was detected. "
                    "Whether it is required depends on the country — the reviewing officer must confirm.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=8, rule_id=27, rule="Has the customer provided a certificate of good conduct?", status="MANUAL",
            message="No certificate of good conduct was detected. If the applicant has lived abroad, this document "
                    "may be required. The reviewing officer must confirm whether it is applicable.",
            document_reference=""))

    return results


def validate_section_9(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 9 — DBS Check Survey (R28–R30)."""
    results: List[RuleResult] = []

    dbs_method = app.get("dbs_application_method", "")
    dbs_exempt = app.get("dbs_exempt")
    norm_exempt = normalize_text(str(dbs_exempt)) if dbs_exempt is not None else None
    is_dbs_exempt = dbs_exempt is True or norm_exempt in {"true", "yes"}

    # R28: How has customer applied for DBS?
    if is_dbs_exempt:
        results.append(RuleResult(
            section=9, rule_id=28,
            rule="How has the customer applied for a Disclosure and Barring Service (DBS) check?",
            status="PASS",
            message="Applicant has declared a DBS exemption — no DBS application method is required. "
                    "The exemption must be verified by the reviewing officer.",
            document_reference=""))
    elif dbs_method and normalize_text(str(dbs_method)) not in {"", "none", "null"}:
        results.append(RuleResult(
            section=9, rule_id=28,
            rule="How has the customer applied for a Disclosure and Barring Service (DBS) check?",
            status="PASS",
            message=f"DBS application method recorded as '{dbs_method}'. "
                    f"The reviewing officer must verify this method is valid for TfL PHV purposes.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=9, rule_id=28,
            rule="How has the customer applied for a Disclosure and Barring Service (DBS) check?",
            status="MANUAL",
            message="DBS application method could not be determined from the form. The reviewing officer must "
                    "confirm how the applicant has applied for an enhanced DBS certificate.",
            document_reference=""))

    # R29: DBS result — requires certificate in evidence
    criminal_record_doc = normalize_text(app.get("criminal_record_section_supporting_doc") or "")
    if criminal_record_doc:
        dbs_cert_present = _check_doc_present(evidence, criminal_record_doc)
    else:
        dbs_cert_present = _check_doc_present(evidence, "dbs certificate")

    if is_dbs_exempt:
        results.append(RuleResult(
            section=9, rule_id=29, rule="What was the result from the DBS?", status="NA",
            message="Applicant is exempt from the DBS check requirement. No DBS certificate is required.",
            document_reference=""))
    elif dbs_cert_present:
        results.append(RuleResult(
            section=9, rule_id=29, rule="What was the result from the DBS?", status="PASS",
            message=f"A DBS certificate has been identified in the submitted evidence. "
                    f"The reviewing officer must review the certificate to confirm it meets TfL's disclosure requirements.",
            document_reference=""))
    elif dbs_method and normalize_text(str(dbs_method)) not in {"", "none", "null", "pending"}:
        results.append(RuleResult(
            section=9, rule_id=29, rule="What was the result from the DBS?", status="MANUAL",
            message=f"DBS application method recorded as '{dbs_method}' but no DBS certificate was found in the submitted "
                    f"evidence. The reviewing officer must obtain and review the certificate before this application can proceed.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=9, rule_id=29, rule="What was the result from the DBS?", status="MANUAL",
            message="No DBS certificate was found and no application method was recorded. The reviewing officer must "
                    "confirm whether a DBS check has been submitted and obtain the result.",
            document_reference=""))

    # R30: DBS Update Service subscription
    dbs_update = app.get("dbs_update_service_subscription")
    norm_update = normalize_text(str(dbs_update)) if dbs_update is not None else ""
    if is_dbs_exempt:
        results.append(RuleResult(
            section=9, rule_id=30,
            rule="Confirm DBS Update Service subscription",
            status="NA",
            message="Applicant is DBS-exempt — DBS Update Service subscription confirmation is not required.",
            document_reference=""))
    elif dbs_update and norm_update not in {"", "none", "null"}:
        results.append(RuleResult(
            section=9, rule_id=30,
            rule="Confirm DBS Update Service subscription",
            status="PASS",
            message=f"DBS Update Service subscription confirmed: '{dbs_update}'. "
                    f"The reviewing officer should verify the subscription is current and active.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=9, rule_id=30,
            rule="Confirm DBS Update Service subscription",
            status="MANUAL",
            message="DBS Update Service subscription information could not be extracted from the form. "
                    "The reviewing officer must confirm the applicant's subscription to the DBS Update Service.",
            document_reference=""))

    return results


def validate_section_10(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 10 — HMRC Full Review (R31–R32)."""
    return _hmrc_rules(app, today, section=10, rule_id_cutoff=31, rule_id_code=32)


def validate_section_11(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 11 — Medical Declaration Check (R33–R34)."""
    results: List[RuleResult] = []

    medical_exempt = app.get("medical_exempt")
    norm_med = normalize_text(str(medical_exempt)) if medical_exempt is not None else None
    is_exempt = medical_exempt is True or norm_med in {"true", "yes"}
    is_not_exempt = medical_exempt is False or norm_med in {"false", "no"}

    # R33: Medical exemption
    if is_exempt:
        results.append(RuleResult(
            section=11, rule_id=33,
            rule="Is the customer exempt from providing a medical form?",
            status="PASS",
            message="Applicant has declared an exemption from the medical form requirement. "
                    "The exemption reason must be verified (see R34).",
            document_reference=""))
    elif is_not_exempt:
        results.append(RuleResult(
            section=11, rule_id=33,
            rule="Is the customer exempt from providing a medical form?",
            status="PASS",
            message="Applicant is not claiming a medical exemption. A completed medical declaration form "
                    "must be included with this application.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=11, rule_id=33,
            rule="Is the customer exempt from providing a medical form?",
            status="MANUAL",
            message="Medical exemption status could not be extracted from the form. The reviewing officer must "
                    "confirm whether the applicant is required to submit a medical declaration form.",
            document_reference=""))

    # R34: Medical exemption reason
    reason = app.get("medical_exemption_reason", "")
    if is_not_exempt:
        results.append(RuleResult(
            section=11, rule_id=34, rule="Please select reason for exemption", status="NA",
            message="Medical exemption does not apply to this applicant — no exemption reason is needed.",
            document_reference=""))
    elif is_exempt and reason and normalize_text(str(reason)) not in {"", "none", "null", "n/a"}:
        results.append(RuleResult(
            section=11, rule_id=34, rule="Please select reason for exemption", status="PASS",
            message=f"Medical exemption reason recorded as '{reason}'. The reviewing officer must verify this is "
                    f"an accepted exemption under current TfL PHV licensing policy.",
            document_reference=""))
    elif is_exempt:
        results.append(RuleResult(
            section=11, rule_id=34, rule="Please select reason for exemption", status="FAIL",
            message="Applicant has declared a medical exemption but has not provided the reason. "
                    "A valid exemption reason must be stated for the exemption to be accepted.",
            document_reference=""))
    else:
        results.append(RuleResult(
            section=11, rule_id=34, rule="Please select reason for exemption", status="NA",
            message="Medical exemption status is undetermined — reason check deferred pending clarification.",
            document_reference=""))

    return results


def validate_section_12(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 12 — Payment (R35)."""
    return [RuleResult(
        section=12, rule_id=35,
        rule="Has the Grant of Licence fee been paid?",
        status="MANUAL",
        message="Grant of Licence fee payment cannot be verified from submitted documents. The reviewing officer "
                "must confirm that the Grant of Licence fee has been received in the TfL payments system before "
                "the licence can be issued.",
        document_reference="")]


def validate_section_13(
    app: Dict[str, Any], evidence: List[Dict], today: date, _gemini_rules: Dict
) -> List[RuleResult]:
    """Section 13 — ELR Evidence Review (R36)."""
    elr_provided = app.get("elr_evidence_provided")
    norm_elr = normalize_text(str(elr_provided)) if elr_provided is not None else None
    # Also check if ELR evidence appears in the submitted document bundle
    elr_in_evidence = _check_doc_present(evidence, "english language")

    if elr_provided is True or norm_elr in {"true", "yes"} or elr_in_evidence:
        return [RuleResult(
            section=13, rule_id=36,
            rule="Has the customer provided evidence of meeting the English language requirement (by 30 Sept 2025)?",
            status="PASS",
            message="Evidence of meeting the English language requirement has been declared or identified in the "
                    "submitted documents. The reviewing officer must verify the evidence is valid and accepted by TfL.",
            document_reference="")]
    return [RuleResult(
        section=13, rule_id=36,
        rule="Has the customer provided evidence of meeting the English language requirement (by 30 Sept 2025)?",
        status="MANUAL",
        message="No English language requirement (ELR) evidence was detected in the submitted documents. "
                "The reviewing officer must confirm whether the applicant has provided or is exempt from providing "
                "evidence of meeting the English language requirement by 30 September 2025.",
        document_reference="")]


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
    Evaluates all 36 TfL LARA PHV rules deterministically from extracted_data.
    gemini_rules_check is accepted for API compatibility but is not used (advisory only).
    Pass today for deterministic testing; defaults to date.today() in production.
    Returns {"decision": str, "report": List[RuleResult], "sections": SECTION_LABELS}
    """
    app = extracted_data.get("application") or extracted_data
    evidence: List[Dict] = extracted_data.get("evidence") or []
    today = today if today is not None else date.today()

    # Build lookup by rule_id for any future Gemini fallback usage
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
        validate_section_10,
        validate_section_11,
        validate_section_12,
        validate_section_13,
    ]:
        report.extend(section_fn(app, evidence, today, gemini_rules))

    # ── PHV application form authenticity check ──────────────────────────────
    # These signals exist ONLY on a TfL PHV application form. If none are found,
    # the uploaded "application form" is almost certainly the wrong document.
    # When the check fails, every MANUAL rule is escalated to FAIL to force "Rejected"
    # and surface the document error clearly.
    def _is_explicitly_true(v: Any) -> bool:
        if v is True:
            return True
        if isinstance(v, str) and normalize_text(v) in {"true", "yes", "1"}:
            return True
        return False

    def _has_string_value(v: Any) -> bool:
        if v is None or isinstance(v, bool):
            return False
        return normalize_text(str(v)) not in {"", "none", "null", "[]"}

    phv_form_present = (
        normalize_text(str(app.get("area_applied_for") or "")) in {"all london", "suburban"}
        or _has_string_value(app.get("dvla_share_code"))
        or _has_string_value(app.get("dbs_application_method"))
        or _is_explicitly_true(app.get("mandatory_questions_met"))
        or _is_explicitly_true(app.get("hmrc_applicable"))
        or _is_explicitly_true(app.get("dbs_exempt"))
        or _is_explicitly_true(app.get("topo_exempt"))
        or _is_explicitly_true(app.get("seru_exempt"))
        or _is_explicitly_true(app.get("elt_exempt"))
        or _is_explicitly_true(app.get("medical_exempt"))
        or bool(app.get("supporting_docs_list"))
    )

    if not phv_form_present:
        invalid_prefix = (
            "INVALID APPLICATION FORM — The uploaded document does not appear to be a valid TfL PHV application form. "
            "None of the form-specific fields (area selection, DVLA share code, DBS method, mandatory declarations, "
            "assessment exemptions) could be extracted. A supporting document may have been uploaded in the wrong slot. "
            "All rule assessments below are unreliable until the correct application form is submitted. "
            "Original assessment: "
        )
        for rule in report:
            if rule["status"] == "MANUAL":
                rule["status"] = "FAIL"
                rule["message"] = invalid_prefix + rule["message"]

    # Attach document references centrally
    for rule in report:
        rule["document_reference"] = RULE_DOCUMENT_REFERENCES.get(rule["rule_id"], "Application Form")

    return {"decision": derive_decision(report), "report": report, "sections": SECTION_LABELS}
