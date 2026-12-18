# ExamSecure AI — Flask + MongoDB Compass + OpenCV

This version keeps the supplied admin dashboard HTML and dashboard stylesheet as the base UI. The original dashboard layout, sidebar, cards, reports, event table and settings remain in place. The supplied login page visual concept is retained in the login template and stylesheet.

## Stack
- Frontend: HTML, CSS, JavaScript (existing dashboard UI)
- Backend: Python Flask
- Database: local MongoDB (`examsecure_ai`)
- GUI: MongoDB Compass
- Computer vision: OpenCV Haar-cascade face detection

## Windows setup
1. Install Python 3.10–3.12 and MongoDB Community Server. Start the MongoDB service. MongoDB Compass is used to view the data.
2. Extract this ZIP and open the folder in VS Code.
3. In PowerShell run:
   ```powershell
   py -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   copy .env.example .env
   ```
4. Edit `.env`. Set long random values for `FLASK_SECRET_KEY` and `ADMIN_SETUP_KEY`. Keep `.env` private.
5. Start the app: `python app.py`
6. Open `http://127.0.0.1:5000/setup-admin`, create the first admin using the `ADMIN_SETUP_KEY` value from `.env`, then sign in at `/`.
7. Student demo: open `/student-register`, create a student account, then sign in at `/student-login`. Allow webcam access and click **Start exam & camera**.
8. Open MongoDB Compass and connect to `mongodb://127.0.0.1:27017`. Refresh; the `examsecure_ai` database and its collections appear after the first document is inserted.

## MongoDB collections
- `users`: admin/student accounts (passwords are stored as Werkzeug password hashes)
- `exams`: student exam sessions and latest face count
- `events`: flagged events and evidence file names
- `settings`: admin dashboard preferences

## Current working CV features
- Student webcam access through the browser (camera permission required; use localhost).
- Browser sends a compressed frame every 2.5 seconds to Flask.
- OpenCV detects face count. Zero-face and multiple-face frames create rate-limited events (20-second cooldown per event type/session).
- Evidence snapshots are saved locally under `evidence/`; event metadata is stored in MongoDB.
- Admin dashboard polls MongoDB-backed summary/events every 8 seconds, supports filtering, resolving events, CSV export and saving settings.

## Important limitations (read before demo)
- This is an academic prototype, not a certified proctoring or cheating-detection product. A face count cannot prove cheating. An invigilator must review every alert.
- Face detection is implemented; biometric face recognition/identity matching is **not** implemented. Student account login verifies account credentials, not a live face identity.
- The current CV pipeline detects face absence/multiple faces. It does not yet detect phones, gaze direction, audio, or infer cheating. The dashboard keeps the supplied categories/sections for the intended project workflow; do not present unsupported categories as live detections.
- The existing dashboard still has sample-looking preview tiles and some static explanatory text to preserve its design. The student page is the actual webcam capture page.
- Use only with informed consent and institutional approval. Do not use automated flags as the sole basis for disciplinary action.

## Troubleshooting
- MongoDB connection refused: start MongoDB Community Server, then visit `/health`.
- Camera permission denied: allow camera access in the browser; test at `http://127.0.0.1:5000` rather than opening HTML files directly.
- No database visible: create the first admin or student; MongoDB creates the database on first write. Refresh Compass.
- Port busy: change `PORT` in `.env`.
