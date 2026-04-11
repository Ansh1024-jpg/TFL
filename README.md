# LARA Document Validator

AI-powered system to validate taxi driver licensing documents (UK context).

## Tech Stack
- **Backend:** FastAPI, SQLAlchemy, Google Gemini AI, `uv` package manager.
- **Frontend:** React, Vite, Framer Motion, Lucide React.
- **Database:** SQLite.

## Setup Instructions

### 1. Backend Setup
1. Define your `GOOGLE_API_KEY` in the `.env` file in the root.
2. Navigate to the `backend/` directory.
3. Install dependencies:
   ```bash
   uv sync
   ```
4. Run the server:
   ```bash
   uv run uvicorn backend.main:app --reload
   ```

### 2. Frontend Setup
1. Navigate to the `frontend/` directory.
2. Install dependencies:
   ```bash
   npm install
   ```
3. Run the development server:
   ```bash
   npm run dev
   ```

## Development Workflow
1. Create a new application by entering the applicant's name.
2. Upload the required documents (License, Passport, Address Proof).
3. The system uses Gemini AI to extract fields like expiry dates and age.
4. Click "Run AI Validation" to see the decision based on UK LARA rules.
