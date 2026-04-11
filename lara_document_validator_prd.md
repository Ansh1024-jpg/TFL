# AI-Based Document Validator for Taxi Driver Licensing (LARA - UK Context)

## Overview
AI-powered system to validate taxi driver licensing documents aligned with UK LARA workflows.

## Features
- Document upload (application, ID, license, address proof)
- OCR + AI extraction (Gemini)
- Cross-document validation
- Rule-based validation (UK licensing rules)
- Report generation (MD + JSON)
- Storage (files + SQLite DB)

## Tech Stack
- Backend: FastAPI (Python)
- Frontend: React + Vite
- DB: SQLite
- AI: Gemini API

## Validation Rules
- Driving License >= 3 years old
- License not expired
- Passport not expired
- Age >= 18
- Address proof within last 3 months

## Output
- Validation report
- Decision: Approved / Review / Rejected
