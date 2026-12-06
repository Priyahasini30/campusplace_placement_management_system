# campusplace_placement_management_system
this is my small project created as a solution for placement management in a college
# Placement Management System (PMS)

A full-stack web application built for **Software Engineering Project-Based Learning (PBL)** to centralize and streamline college placement operations across **Students**, **Placement Officers**, **Companies / Recruiters**, and **Administrators**[cite: 1, 3].

## Overview

Manual placement tracking often leads to scattered records, eligibility confusion, duplicate applications, and slow status updates[cite: 1]. This portal provides role-based workflows for profile and resume management, placement drives, automated CGPA and branch eligibility checks, job applications, interview scheduling, selection updates, and placement reporting[cite: 1, 3, 4].

## Team & Supervision

* **Course:** II Year B. Tech – I Sem (Common to CSE & CSE(AI))[cite: 1]
* **Department:** Computer Science and Engineering (AI & DS), VVITU[cite: 1, 24]
* **Supervisor:** Dr. P. Srinivasa Rao, M.Tech, Ph.D, Professor
* **Team Members:**
  * P. Pavan (`2025DADBT10208`)[cite: 1]
  * P. Sushanth (`2025DADBT10209`)[cite: 1]
  * P. Priya Hasini (`2025DADBT10210`)[cite: 1]
  * P. Tejaswi (`2025DADBT10211`)[cite: 1]
  * P. Puneet (`2025DADBT10212`)[cite: 1]

## Tech Stack

* **Backend:** Python, Flask, Werkzeug[cite: 3, 9]
* **Frontend:** HTML5, CSS3, JavaScript, Bootstrap 5[cite: 1, 24]
* **Database:** SQLite3 (with 9 relational tables: `users`, `students`, `companies`, `placement_drives`, `jobs`, `applications`, `interviews`, `notifications`, and `activity_logs`)[cite: 4]
* **Deployment & Tools:** Git/GitHub, Gunicorn, Render (`Procfile`, `render.yaml`)[cite: 5, 7, 8, 9]

## Repository Structure

```text
campusplace_placement_management_system/
├── README.md
├── docs/
│   └── Placement_Management_System_PBL_Report.pdf
├── presentation/
│   └── PMS_Presentation.pptx
├── src/
│   ├── app.py
│   ├── database.py
│   ├── requirements.txt
│   ├── Procfile
│   ├── render.yaml
│   ├── static/
│   │   └── css/style.css
│   └── templates/
│       └── (HTML templates)
└── apis/
    └── ROUTES_AND_API_SPEC.md
Running LocallyInstall dependencies:Bashpip install -r requirements.txt
Start the Flask server:Bashpython app.py
Open in browser: Visit http://127.0.0.1:5000 (the database and demo accounts are initialized automatically on startup).   AI Tools & Assistance NoteAI tools were used during development to assist with:Structuring Flask route handlers, eligibility-checking logic, and SQLite schema/seeding helpers   Drafting Bootstrap UI templates, route/API documentation, and PBL report/presentation outlines   Reviewing code flow and debugging edge cases—with all generated code, queries, and documentation manually reviewed, tested, and verified by the team.
