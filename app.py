import os
import re
import sqlite3
import secrets
import hmac
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import fitz  # PyMuPDF
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR / "instance"))).expanduser().resolve()
DB_PATH = DATA_DIR / "career_assistant.db"
MAX_PDF_SIZE = 5 * 1024 * 1024
MAX_PDF_PAGES = 50
MAX_TEXT_CHARS = 100_000
ALLOWED_EXTENSIONS = {"pdf"}

app = Flask(__name__)
production = os.environ.get("APP_ENV", "development").lower() == "production"
secret_key = os.environ.get("SECRET_KEY")
if production and (not secret_key or len(secret_key) < 32 or secret_key == "change-this-development-key"):
    raise RuntimeError("Set SECRET_KEY to a random value of at least 32 characters in production.")
def local_secret():
    """Reuse a local-only secret across development restarts."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    path = DATA_DIR / ".secret-key"
    try:
        with path.open("x", encoding="utf-8") as file:
            path.chmod(0o600)
            file.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return path.read_text(encoding="utf-8").strip()

app.secret_key = secret_key or local_secret()
app.config.update(
    MAX_CONTENT_LENGTH=MAX_PDF_SIZE + 64 * 1024,  # Allow multipart form overhead.
    MAX_FORM_MEMORY_SIZE=64 * 1024,
    MAX_FORM_PARTS=12,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1" if production else "0") == "1",
)

@app.before_request
def protect_forms():
    if request.endpoint in {"static", "health"}:
        return
    if "visitor_id" not in session:
        session["visitor_id"] = secrets.token_hex(24)
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_hex(32)
    if request.method == "POST":
        token = request.form.get("csrf_token", "")
        if not hmac.compare_digest(token.encode("utf-8"), session["csrf_token"].encode("utf-8")):
            abort(400, description="This form has expired. Reload the page and try again.")

@app.after_request
def security_headers(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.endpoint != "static":
        response.headers["Cache-Control"] = "no-store"
    return response


# Starter skill dictionary. Extend this list for your department/job market.
SKILLS = [
    "python", "java", "c", "c++", "javascript", "html", "css", "react",
    "flask", "django", "sql", "mysql", "sqlite", "mongodb", "machine learning",
    "deep learning", "artificial intelligence", "nlp", "pandas", "numpy",
    "scikit-learn", "tensorflow", "pytorch", "data analysis", "power bi",
    "excel", "git", "github", "rest api", "docker", "aws", "linux",
    "data structures", "algorithms", "computer networks", "operating systems"
]

JOBS = [
    {
        "title": "Python Developer",
        "description": "python flask django rest api sql git github data structures algorithms",
        "required": ["python", "flask", "django", "sql", "rest api", "git", "data structures"]
    },
    {
        "title": "Machine Learning Intern",
        "description": "python machine learning artificial intelligence pandas numpy scikit-learn statistics data analysis",
        "required": ["python", "machine learning", "artificial intelligence", "pandas", "numpy", "scikit-learn"]
    },
    {
        "title": "Frontend Developer",
        "description": "html css javascript react responsive web development git github rest api",
        "required": ["html", "css", "javascript", "react", "git", "rest api"]
    },
    {
        "title": "Data Analyst",
        "description": "python sql excel power bi data analysis pandas numpy statistics visualization",
        "required": ["python", "sql", "excel", "power bi", "data analysis", "pandas", "numpy"]
    },
    {
        "title": "Java Software Developer",
        "description": "java data structures algorithms sql object oriented programming git computer networks",
        "required": ["java", "data structures", "algorithms", "sql", "git"]
    }
]

INTERVIEW_QUESTIONS = {
    "Python Developer": [
        {"q": "What is the difference between a list and a tuple in Python?", "keywords": ["mutable", "immutable", "change", "modify"]},
        {"q": "Explain exception handling in Python.", "keywords": ["try", "except", "finally", "error"]},
        {"q": "What is an API and why is it useful?", "keywords": ["application", "interface", "request", "response"]},
        {"q": "What is the purpose of a database index?", "keywords": ["search", "query", "faster", "lookup"]},
        {"q": "Explain object-oriented programming.", "keywords": ["class", "object", "inheritance", "encapsulation", "polymorphism"]}
    ],
    "Machine Learning Intern": [
        {"q": "What is supervised learning?", "keywords": ["label", "labeled", "input", "output", "training"]},
        {"q": "Explain overfitting and one way to reduce it.", "keywords": ["training", "generalize", "regularization", "cross validation", "data"]},
        {"q": "What is the difference between classification and regression?", "keywords": ["category", "continuous", "class", "numeric", "value"]},
        {"q": "What does a train-test split do?", "keywords": ["training", "testing", "evaluate", "unseen", "data"]},
        {"q": "What is a confusion matrix?", "keywords": ["true positive", "false positive", "true negative", "false negative"]}
    ],
    "Frontend Developer": [
        {"q": "What is the difference between HTML, CSS and JavaScript?", "keywords": ["structure", "style", "behavior", "interaction"]},
        {"q": "What is responsive web design?", "keywords": ["screen", "device", "layout", "media query"]},
        {"q": "What is the DOM?", "keywords": ["document", "object", "model", "tree", "elements"]},
        {"q": "Why do we use React components?", "keywords": ["reusable", "component", "ui", "interface"]},
        {"q": "What is an HTTP request?", "keywords": ["client", "server", "request", "response"]}
    ],
    "Data Analyst": [
        {"q": "What is the difference between data and information?", "keywords": ["raw", "processed", "meaning", "context"]},
        {"q": "What is a SQL JOIN?", "keywords": ["combine", "tables", "related", "rows", "keys"]},
        {"q": "Why is data cleaning important?", "keywords": ["missing", "duplicate", "incorrect", "quality"]},
        {"q": "What is the purpose of data visualization?", "keywords": ["pattern", "trend", "communicate", "insight", "chart"]},
        {"q": "What is the difference between mean and median?", "keywords": ["average", "middle", "outlier", "value"]}
    ],
    "Java Software Developer": [
        {"q": "Explain inheritance in Java.", "keywords": ["class", "parent", "child", "reuse", "extends"]},
        {"q": "What is method overloading?", "keywords": ["same", "method", "parameters", "compile"]},
        {"q": "What is the difference between an interface and an abstract class?", "keywords": ["contract", "implementation", "abstract", "methods"]},
        {"q": "What is a data structure?", "keywords": ["organize", "store", "data", "access"]},
        {"q": "Why is exception handling needed?", "keywords": ["error", "exception", "handle", "program"]}
    ]
}

def get_db():
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with closing(get_db()) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                owner_id TEXT NOT NULL,
                filename TEXT NOT NULL,
                extracted_text TEXT NOT NULL DEFAULT '',
                skills TEXT NOT NULL,
                resume_score INTEGER NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        # Upgrade a legacy database without exposing its unowned entries.
        cols = {row["name"] for row in conn.execute("PRAGMA table_info(analyses)")}
        if "owner_id" not in cols:
            conn.execute("ALTER TABLE analyses ADD COLUMN owner_id TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS analyses_owner_idx ON analyses(owner_id, id)")

def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def extract_pdf_text(data):
    """Extract selectable text in memory. Do not save uploaded resumes."""
    if not data.startswith(b"%PDF-"):
        raise ValueError("Not a PDF")
    chunks = []
    length = 0
    with fitz.open(stream=data, filetype="pdf") as pdf:
        if pdf.needs_pass:
            raise ValueError("Password-protected PDF")
        if pdf.page_count > MAX_PDF_PAGES:
            raise ValueError("Too many pages")
        for page in pdf:
            chunk = page.get_text()
            length += len(chunk)
            if length > MAX_TEXT_CHARS:
                raise ValueError("Too much text")
            chunks.append(chunk)
    return "\n".join(chunks).strip()

def extract_skills(text):
    normalized = re.sub(r"\s+", " ", text.lower())
    found = []
    for skill in SKILLS:
        # Word boundaries avoid matching 'c' inside unrelated words.
        pattern = r"(?<![a-z0-9])" + re.escape(skill) + (r"(?![a-z0-9+#])" if skill == "c" else r"(?![a-z0-9])")
        if re.search(pattern, normalized):
            found.append(skill)
    return sorted(set(found))

def calculate_resume_score(text, skills):
    """A transparent heuristic score, not a validated hiring score."""
    score = 0
    if len(text) > 500:
        score += 20
    if re.search(r"\b(education|qualification|university|college)\b", text, re.I):
        score += 20
    if re.search(r"\b(project|projects)\b", text, re.I):
        score += 20
    if re.search(r"\b(experience|internship|employment)\b", text, re.I):
        score += 20
    score += min(20, len(skills) * 2)
    return min(score, 100)

def recommend_jobs(resume_text, user_skills):
    recommendations = []
    user_profile = resume_text + " " + " ".join(user_skills)
    corpus = [user_profile] + [job["description"] for job in JOBS]
    matrix = TfidfVectorizer(stop_words="english").fit_transform(corpus)
    scores = cosine_similarity(matrix[0:1], matrix[1:]).flatten()
    for job, score in sorted(zip(JOBS, scores), key=lambda item: item[1], reverse=True):
        matched = sorted(set(user_skills).intersection(job["required"]))
        missing = sorted(set(job["required"]) - set(user_skills))
        recommendations.append({
            "title": job["title"],
            "match": round(float(score) * 100),
            "matched": matched,
            "missing": missing
        })
    return recommendations

def learning_roadmap(missing_skills):
    resources = {
        "python": "Python fundamentals, functions, OOP and file handling",
        "sql": "SQL SELECT, JOIN, GROUP BY and subqueries",
        "machine learning": "Regression, classification, model evaluation",
        "pandas": "DataFrames, filtering, grouping and cleaning",
        "numpy": "Arrays, indexing and vectorized operations",
        "scikit-learn": "Preprocessing, model training and pipelines",
        "html": "Semantic HTML and forms",
        "css": "Flexbox, Grid and responsive design",
        "javascript": "DOM, events, fetch and ES6",
        "react": "Components, props, state and hooks",
        "git": "Commits, branches and GitHub workflow",
        "flask": "Routes, templates, forms and REST APIs",
        "rest api": "HTTP methods, JSON and status codes",
        "data structures": "Arrays, linked lists, stacks, queues and trees",
        "algorithms": "Searching, sorting and complexity analysis",
        "power bi": "Data modeling, visuals and DAX",
        "excel": "Formulas, pivot tables and charts"
    }
    return [(skill, resources.get(skill, f"Study {skill} fundamentals and complete a small practical project."))
            for skill in missing_skills]

@app.route("/")
def index():
    with closing(get_db()) as conn, conn:
        latest = conn.execute("SELECT filename, resume_score, created_at FROM analyses WHERE owner_id = ? ORDER BY id DESC LIMIT 1", (session["visitor_id"],)).fetchone()
        total = conn.execute("SELECT COUNT(*) AS count FROM analyses WHERE owner_id = ?", (session["visitor_id"],)).fetchone()["count"]
    return render_template("index.html", latest=latest, total=total)

@app.route("/analyze", methods=["GET", "POST"])
def analyze():
    if request.method == "GET":
        return render_template("analyze.html")
    file = request.files.get("resume")
    if not file or file.filename == "":
        flash("Please choose a PDF resume.", "danger")
        return redirect(url_for("analyze"))
    if not allowed_file(file.filename):
        flash("Only PDF files are supported.", "danger")
        return redirect(url_for("analyze"))

    filename = secure_filename(file.filename)[:200] or "resume.pdf"
    data = file.read(MAX_PDF_SIZE + 1)
    if len(data) > MAX_PDF_SIZE:
        flash("File is too large. Maximum upload size is 5 MB.", "danger")
        return redirect(url_for("analyze"))

    try:
        resume_text = extract_pdf_text(data)
    except (ValueError, RuntimeError, fitz.FileDataError, fitz.EmptyFileError):
        flash("Please upload a valid, unencrypted PDF with at most 50 pages and 100,000 characters of text.", "danger")
        return redirect(url_for("analyze"))

    if not resume_text:
        flash("No selectable text was found. Scanned PDFs need OCR; try an exported text PDF.", "warning")
        return redirect(url_for("analyze"))

    skills = extract_skills(resume_text)
    score = calculate_resume_score(resume_text, skills)
    recommendations = recommend_jobs(resume_text, skills)
    top_missing = []
    for item in recommendations[:3]:
        top_missing.extend(item["missing"])
    top_missing = sorted(set(top_missing))[:12]
    roadmap = learning_roadmap(top_missing)

    with closing(get_db()) as conn, conn:
        cursor = conn.execute(
            "INSERT INTO analyses (owner_id, filename, extracted_text, skills, resume_score, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (session["visitor_id"], filename, "", ", ".join(skills), score, datetime.now(timezone.utc).isoformat(timespec="seconds"))
        )
        analysis_id = cursor.lastrowid

    return render_template(
        "results.html", filename=filename, skills=skills, score=score,
        recommendations=recommendations, roadmap=roadmap, analysis_id=analysis_id
    )

@app.route("/interview", methods=["GET", "POST"])
def interview():
    roles = list(INTERVIEW_QUESTIONS.keys())
    if request.method == "GET":
        return render_template("interview.html", roles=roles, questions=None, selected_role=None, evaluation=None)
    role = request.form.get("role", "")
    if role not in INTERVIEW_QUESTIONS:
        flash("Please select a valid role.", "danger")
        return redirect(url_for("interview"))
    questions = INTERVIEW_QUESTIONS[role]
    answers = [request.form.get(f"answer_{i}", "") for i in range(len(questions))]
    if request.form.get("action") != "evaluate":
        return render_template("interview.html", roles=roles, questions=questions, selected_role=role, evaluation=None)
    results = []
    total = 0
    for question, answer in zip(questions, answers):
        normalized = answer.lower()
        hits = [word for word in question["keywords"] if re.search(r"(?<![a-z0-9])" + re.escape(word) + r"(?![a-z0-9])", normalized)]
        # Score based on relevant concept coverage; max 20 per question.
        score = min(20, round(len(hits) / max(1, len(question["keywords"])) * 20))
        total += score
        results.append({"question": question["q"], "answer": answer, "score": score, "hits": hits})
    evaluation = {"score": round(total / len(questions) * 5), "results": results}
    return render_template("interview.html", roles=roles, questions=questions, selected_role=role, evaluation=evaluation)

@app.route("/history")
def history():
    with closing(get_db()) as conn, conn:
        rows = conn.execute("SELECT id, filename, skills, resume_score, created_at FROM analyses WHERE owner_id = ? ORDER BY id DESC LIMIT 50", (session["visitor_id"],)).fetchall()
    return render_template("history.html", rows=rows)

@app.route("/history/clear", methods=["POST"])
def clear_history():
    with closing(get_db()) as conn, conn:
        conn.execute("DELETE FROM analyses WHERE owner_id = ?", (session["visitor_id"],))
    flash("Your analysis history was cleared.", "success")
    return redirect(url_for("history"))

@app.get("/health")
def health():
    try:
        with closing(get_db()) as conn:
            conn.execute("SELECT 1 FROM analyses LIMIT 1").fetchone()
    except sqlite3.Error:
        return {"status": "unavailable"}, 503
    return {"status": "ok"}, 200

@app.errorhandler(413)
def too_large(_error):
    flash("The submission is too large. Maximum PDF upload size is 5 MB.", "danger")
    return redirect(url_for("analyze"))

# Initialize before serving, including when imported as a WSGI application.
init_db()

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "5000")), debug=False)
