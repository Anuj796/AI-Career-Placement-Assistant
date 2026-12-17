"""Smoke and regression tests; use unittest, no extra test dependencies."""
import io
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

import fitz

# Set configuration before importing the WSGI app.
temporary_data = tempfile.TemporaryDirectory()
os.environ["DATA_DIR"] = temporary_data.name
os.environ["APP_ENV"] = "development"
os.environ["COOKIE_SECURE"] = "0"
os.environ["SECRET_KEY"] = "test-only-unpredictability-not-required"
from app import app, DB_PATH, extract_skills


def pdf(text):
    with fitz.open() as document:
        page = document.new_page()
        if text:
            page.insert_text((50, 50), text)
        return io.BytesIO(document.tobytes())


class CareerAssistantTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def token(self, client=None):
        client = client or self.client
        self.assertEqual(client.get("/").status_code, 200)
        with client.session_transaction() as session:
            return session["csrf_token"]

    def upload(self, file, filename="test-private-resume.pdf"):
        return self.client.post(
            "/analyze",
            data={"csrf_token": self.token(), "resume": (file, filename)},
            content_type="multipart/form-data", follow_redirects=True,
        )

    def test_public_pages_and_health(self):
        for path in ("/", "/analyze", "/interview", "/history"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(self.client.get("/health").json, {"status": "ok"})

    def test_resume_analysis_history_and_privacy(self):
        self.assertTrue(Path(DB_PATH).exists())
        response = self.upload(pdf("Education: University. Projects: Python, Flask, SQL, Git."))
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Your career insights", response.data)
        self.assertIn(b"Python Developer", response.data)
        self.assertIn(b"python", response.data)
        history = self.client.get("/history")
        self.assertIn(b"test-private-resume.pdf", history.data)
        with self.client.session_transaction() as session:
            owner_id = session["visitor_id"]
        with sqlite3.connect(DB_PATH) as conn:
            row = conn.execute("SELECT extracted_text FROM analyses WHERE owner_id=?", (owner_id,)).fetchone()
            self.assertEqual(row[0], "")
        stranger = app.test_client()
        self.assertNotIn(b"test-private-resume.pdf", stranger.get("/history").data)
        self.assertNotIn(b"test-private-resume.pdf", stranger.get("/").data)
        stranger.post("/history/clear", data={"csrf_token": self.token(stranger)})
        self.assertIn(b"test-private-resume.pdf", self.client.get("/history").data)
        result = self.client.post("/history/clear", data={"csrf_token": self.token()}, follow_redirects=True)
        self.assertIn(b"No analyses yet", result.data)

    def test_invalid_and_blank_pdfs(self):
        invalid = self.upload(io.BytesIO(b"not a PDF"))
        self.assertIn(b"valid, unencrypted PDF", invalid.data)
        blank = self.upload(pdf(""))
        self.assertIn(b"No selectable text", blank.data)
        wrong_extension = self.upload(io.BytesIO(b"hello"), "resume.txt")
        self.assertIn(b"Only PDF", wrong_extension.data)

    def test_oversized_pdf(self):
        response = self.upload(io.BytesIO(b"x" * (5 * 1024 * 1024 + 1)))
        self.assertIn(b"too large", response.data)
        response = self.upload(io.BytesIO(b"x" * (6 * 1024 * 1024)))
        self.assertIn(b"too large", response.data)

    def test_interview_load_and_evaluate(self):
        token = self.token()
        response = self.client.post("/interview", data={
            "csrf_token": token, "action": "load", "role": "Python Developer",
        })
        self.assertIn(b"tuple", response.data)
        response = self.client.post("/interview", data={
            "csrf_token": token, "action": "evaluate", "role": "Python Developer",
            "answer_0": "Lists are mutable, tuples immutable. You can change and modify a list.",
        })
        self.assertIn(b"Practice feedback: 20/100", response.data)
        response = self.client.post("/interview", data={
            "csrf_token": token, "action": "load", "role": "Frontend Developer",
        })
        self.assertIn(b"responsive web design", response.data)
        self.assertNotIn(b"tuple in Python", response.data)

    def test_invalid_csrf(self):
        self.token()
        self.assertEqual(self.client.post("/history/clear", data={"csrf_token": "wrong"}).status_code, 400)

    def test_skill_boundaries(self):
        self.assertEqual(extract_skills("C++ and JavaScript"), ["c++", "javascript"])


if __name__ == "__main__":
    unittest.main()
