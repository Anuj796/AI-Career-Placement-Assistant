# AI Career & Placement Assistant

A beginner-friendly B.Tech CSE (AI) project using Flask, Python, TF-IDF, cosine similarity, PDF text extraction and SQLite.

## Features
- PDF resume upload and text extraction
- Skill extraction using a configurable skill dictionary
- Explainable heuristic resume completeness score
- Job-role matching using TF-IDF + cosine similarity
- Skill-gap analysis and learning suggestions
- Role-based mock interview with transparent keyword coverage scoring
- Browser-session-specific SQLite history with a clear-history option

## Deployment-ready edition

The Flask app is served by Gunicorn in production, listens on the hosting platform's port, initializes SQLite on startup, and exposes a health-check endpoint at `/health`. A Dockerfile, Procfile, Gunicorn configuration, and automated tests are included.

### Requirements
- Python 3.12 (the tested version) and pip.
- Gunicorn runs on Linux/macOS; use Flask's local development server on Windows.
- No API key or external AI service is needed. Bootstrap is loaded from a CDN, so the full visual styling requires browser internet access.

### Run locally (Windows PowerShell)

Extract the ZIP and open the **AI_Career_Placement_Assistant** folder in VS Code. Then run:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python app.py
```

If PowerShell does not allow activation, use `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe app.py` instead.

### Run locally (Linux/macOS)

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Open **http://127.0.0.1:5000**. The local server creates its SQLite database and local session signing key in `instance/` automatically. Do not commit that folder or real resumes to Git.

### Deploy on Render (Python web service)

1. Create a GitHub repository and upload the **contents** of the extracted project folder, including `app.py`, `requirements.txt`, `gunicorn.conf.py`, templates and static files. Do not upload your virtual environment or database.
2. Open the Render dashboard, create a **Web Service** and select the GitHub repository. Select the **Python 3** runtime.
3. Use the following settings:

| Setting | Value |
|---|---|
| Build command | `pip install -r requirements.txt` |
| Start command | `gunicorn --config gunicorn.conf.py app:app` |
| Health check path | `/health` |
| Python version | Python 3.12 (choose a supported 3.12 patch version using Render's Python-version setting) |
| Root directory | Leave blank if the extracted folder contents are at the repository root; otherwise set the folder name |

4. Generate a secret locally with `python -c "import secrets; print(secrets.token_hex(32))"`. Add an environment variable named **SECRET_KEY** with the generated value in Render. Never commit it. Leave `COOKIE_SECURE` at its default (`1`) on an HTTPS deployment. The app receives `PORT` automatically from the host.
5. Deploy the service, open the generated URL and check the resume analyzer and mock interview.
6. For history to survive restarts/redeployments, attach a persistent disk (subject to hosting plan) and set **DATA_DIR** to its writable mount path. Without it, SQLite history can be lost. Keep one application instance when using this SQLite design.

Official reference: https://render.com/docs/deploy-flask and https://render.com/docs/disks

### Deploy with Docker (alternative)

```bash
docker build -t careerai .
docker volume create careerai-data
docker run --rm -p 8000:8000 -e SECRET_KEY="$(python -c 'import secrets; print(secrets.token_hex(32))')" -e COOKIE_SECURE=0 -v careerai-data:/app/instance careerai
```

Open http://localhost:8000. The example is for local HTTP testing; for a public deployment, use HTTPS, omit `COOKIE_SECURE=0`, and provide the same securely stored SECRET_KEY every time so existing sessions remain valid. For an externally mounted directory, make it writable by container UID 10001.

### Test

```bash
python -m unittest discover -s tests -v
```

The tests use temporary SQLite storage and synthetic PDF data. They cover uploads, recommendations, interview evaluation, upload limits, invalid PDFs, history isolation and CSRF validation.

## Demo workflow
1. Open Resume Analyzer.
2. Upload a text-based PDF resume (maximum 5 MB).
3. Review extracted skills and the resume completeness score.
4. Compare the recommended roles and missing skills.
5. Open Mock Interview, select a role and submit answers.
6. Open History to see previous analyses.

## How the AI/ML works
1. Resume parsing: PyMuPDF extracts selectable PDF text.
2. Skill extraction: case-insensitive phrase matching against `SKILLS` in `app.py`.
3. Job matching: TF-IDF transforms the resume and job descriptions into weighted word vectors; cosine similarity estimates textual similarity.
4. Skill gap: required role skills are compared with extracted resume skills.
5. Interview evaluation: a simple keyword coverage rubric checks whether answer concepts appear.

## Important limitations to explain in your viva
- TF-IDF similarity is a text similarity score, not a probability of getting hired.
- The resume score is a heuristic completeness indicator, not an industry-standard ATS score.
- Skill extraction depends on the dictionary and can miss synonyms or skills written in unusual ways.
- The mock interview score is a basic keyword-coverage indicator, not a true assessment of communication or technical depth.
- Uploaded PDF bytes and extracted resume text are not saved. Filenames, skills, scores and dates are stored per signed browser session. There is no login or cross-device history. This is a single-instance academic prototype, not a hardened public recruitment system.
- Scanned image PDFs are not supported; use text-based PDFs. OCR can be added as future work.
- The included job descriptions are sample data. Replace or expand them with verified job descriptions for a stronger evaluation.
- This prototype does not make hiring decisions. It is a learning and career-preparation aid.

## Suggested academic evaluation
Create at least 20 test resumes (with consent or synthetic data) and 15–30 job descriptions. Compare the top recommended role with manually assigned expected roles. Report Precision@3 or top-3 hit rate. Test PDF extraction and skill extraction separately. Do not use real personal resumes in a public demo without permission.

## Suggested future enhancements
- Add user login and role-based access.
- Use sentence-transformer embeddings for semantic matching.
- Add OCR for scanned resumes.
- Integrate an LLM API for interview follow-up questions (keep API keys in environment variables).
- Add charts and exportable PDF reports.
- Add admin tools to manage verified job descriptions.
