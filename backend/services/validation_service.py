from datetime import datetime, date
from dateutil.relativedelta import relativedelta
from typing import Dict, List, Any

def parse_date(date_str: str):
    """Simple date parser to handle various formats from OCR."""
    if not date_str:
        return None
    formats = ["%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y"]
    for fmt in formats:
        try:
            return datetime.strptime(date_str.strip(), fmt).date()
        except ValueError:
            continue
    return None

def normalize_text(text: str):
    if not text: return ""
    return text.strip().lower()

def validate_application(applicant_data: Dict[str, Any], documents: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Validates documents based on UK LARA rules and cross-checks data.
    """
    report = []
    decision = "Approved"
    
    extracted_docs = {doc['document_type']: doc['extracted_data'] for doc in documents if doc.get('extracted_data')}
    
    today = date.today()
    app_form = extracted_docs.get('ApplicationForm', {})

    if not app_form:
        report.append({"rule": "Application Form Uploaded", "status": "FAIL", "message": "Missing main application form."})
        decision = "Review"

    # --- CROSS DOCUMENT VERIFICATION ---
    
    # 1. Name Match
    app_name = normalize_text(app_form.get('full_name'))
    if app_name:
        for doc_type in ['License', 'Passport', 'AddressProof']:
            doc_data = extracted_docs.get(doc_type, {})
            name_in_doc = normalize_text(doc_data.get('full_name'))
            if name_in_doc:
                if app_name not in name_in_doc and name_in_doc not in app_name:
                    report.append({"rule": f"Name Match ({doc_type})", "status": "FAIL", "message": f"Name mismatch: '{app_name}' vs '{name_in_doc}'"})
                    decision = "Review"
                else:
                    report.append({"rule": f"Name Match ({doc_type})", "status": "PASS", "message": "Names match."})

    # 2. DOB Match
    app_dob = parse_date(app_form.get('date_of_birth'))
    if app_dob:
        for doc_type in ['License', 'Passport']:
            doc_data = extracted_docs.get(doc_type, {})
            dob_in_doc = parse_date(doc_data.get('date_of_birth'))
            if dob_in_doc:
                if app_dob != dob_in_doc:
                    report.append({"rule": f"DOB Match ({doc_type})", "status": "FAIL", "message": f"DOB mismatch: {app_dob} vs {dob_in_doc}"})
                    decision = "Rejected"
                else:
                    report.append({"rule": f"DOB Match ({doc_type})", "status": "PASS", "message": "DOB matches."})

    # 3. Address Match
    app_address = normalize_text(app_form.get('address'))
    if app_address:
        proof_data = extracted_docs.get('AddressProof', {})
        proof_address = normalize_text(proof_data.get('address'))
        if proof_address:
            # Simple substring match for address (can be complex, but for now this is good)
            if app_address[:10] not in proof_address and proof_address[:10] not in app_address:
                report.append({"rule": "Address Match", "status": "FAIL", "message": "Address mismatch between form and proof."})
                decision = "Review"
            else:
                report.append({"rule": "Address Match", "status": "PASS", "message": "Address matches."})

    # --- RULE BASED VALIDATION ---

    # 4. Age >= 18
    # Use DOB from any verified source, priority to ApplicationForm then Passport/License
    base_dob = app_dob or parse_date(extracted_docs.get('License', {}).get('date_of_birth')) or parse_date(extracted_docs.get('Passport', {}).get('date_of_birth'))
    if base_dob:
        age = relativedelta(today, base_dob).years
        if age < 18:
            report.append({"rule": "Age >= 18", "status": "FAIL", "message": f"Applicant age is {age}."})
            decision = "Rejected"
        else:
            report.append({"rule": "Age >= 18", "status": "PASS", "message": f"Applicant age is {age}."})
    
    # 5. Driving License >= 3 years old
    issue_date = parse_date(extracted_docs.get('License', {}).get('issue_date'))
    if issue_date:
        tenure = relativedelta(today, issue_date).years
        if tenure < 3:
            report.append({"rule": "License >= 3 years", "status": "FAIL", "message": f"License held for {tenure} years."})
            decision = "Rejected"
        else:
            report.append({"rule": "License >= 3 years", "status": "PASS", "message": f"License held for {tenure} years."})

    # 6. Expiry Checks
    for doc_type in ['License', 'Passport']:
        expiry_str = extracted_docs.get(doc_type, {}).get('expiry_date')
        expiry = parse_date(expiry_str)
        if expiry:
            if expiry < today:
                report.append({"rule": f"{doc_type} Not Expired", "status": "FAIL", "message": f"Expired on {expiry}."})
                decision = "Rejected"
            else:
                report.append({"rule": f"{doc_type} Not Expired", "status": "PASS", "message": "Document is valid."})

    # 7. Address proof within last 3 months
    address_date = parse_date(extracted_docs.get('AddressProof', {}).get('document_date'))
    if address_date:
        months_old = relativedelta(today, address_date).months + (relativedelta(today, address_date).years * 12)
        if months_old > 3:
            report.append({"rule": "Address Proof Recency", "status": "FAIL", "message": f"Address proof is {months_old} months old."})
            if decision == "Approved": decision = "Review"
        else:
            report.append({"rule": "Address Proof Recency", "status": "PASS", "message": "Address proof is recent."})

    return {
        "decision": decision,
        "report": report
    }
