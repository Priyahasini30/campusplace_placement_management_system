"""
Database initialization and demonstration data seeder for the
Placement Management System (SQLite3).
"""

import os
import sqlite3
from werkzeug.security import generate_password_hash

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "placement.db")
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")


def get_db_connection(db_path: str = DB_PATH) -> sqlite3.Connection:
    """Create and return a SQLite connection with foreign keys enabled."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def create_tables(conn: sqlite3.Connection) -> None:
    """Create all 9 normalized relational tables if they do not exist."""
    cursor = conn.cursor()

    cursor.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL CHECK(role IN ('student', 'officer', 'company', 'admin')),
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE NOT NULL,
            roll_number TEXT UNIQUE NOT NULL,
            branch TEXT NOT NULL,
            cgpa REAL NOT NULL DEFAULT 0.0,
            phone TEXT DEFAULT '',
            resume_filename TEXT DEFAULT '',
            placement_status TEXT NOT NULL DEFAULT 'Unplaced',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS companies (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE NOT NULL,
            company_name TEXT NOT NULL,
            industry TEXT DEFAULT '',
            location TEXT DEFAULT '',
            website TEXT DEFAULT '',
            hr_contact TEXT DEFAULT '',
            description TEXT DEFAULT '',
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS placement_drives (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            drive_title TEXT NOT NULL,
            company_id INTEGER NOT NULL,
            drive_date TEXT NOT NULL,
            venue TEXT NOT NULL,
            description TEXT DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Upcoming',
            created_by INTEGER,
            FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            company_id INTEGER NOT NULL,
            drive_id INTEGER,
            title TEXT NOT NULL,
            description TEXT DEFAULT '',
            package_lpa REAL NOT NULL,
            min_cgpa REAL NOT NULL DEFAULT 0.0,
            eligible_branches TEXT NOT NULL DEFAULT 'ALL',
            vacancies INTEGER NOT NULL DEFAULT 1,
            deadline TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Open',
            FOREIGN KEY (company_id) REFERENCES companies(id) ON DELETE CASCADE,
            FOREIGN KEY (drive_id) REFERENCES placement_drives(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS applications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            status TEXT NOT NULL DEFAULT 'Applied',
            applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(job_id, student_id),
            FOREIGN KEY (job_id) REFERENCES jobs(id) ON DELETE CASCADE,
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS interviews (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            application_id INTEGER NOT NULL,
            interview_date TEXT NOT NULL,
            interview_time TEXT NOT NULL,
            mode TEXT NOT NULL DEFAULT 'Online',
            meeting_link_or_venue TEXT NOT NULL,
            remarks TEXT DEFAULT '',
            FOREIGN KEY (application_id) REFERENCES applications(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            target_role TEXT NOT NULL DEFAULT 'all',
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
        );

        CREATE TABLE IF NOT EXISTS activity_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            action TEXT NOT NULL,
            timestamp TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
        );
        """
    )
    conn.commit()


