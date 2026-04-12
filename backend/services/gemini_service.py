import os
import google.generativeai as genai
from dotenv import load_dotenv
import json

load_dotenv()

genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))

# Allow overriding the model via env var; defaults to the free-tier-eligible model
_MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-2.5-flash-lite")
model = genai.GenerativeModel(_MODEL_NAME)

async def extract_document_info(file_path: str, document_type: str):
    """
    Extracts structured data from a document using Gemini AI.
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"File not found: {file_path}")

    # Upload file to Gemini (if needed) or pass as bytes
    # For simplicity, we can pass the bytes for images/PDFs if supported directly
    # Here we assume it's a small enough image/PDF to pass in the message
    
    with open(file_path, "rb") as f:
        doc_data = f.read()

    prompt = f"""
    You are a professional document analysis agent. 
    Analyze the following {document_type} and extract relevant information in JSON format.
    
    For a 'License': extract 'license_number', 'expiry_date', 'issue_date', 'date_of_birth', 'full_name'.
    For a 'Passport': extract 'passport_number', 'expiry_date', 'date_of_birth', 'nationality', 'full_name'.
    For an 'AddressProof': extract 'document_date', 'address', 'full_name', 'issuer'.
    For an 'ApplicationForm': extract 'full_name', 'date_of_birth', 'address', 'license_number', 'passport_number'.
    
    Return ONLY valid JSON.
    """

    # For gemini-1.5-flash, we can pass mime_type if we detect it, but let's stick to a simple prompt with content
    # Note: Using the SDK's ability to handle media
    try:
        # Detect mime type logic could be added here
        mime_type = "image/jpeg" # Default for now, should be dynamic
        if file_path.endswith(".pdf"):
            mime_type = "application/pdf"
        elif file_path.endswith(".png"):
            mime_type = "image/png"

        response = model.generate_content([
            prompt,
            {'mime_type': mime_type, 'data': doc_data}
        ])
        
        # Parse JSON from response
        text_response = response.text.strip()
        # Handle cases where Gemini might wrap JSON in ```json ... ```
        if "```json" in text_response:
            text_response = text_response.split("```json")[1].split("```")[0].strip()
        elif "```" in text_response:
            text_response = text_response.split("```")[1].split("```")[0].strip()

        return json.loads(text_response)
    except Exception as e:
        print(f"Error extracting data with Gemini: {e}")
        return {"error": str(e)}
