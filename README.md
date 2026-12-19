# ExamSecure AI – Smart AI-Based Exam Monitoring System

ExamSecure AI is a web-based examination monitoring system designed to help administrators monitor online examinations through webcam-based face detection and event tracking.

## Live Demo

**Live Website:** https://examsecure-ai.onrender.com

- Admin Username: `priyanka123`
- Admin Password: `1234567890`

**Deployment Note:** The project is deployed on Render for demonstration purposes. However, AI-based video detection and processing are currently not available in the live Render deployment due to server resource and deployment limitations. The detection functionality can be tested in the local environment.

## Technology Stack

- **Frontend:** HTML, CSS, JavaScript
- **Backend:** Python, Flask
- **Database:** MongoDB Atlas
- **Computer Vision:** OpenCV
- **AI Detection:** YOLO (project integration)
- **Deployment:** Render
- **Database Management:** MongoDB Atlas

## Key Features

- Admin login and dashboard.
- Student registration and login.
- Webcam-based monitoring interface.
- Face detection using OpenCV.
- Detection of zero-face and multiple-face situations.
- Event logging and monitoring.
- Admin dashboard with event management.
- Event filtering and CSV export.
- Dashboard settings management.
- Evidence snapshot storage in the local environment.

## Project Screenshots

Screenshots of the application interface and AI detection results are provided below for reference.

### Admin Login
![alt text](screenshots/AdminLogin.png)

### Admin Dashboard
![alt text](screenshots/Dashboard.png)

### AI Detection Result
![alt text](screenshots/StudentDetection.png)

### AI Suspicious Detection Result
![alt text](screenshots/SuspiciousDetection.png)

## Local Installation and Setup

### 1. Requirements

Install the following:

- Python 3.10–3.12
- MongoDB Community Server (if using local MongoDB)
- MongoDB Compass (optional, for viewing local database)
- VS Code

### 2. Clone the Repository

```bash
git clone https://github.com/priyanka20-coder/ExamSecure-AI.git
cd ExamSecure-AI
```

### 3. Create Virtual Environment

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure Environment Variables

Create a `.env` file using `.env.example`.

Set the following variables:

```env
FLASK_SECRET_KEY=your_secret_key
ADMIN_SETUP_KEY=your_admin_setup_key
MONGO_URI=your_mongodb_connection_string
```

Keep your `.env` file private. Never upload database credentials or secret keys to GitHub.

### 6. Run the Application

```bash
python app.py
```

Open the application:

http://127.0.0.1:5000

### 7. Create Admin Account

Open:

http://127.0.0.1:5000/setup-admin

Create the first administrator account using the `ADMIN_SETUP_KEY` configured in your `.env` file.

### 8. Student Monitoring

- Open `/student-register` to register a student.
- Sign in through `/student-login`.
- Allow webcam access.
- Click **Start exam & camera** to begin monitoring.

## MongoDB Collections

The application uses MongoDB to store:

- `users` – Admin and student accounts.
- `exams` – Student examination sessions and face-count information.
- `events` – Monitoring events and evidence filenames.
- `settings` – Admin dashboard preferences.

Passwords are stored as secure password hashes.

## Computer Vision Functionality

The local application includes:

- Browser-based webcam access.
- Frame capture and transmission to the Flask backend.
- OpenCV-based face detection.
- Zero-face and multiple-face event generation.
- Event logging with cooldown handling.
- Evidence snapshot storage.
- Admin dashboard monitoring and event management.

## Deployment Limitations

- The live application is hosted on Render.
- The website interface and available dashboard features can be accessed through the live URL.
- **AI-based video detection is currently not working on the live Render deployment.**
- Video detection results may not appear on the deployed website.
- For testing the actual webcam and video detection functionality, run the project locally.
- Local evidence snapshots are stored in the local project environment and are not automatically available on the deployed server.

## Important Notes

- This project is an academic prototype, not a certified examination proctoring solution.
- Face detection does not prove cheating.
- Face detection and face recognition are different; biometric identity matching is not implemented.
- Detection alerts should be reviewed by an invigilator.
- The system should be used with informed consent and institutional approval.

## Author

**Priyanka Chaturvedi**

B.Tech – Computer Science and Engineering