def seed_demo_data(conn: sqlite3.Connection) -> bool:
    """
    Seed realistic demonstration accounts, companies, drives, jobs,
    applications, scheduled interview, notifications, and initial logs.
    Idempotent: skips seeding if users already exist.
    Returns True if seeding was executed, False if already seeded.
    """
    cursor = conn.cursor()
    existing_users = cursor.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing_users > 0:
        return False

    # 1. Admin & Placement Officer
    cursor.execute(
        "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, ?, 1)",
        ("Dr. Rajeshwari Menon", "admin@college.edu", generate_password_hash("admin123"), "admin"),
    )
    admin_user_id = cursor.lastrowid

    cursor.execute(
        "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, ?, 1)",
        ("Prof. Suresh Babu", "tpo@college.edu", generate_password_hash("officer123"), "officer"),
    )
    officer_user_id = cursor.lastrowid

    # 2. Companies (3)
    companies_seed = [
        (
            "Ananya Iyer",
            "hr@tcs.com",
            "company123",
            "TCS",
            "IT Services & Consulting",
            "Hyderabad / Pan-India",
            "https://www.tcs.com",
            "+91-9848011223",
            "Tata Consultancy Services is a global leader in IT services, digital engineering, and business solutions.",
        ),
        (
            "Karthik Nair",
            "hr@infosys.com",
            "company123",
            "Infosys",
            "Digital Services & Consulting",
            "Bengaluru / Pune",
            "https://www.infosys.com",
            "+91-9848044556",
            "Infosys is a global leader in next-generation digital services, AI platforms, and cloud consulting.",
        ),
        (
            "Meera Krishnan",
            "hr@accenture.com",
            "company123",
            "Accenture",
            "Technology & Strategy Consulting",
            "Hyderabad / Chennai",
            "https://www.accenture.com",
            "+91-9848077889",
            "Accenture partners with enterprises worldwide to build digital cores, cloud solutions, and intelligent operations.",
        ),
    ]

    company_ids = {}
    for hr_name, email, pwd, cname, industry, location, website, contact, desc in companies_seed:
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, 'company', 1)",
            (hr_name, email, generate_password_hash(pwd)),
        )
        uid = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO companies (user_id, company_name, industry, location, website, hr_contact, description)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, cname, industry, location, website, contact, desc),
        )
        company_ids[cname] = cursor.lastrowid

    # 3. Students (4)
    students_seed = [
        ("Rahul Sharma", "rahul@student.edu", "student123", "23BQ1A4201", "AI&DS", 8.6, "9876543210", "Unplaced"),
        ("Priya Reddy", "priya@student.edu", "student123", "23BQ1A0512", "CSE", 9.1, "9876543211", "Placed"),
        ("Arjun Kumar", "arjun@student.edu", "student123", "23BQ1A0418", "ECE", 6.8, "9876543212", "Unplaced"),
        ("Sneha Verma", "sneha@student.edu", "student123", "23BQ1A0545", "CSE", 7.9, "9876543213", "Unplaced"),
    ]

    student_ids = {}
    for name, email, pwd, roll, branch, cgpa, phone, pstatus in students_seed:
        cursor.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, 'student', 1)",
            (name, email, generate_password_hash(pwd)),
        )
        uid = cursor.lastrowid
        cursor.execute(
            """
            INSERT INTO students (user_id, roll_number, branch, cgpa, phone, resume_filename, placement_status)
            VALUES (?, ?, ?, ?, ?, '', ?)
            """,
            (uid, roll, branch, cgpa, phone, pstatus),
        )
        student_ids[roll] = cursor.lastrowid

    # 4. Placement Drives (2)
    cursor.execute(
        """
        INSERT INTO placement_drives (drive_title, company_id, drive_date, venue, description, status, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "TCS Digital & AI Campus Drive 2026",
            company_ids["TCS"],
            "2026-12-05",
            "Main Auditorium, Block A",
            "On-campus recruitment drive for B.Tech final-year students covering Digital Software Engineering and Data/AI roles.",
            "Upcoming",
            officer_user_id,
        ),
    )
    drive_tcs_id = cursor.lastrowid

    cursor.execute(
        """
        INSERT INTO placement_drives (drive_title, company_id, drive_date, venue, description, status, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            "Infosys Specialist Programmer Drive 2026",
            company_ids["Infosys"],
            "2026-12-12",
            "Placement Seminar Hall & Virtual Panel",
            "High-package campus hiring drive for strong problem solvers and full-stack developers.",
            "Upcoming",
            officer_user_id,
        ),
    )
    drive_infy_id = cursor.lastrowid

    # 5. Jobs (4)
    jobs_seed = [
        (
            company_ids["TCS"],
            drive_tcs_id,
            "TCS Digital - Software Engineer",
            "Design, build, and maintain enterprise web applications and cloud microservices using Python, Java, and modern front-end frameworks.",
            7.5,
            7.5,
            "CSE,AI&DS,IT,ECE",
            15,
            "2026-12-02",
            "Open",
        ),
        (
            company_ids["Infosys"],
            drive_infy_id,
            "Specialist Programmer (SP)",
            "Work on rapid prototyping, distributed systems, and advanced algorithmic engineering for global enterprise clients.",
            9.5,
            8.0,
            "CSE,AI&DS,IT",
            8,
            "2026-12-10",
            "Open",
        ),
        (
            company_ids["Accenture"],
            None,
            "Associate Software Engineer (ASE)",
            "Collaborate across agile delivery squads to build, test, and deploy full-stack cloud and automation applications.",
            6.5,
            6.5,
            "ALL",
            25,
            "2026-12-18",
            "Open",
        ),
        (
            company_ids["TCS"],
            drive_tcs_id,
            "Data & AI Analyst",
            "Develop machine learning pipelines, SQL analytics dashboards, and generative AI prototypes for business units.",
            8.2,
            7.5,
            "CSE,AI&DS",
            10,
            "2026-12-15",
            "Open",
        ),
    ]

    job_ids = []
    for row in jobs_seed:
        cursor.execute(
            """
            INSERT INTO jobs (
                company_id, drive_id, title, description, package_lpa,
                min_cgpa, eligible_branches, vacancies, deadline, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            row,
        )
        job_ids.append(cursor.lastrowid)

    # 6. Sample Applications (3)
    # App 1: Rahul Sharma -> TCS Digital (Interview Scheduled)
    cursor.execute(
        "INSERT INTO applications (job_id, student_id, status) VALUES (?, ?, ?)",
        (job_ids[0], student_ids["23BQ1A4201"], "Interview Scheduled"),
    )
    app_rahul_id = cursor.lastrowid

    # App 2: Priya Reddy -> Infosys Specialist Programmer (Selected)
    cursor.execute(
        "INSERT INTO applications (job_id, student_id, status) VALUES (?, ?, ?)",
        (job_ids[1], student_ids["23BQ1A0512"], "Selected"),
    )

    # App 3: Sneha Verma -> Accenture ASE (Shortlisted)
    cursor.execute(
        "INSERT INTO applications (job_id, student_id, status) VALUES (?, ?, ?)",
        (job_ids[2], student_ids["23BQ1A0545"], "Shortlisted"),
    )

    # 7. Scheduled Interview (1)
    cursor.execute(
        """
        INSERT INTO interviews (application_id, interview_date, interview_time, mode, meeting_link_or_venue, remarks)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            app_rahul_id,
            "2026-12-06",
            "10:30 AM",
            "Online",
            "https://meet.google.com/tcs-campus-panel1",
            "Technical + HR Interview Round. Keep updated resume and college ID ready.",
        ),
    )

    # 8. Notifications (2)
    cursor.execute(
        """
        INSERT INTO notifications (title, message, target_role, created_by)
        VALUES (?, ?, ?, ?)
        """,
        (
            "TCS Digital Campus Drive Registration Open",
            "Eligible final-year students (CGPA >= 7.5) are advised to upload their latest PDF resume and apply before December 2, 2026.",
            "student",
            officer_user_id,
        ),
    )
    cursor.execute(
        """
        INSERT INTO notifications (title, message, target_role, created_by)
        VALUES (?, ?, ?, ?)
        """,
        (
            "Pre-Placement Talk & Verification Schedule",
            "All registered recruiters and students are requested to attend the Pre-Placement Orientation in Main Auditorium at 9:30 AM.",
            "all",
            officer_user_id,
        ),
    )

    # 9. Initial Activity Logs
    logs_seed = [
        (admin_user_id, "Initialized Placement Management System database and verified RBAC roles."),
        (officer_user_id, "Created placement drive: TCS Digital & AI Campus Drive 2026."),
        (officer_user_id, "Scheduled Online interview for Rahul Sharma (23BQ1A4201) — TCS Digital."),
        (officer_user_id, "Published selection result: Priya Reddy (23BQ1A0512) placed at Infosys (9.5 LPA)."),
    ]
    cursor.executemany(
        "INSERT INTO activity_logs (user_id, action) VALUES (?, ?)",
        logs_seed,
    )

    conn.commit()
    return True


def init_db(db_path: str = DB_PATH) -> bool:
    """Ensure upload folder, SQLite tables, and initial demo seed data exist."""
    os.makedirs(UPLOAD_DIR, exist_ok=True)
    conn = get_db_connection(db_path)
    try:
        create_tables(conn)
        seeded = seed_demo_data(conn)
        return seeded
    finally:
        conn.close()


def log_activity(user_id, action: str, db_path: str = DB_PATH) -> None:
    """Record a system audit entry in activity_logs."""
    conn = get_db_connection(db_path)
    try:
        conn.execute(
            "INSERT INTO activity_logs (user_id, action) VALUES (?, ?)",
            (user_id, action),
        )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    was_seeded = init_db()
    if was_seeded:
        print(f"[OK] Database initialized and seeded with demo data at: {DB_PATH}")
    else:
        print(f"[OK] Database schema verified (already seeded) at: {DB_PATH}")
