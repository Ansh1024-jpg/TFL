import asyncio
import json
import httpx
import os

async def main():
    url = "http://localhost:8000/applications/submit-lara/"

    # Files to upload
    app_form_path = "samples/Sarah Jenkins Driver Licence Application Form PHV.pdf"
    proof_path = "samples/Sarah Driving License Application Form.pdf"

    if not os.path.exists(app_form_path) or not os.path.exists(proof_path):
        print("Files not found.")
        return

    with open(app_form_path, "rb") as f_app:
        app_bytes = f_app.read()
    with open(proof_path, "rb") as f_proof:
        proof_bytes = f_proof.read()

    files = [
        ('application_form', (os.path.basename(app_form_path), app_bytes, 'application/pdf')),
        ('supporting_docs', (os.path.basename(proof_path), proof_bytes, 'application/pdf'))
    ]

    print("Sending request...")
    # NOTE: Need to ensure backend is running! Let's just output this script.
    try:
        async with httpx.AsyncClient(timeout=300) as client:
            response = await client.post(url, files=files)
            
        print(f"Status Code: {response.status_code}")
        print("Response JSON:")
        print(json.dumps(response.json(), indent=2))
    except Exception as e:
        print(f"Failed to connect or error occurred: {e}")

if __name__ == "__main__":
    asyncio.run(main())
