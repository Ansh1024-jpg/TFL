import logging
import os
import json
import zipfile
import tempfile
from adobe.pdfservices.operation.auth.service_principal_credentials import ServicePrincipalCredentials
from adobe.pdfservices.operation.exception.exceptions import ServiceApiException, ServiceUsageException, SdkException
from adobe.pdfservices.operation.pdf_services_media_type import PDFServicesMediaType
from adobe.pdfservices.operation.io.cloud_asset import CloudAsset
from adobe.pdfservices.operation.io.stream_asset import StreamAsset
from adobe.pdfservices.operation.pdf_services import PDFServices
from adobe.pdfservices.operation.pdfjobs.jobs.extract_pdf_job import ExtractPDFJob
from adobe.pdfservices.operation.pdfjobs.params.extract_pdf.extract_element_type import ExtractElementType
from adobe.pdfservices.operation.pdfjobs.params.extract_pdf.extract_pdf_params import ExtractPDFParams
from adobe.pdfservices.operation.pdfjobs.result.extract_pdf_result import ExtractPDFResult

# Initialize the logger
logger = logging.getLogger(__name__)

class AdobeOCRService:
    def __init__(self):
        try:
            # Initialize credentials from environment
            client_id = os.getenv('PDF_SERVICES_CLIENT_ID')
            client_secret = os.getenv('PDF_SERVICES_CLIENT_SECRET')
            
            if not client_id or not client_secret:
                raise ValueError("PDF_SERVICES_CLIENT_ID or PDF_SERVICES_CLIENT_SECRET not set in environment")

            credentials = ServicePrincipalCredentials(
                client_id=client_id,
                client_secret=client_secret
            )

            # Initialize PDF services
            self.pdf_services = PDFServices(credentials=credentials)
        except Exception as e:
            logger.error(f"Failed to initialize Adobe PDF Services. Error: {e}")
            raise

    def extract_text(self, pdf_path: str) -> str:
        """
        Extracts all text from a PDF and returns it as a single string.
        """
        if not os.path.exists(pdf_path):
            raise FileNotFoundError(f"PDF file not found: {pdf_path}")

        try:
            # Open and read the input PDF file
            with open(pdf_path, 'rb') as file:
                input_stream = file.read()

            # Upload the PDF as an asset
            input_asset = self.pdf_services.upload(input_stream=input_stream, mime_type=PDFServicesMediaType.PDF)

            # Set up the extraction parameters
            extract_pdf_params = ExtractPDFParams(
                elements_to_extract=[ExtractElementType.TEXT]
            )

            # Create the extraction job
            extract_pdf_job = ExtractPDFJob(input_asset=input_asset, extract_pdf_params=extract_pdf_params)

            # Submit the job and wait for the result
            location = self.pdf_services.submit(extract_pdf_job)
            pdf_services_response = self.pdf_services.get_job_result(location, ExtractPDFResult)

            # Get the content from the resulting asset
            result_asset: CloudAsset = pdf_services_response.get_result().get_resource()
            stream_asset: StreamAsset = self.pdf_services.get_content(result_asset)

            # Use a temporary file for the ZIP archive
            with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as temp_zip:
                temp_zip.write(stream_asset.get_input_stream())
                temp_zip_path = temp_zip.name

            try:
                # Open ZIP and extract structured data
                with zipfile.ZipFile(temp_zip_path, 'r') as archive:
                    json_entry = archive.open('structuredData.json')
                    json_data = json_entry.read()
                    data = json.loads(json_data)

                # Collect all text elements
                extracted_text = []
                for element in data.get("elements", []):
                    if "Text" in element:
                        extracted_text.append(element["Text"])

                return "\n".join(extracted_text)

            finally:
                # Clean up temp ZIP
                if os.path.exists(temp_zip_path):
                    import time
                    for _ in range(5):
                        try:
                            os.remove(temp_zip_path)
                            break
                        except Exception:
                            time.sleep(0.5)
        except (ServiceApiException, ServiceUsageException, SdkException) as e:
            logger.exception(f'Adobe API error during extraction: {e}')
            raise
        except Exception as e:
            logger.exception(f'Unexpected error during Adobe OCR: {e}')
            raise

# Singleton instance for easy access
_ocr_service = None

def get_ocr_service():
    global _ocr_service
    if _ocr_service is None:
        _ocr_service = AdobeOCRService()
    return _ocr_service
