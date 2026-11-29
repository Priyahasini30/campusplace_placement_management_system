"""
Placement Management System — Main Flask Application
Full-stack role-based campus recruitment portal (Student, Officer, Company, Admin).
"""

import os
import sqlite3
import time
from functools import wraps
from flask import (
    Flask,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from database import BASE_DIR, DB_PATH, UPLOAD_DIR, get_db_connection, init_db

app = Flask(__name__)
app.secret_key = os.environ.get("FLASK_SECRET_KEY", "pms-btech-navy-secure-2026-key")
app.config["UPLOAD_FOLDER"] = UPLOAD_DIR
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 5 MB max resume upload

ALLOWED_EXTENSIONS = {"pdf", "doc", "docx"}
BRANCHES = ["CSE", "AI&DS", "IT", "ECE", "EEE", "MECH", "CIVIL"]
APPLICATION_STATUSES = [
    "Applied",
    "Shortlisted",
    "Interview Scheduled",
    "Selected",
    "Rejected",
]

# Automatically initialize and seed SQLite database if not yet created
if not os.path.exists(DB_PATH):
    init_db(DB_PATH)
else:
    # Ensure upload folder and all 9 tables always exist
    init_db(DB_PATH)


# ---------------------------------------------------------------------------
# Database & Utility Helpers
# ---------------------------------------------------------------------------
def get_db() -> sqlite3.Connection:
    """Get request-scoped SQLite connection with foreign keys enabled."""
    if "db" not in g:
        g.db = get_db_connection(DB_PATH)
    return g.db


@app.teardown_appcontext
def close_db(exception=None):
    """Close SQLite connection at end of request."""
    db = g.pop("db", None)
    if db is not None:
        db.close()


def record_activity(user_id, action: str) -> None:
    """Write an audit log entry to activity_logs."""
    db = get_db()
    db.execute(
        "INSERT INTO activity_logs (user_id, action) VALUES (?, ?)",
        (user_id, action),
    )
    db.commit()


def allowed_file(filename: str) -> bool:
    """Validate uploaded resume file extension."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def check_eligibility(
    student_cgpa: float,
    student_branch: str,
    job_min_cgpa: float,
    job_eligible_branches: str,
):
    """
    Automated Eligibility Engine:
    Checks student.cgpa >= job.min_cgpa and student.branch in job.eligible_branches (or ALL).
    Returns (is_eligible: bool, reasons: list[str]).
    """
    reasons = []
    s_cgpa = float(student_cgpa or 0.0)
    j_cgpa = float(job_min_cgpa or 0.0)
    if s_cgpa < j_cgpa:
        reasons.append(f"CGPA {s_cgpa:.2f} < min {j_cgpa:.2f}")

    raw_branches = (job_eligible_branches or "ALL").strip()
    allowed = [b.strip().upper() for b in raw_branches.split(",") if b.strip()]
    s_branch = (student_branch or "").strip().upper()
    if "ALL" not in allowed and s_branch not in allowed:
        reasons.append(f"Branch {student_branch} not in {raw_branches}")

    return (len(reasons) == 0), reasons


def dashboard_url_for_role(role: str) -> str:
    """Return the canonical dashboard endpoint URL for a user role."""
    mapping = {
        "student": "student_dashboard",
        "officer": "officer_dashboard",
        "company": "company_dashboard",
        "admin": "admin_dashboard",
    }
    return url_for(mapping.get(role, "index"))


def sync_student_placement_status(db: sqlite3.Connection, student_id: int) -> None:
    """Keep students.placement_status consistent with any 'Selected' application."""
    selected_count = db.execute(
        "SELECT COUNT(*) FROM applications WHERE student_id = ? AND status = 'Selected'",
        (student_id,),
    ).fetchone()[0]
    new_status = "Placed" if selected_count > 0 else "Unplaced"
    db.execute(
        "UPDATE students SET placement_status = ? WHERE id = ?",
        (new_status, student_id),
    )


# ---------------------------------------------------------------------------
# Authentication & RBAC Decorators
# ---------------------------------------------------------------------------
def login_required(view_func):
    """Ensure the user is authenticated and their account is still active."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        if not user_id:
            flash("Please log in to access that page.", "warning")
            return redirect(url_for("login"))

        db = get_db()
        user = db.execute(
            "SELECT id, name, email, role, is_active FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        if not user or not user["is_active"]:
            session.clear()
            flash("Your session has expired or your account is inactive.", "danger")
            return redirect(url_for("login"))

        # Keep session synced with DB updates
        session["name"] = user["name"]
        session["email"] = user["email"]
        session["role"] = user["role"]
        return view_func(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles):
    """Restrict access strictly to specified roles."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            role = session.get("role")
            if role not in allowed_roles:
                flash("Access denied: you do not have permission to view that page.", "danger")
                return redirect(dashboard_url_for_role(role))
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


@app.context_processor
def inject_globals():
    """Inject common template variables across all Jinja2 views."""
    current_user = None
    if session.get("user_id"):
        current_user = {
            "id": session.get("user_id"),
            "name": session.get("name"),
            "email": session.get("email"),
            "role": session.get("role"),
        }
    return {
        "current_user": current_user,
        "branches_list": BRANCHES,
        "application_statuses": APPLICATION_STATUSES,
    }


@app.errorhandler(413)
def file_too_large(e):
    flash("Uploaded file is too large. Maximum allowed resume size is 5 MB.", "danger")
    return redirect(request.referrer or url_for("index"))


# ---------------------------------------------------------------------------
# Public Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    db = get_db()
    total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    placed_students = db.execute(
        "SELECT COUNT(*) FROM students WHERE placement_status = 'Placed'"
    ).fetchone()[0]
    partner_companies = db.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    active_jobs = db.execute(
        "SELECT COUNT(*) FROM jobs WHERE status = 'Open'"
    ).fetchone()[0]
    max_pkg_row = db.execute("SELECT MAX(package_lpa) FROM jobs").fetchone()[0]
    highest_package = round(float(max_pkg_row or 0.0), 1)
    placement_rate = (
        round((placed_students / total_students) * 100, 1) if total_students else 0.0
    )

    upcoming_drives = db.execute(
        """
        SELECT pd.*, c.company_name, c.industry, c.location
        FROM placement_drives pd
        JOIN companies c ON pd.company_id = c.id
        ORDER BY pd.drive_date ASC
        LIMIT 6
        """
    ).fetchall()

    featured_companies = db.execute(
        """
        SELECT c.*,
               (SELECT COUNT(*) FROM jobs j WHERE j.company_id = c.id AND j.status = 'Open') AS open_jobs,
               (SELECT MAX(j.package_lpa) FROM jobs j WHERE j.company_id = c.id) AS top_package
        FROM companies c
        ORDER BY open_jobs DESC, c.company_name ASC
        LIMIT 6
        """
    ).fetchall()

    stats = {
        "total_students": total_students,
        "placed_students": placed_students,
        "partner_companies": partner_companies,
        "active_jobs": active_jobs,
        "highest_package": highest_package,
        "placement_rate": placement_rate,
    }
    return render_template(
        "index.html",
        stats=stats,
        upcoming_drives=upcoming_drives,
        featured_companies=featured_companies,
    )


@app.route("/about")
def about():
    return render_template("about.html")


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        if not name or not email or not subject or not message:
            flash("Please complete all required fields before submitting your inquiry.", "danger")
            return redirect(url_for("contact"))

        record_activity(
            session.get("user_id"),
            f"Contact inquiry from {name} ({email}) — Subject: {subject}",
        )
        flash(
            f"Thank you, {name}! Your message ('{subject}') has been sent to the Training & Placement Cell. We will respond via email shortly.",
            "success",
        )
        return redirect(url_for("contact"))

    return render_template("contact.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(dashboard_url_for_role(session.get("role")))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_number = request.form.get("roll_number", "").strip().upper()
        branch = request.form.get("branch", "").strip()
        cgpa_raw = request.form.get("cgpa", "").strip()
        phone = request.form.get("phone", "").strip()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not all([name, email, roll_number, branch, cgpa_raw, password]):
            flash("All required fields must be filled out.", "danger")
            return render_template("register.html")

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html")

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html")

        try:
            cgpa = float(cgpa_raw)
            if not (0.0 <= cgpa <= 10.0):
                raise ValueError()
        except ValueError:
            flash("CGPA must be a valid number between 0.0 and 10.0.", "danger")
            return render_template("register.html")

        db = get_db()
        if db.execute("SELECT id FROM users WHERE LOWER(email) = ?", (email,)).fetchone():
            flash("An account with this email already exists.", "danger")
            return render_template("register.html")

        if db.execute(
            "SELECT id FROM students WHERE UPPER(roll_number) = ?", (roll_number,)
        ).fetchone():
            flash("A student with this Roll Number is already registered.", "danger")
            return render_template("register.html")

        try:
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, 'student', 1)",
                (name, email, generate_password_hash(password)),
            )
            user_id = cur.lastrowid
            db.execute(
                """
                INSERT INTO students (user_id, roll_number, branch, cgpa, phone, resume_filename, placement_status)
                VALUES (?, ?, ?, ?, ?, '', 'Unplaced')
                """,
                (user_id, roll_number, branch, cgpa, phone),
            )
            db.commit()
            record_activity(user_id, f"New student self-registered: {name} ({roll_number}, {branch})")
            flash("Registration successful! Please log in with your credentials.", "success")
            return redirect(url_for("login"))
        except sqlite3.IntegrityError:
            db.rollback()
            flash("Registration failed due to duplicate email or roll number.", "danger")

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(dashboard_url_for_role(session.get("role")))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE LOWER(email) = ?", (email,)
        ).fetchone()

        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email address or password.", "danger")
            return render_template("login.html")

        if not user["is_active"]:
            flash(
                "Your account is currently deactivated. Please contact the Administrator.",
                "danger",
            )
            return render_template("login.html")

        session.clear()
        session["user_id"] = user["id"]
        session["name"] = user["name"]
        session["email"] = user["email"]
        session["role"] = user["role"]

        record_activity(user["id"], f"Logged into portal as {user['role']} ({user['email']})")
        flash(f"Welcome back, {user['name']}!", "success")
        return redirect(dashboard_url_for_role(user["role"]))

    return render_template("login.html")


@app.route("/logout")
def logout():
    user_id = session.get("user_id")
    email = session.get("email")
    if user_id:
        record_activity(user_id, f"Logged out ({email})")
    session.clear()
    flash("You have been logged out successfully.", "info")
    return redirect(url_for("login"))


@app.route("/uploads/<path:filename>")
@login_required
def download_resume(filename):
    """Serve uploaded resume securely with role-based verification."""
    safe_name = os.path.basename(filename)
    db = get_db()
    student = db.execute(
        "SELECT user_id, resume_filename FROM students WHERE resume_filename = ?",
        (safe_name,),
    ).fetchone()

    if not student:
        flash("Requested resume file was not found.", "danger")
        return redirect(dashboard_url_for_role(session.get("role")))

    if session.get("role") == "student" and student["user_id"] != session.get("user_id"):
        flash("Access denied: you can only access your own resume.", "danger")
        return redirect(url_for("student_profile"))

    file_path = os.path.join(app.config["UPLOAD_FOLDER"], safe_name)
    if not os.path.exists(file_path):
        flash("Resume file is missing from server storage.", "warning")
        return redirect(request.referrer or dashboard_url_for_role(session.get("role")))

    return send_from_directory(app.config["UPLOAD_FOLDER"], safe_name, as_attachment=False)


# ---------------------------------------------------------------------------
# STUDENT MODULE (/student/...)
# ---------------------------------------------------------------------------
@app.route("/student/dashboard")
@role_required("student")
def student_dashboard():
    db = get_db()
    student = db.execute(
        """
        SELECT s.*, u.name, u.email
        FROM students s
        JOIN users u ON s.user_id = u.id
        WHERE s.user_id = ?
        """,
        (session["user_id"],),
    ).fetchone()

    open_jobs = db.execute("SELECT * FROM jobs WHERE status = 'Open'").fetchall()
    eligible_count = 0
    for job in open_jobs:
        is_elig, _ = check_eligibility(
            student["cgpa"], student["branch"], job["min_cgpa"], job["eligible_branches"]
        )
        if is_elig:
            eligible_count += 1

    applied_count = db.execute(
        "SELECT COUNT(*) FROM applications WHERE student_id = ?", (student["id"],)
    ).fetchone()[0]

    interviews = db.execute(
        """
        SELECT i.*, j.title AS job_title, c.company_name, a.status AS app_status
        FROM interviews i
        JOIN applications a ON i.application_id = a.id
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        WHERE a.student_id = ?
        ORDER BY i.interview_date ASC
        """,
        (student["id"],),
    ).fetchall()

    recent_applications = db.execute(
        """
        SELECT a.*, j.title AS job_title, j.package_lpa, c.company_name
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        WHERE a.student_id = ?
        ORDER BY a.applied_at DESC
        LIMIT 5
        """,
        (student["id"],),
    ).fetchall()

    notifications = db.execute(
        """
        SELECT n.*, u.name AS author_name
        FROM notifications n
        LEFT JOIN users u ON n.created_by = u.id
        WHERE n.target_role IN ('all', 'student')
        ORDER BY n.created_at DESC
        LIMIT 6
        """
    ).fetchall()

    kpis = {
        "eligible_jobs": eligible_count,
        "applied_count": applied_count,
        "scheduled_interviews": len(interviews),
        "placement_status": student["placement_status"],
    }

    return render_template(
        "student_dashboard.html",
        student=student,
        kpis=kpis,
        interviews=interviews,
        recent_applications=recent_applications,
        notifications=notifications,
    )


@app.route("/student/profile", methods=["GET", "POST"])
@role_required("student")
def student_profile():
    db = get_db()
    student = db.execute(
        """
        SELECT s.*, u.name, u.email
        FROM students s
        JOIN users u ON s.user_id = u.id
        WHERE s.user_id = ?
        """,
        (session["user_id"],),
    ).fetchone()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        roll_number = request.form.get("roll_number", "").strip().upper()
        branch = request.form.get("branch", "").strip()
        cgpa_raw = request.form.get("cgpa", "").strip()
        phone = request.form.get("phone", "").strip()
        new_password = request.form.get("new_password", "").strip()

        if not all([name, email, roll_number, branch, cgpa_raw]):
            flash("Name, Email, Roll Number, Branch, and CGPA are required.", "danger")
            return redirect(url_for("student_profile"))

        try:
            cgpa = float(cgpa_raw)
            if not (0.0 <= cgpa <= 10.0):
                raise ValueError()
        except ValueError:
            flash("CGPA must be between 0.0 and 10.0.", "danger")
            return redirect(url_for("student_profile"))

        # Check email/roll uniqueness excluding self
        if db.execute(
            "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
            (email, session["user_id"]),
        ).fetchone():
            flash("That email address is already in use by another account.", "danger")
            return redirect(url_for("student_profile"))

        if db.execute(
            "SELECT id FROM students WHERE UPPER(roll_number) = ? AND id != ?",
            (roll_number, student["id"]),
        ).fetchone():
            flash("That Roll Number is already registered to another student.", "danger")
            return redirect(url_for("student_profile"))

        resume_filename = student["resume_filename"]
        file = request.files.get("resume")
        if file and file.filename:
            if not allowed_file(file.filename):
                flash("Invalid file format. Please upload PDF, DOC, or DOCX only.", "danger")
                return redirect(url_for("student_profile"))
            os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
            safe_orig = secure_filename(file.filename)
            new_filename = f"student_{student['id']}_{int(time.time())}_{safe_orig}"
            save_path = os.path.join(app.config["UPLOAD_FOLDER"], new_filename)
            file.save(save_path)

            # Remove previous resume if it existed
            if resume_filename:
                old_path = os.path.join(app.config["UPLOAD_FOLDER"], resume_filename)
                if os.path.exists(old_path):
                    try:
                        os.remove(old_path)
                    except OSError:
                        pass
            resume_filename = new_filename

        db.execute(
            "UPDATE users SET name = ?, email = ? WHERE id = ?",
            (name, email, session["user_id"]),
        )
        if new_password:
            if len(new_password) < 6:
                flash("New password must be at least 6 characters long.", "danger")
                return redirect(url_for("student_profile"))
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(new_password), session["user_id"]),
            )

        db.execute(
            """
            UPDATE students
            SET roll_number = ?, branch = ?, cgpa = ?, phone = ?, resume_filename = ?
            WHERE id = ?
            """,
            (roll_number, branch, cgpa, phone, resume_filename, student["id"]),
        )
        db.commit()
        session["name"] = name
        session["email"] = email
        record_activity(session["user_id"], f"Updated student profile ({roll_number}, CGPA: {cgpa})")
        flash("Profile updated successfully!", "success")
        return redirect(url_for("student_profile"))

    return render_template("profile.html", profile_role="student", student=student)


@app.route("/student/jobs")
@role_required("student")
def student_jobs():
    db = get_db()
    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (session["user_id"],)
    ).fetchone()

    jobs_rows = db.execute(
        """
        SELECT j.*, c.company_name, c.location, c.industry, pd.drive_title
        FROM jobs j
        JOIN companies c ON j.company_id = c.id
        LEFT JOIN placement_drives pd ON j.drive_id = pd.id
        WHERE j.status = 'Open'
        ORDER BY j.package_lpa DESC, j.deadline ASC
        """
    ).fetchall()

    apps_rows = db.execute(
        "SELECT job_id, status FROM applications WHERE student_id = ?",
        (student["id"],),
    ).fetchall()
    applied_map = {row["job_id"]: row["status"] for row in apps_rows}

    enriched_jobs = []
    for job in jobs_rows:
        is_elig, reasons = check_eligibility(
            student["cgpa"], student["branch"], job["min_cgpa"], job["eligible_branches"]
        )
        item = dict(job)
        item["is_eligible"] = is_elig
        item["ineligibility_reasons"] = reasons
        item["already_applied"] = job["id"] in applied_map
        item["application_status"] = applied_map.get(job["id"])
        enriched_jobs.append(item)

    return render_template(
        "jobs.html",
        view_role="student",
        student=student,
        jobs=enriched_jobs,
    )


@app.route("/student/apply/<int:job_id>", methods=["POST"])
@role_required("student")
def student_apply(job_id):
    db = get_db()
    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (session["user_id"],)
    ).fetchone()
    job = db.execute(
        """
        SELECT j.*, c.company_name
        FROM jobs j
        JOIN companies c ON j.company_id = c.id
        WHERE j.id = ?
        """,
        (job_id,),
    ).fetchone()

    if not job or job["status"] != "Open":
        flash("This job opening is no longer accepting applications.", "warning")
        return redirect(url_for("student_jobs"))

    is_elig, reasons = check_eligibility(
        student["cgpa"], student["branch"], job["min_cgpa"], job["eligible_branches"]
    )
    if not is_elig:
        flash(f"You are not eligible for {job['title']}: {'; '.join(reasons)}.", "danger")
        return redirect(url_for("student_jobs"))

    existing = db.execute(
        "SELECT id FROM applications WHERE job_id = ? AND student_id = ?",
        (job_id, student["id"]),
    ).fetchone()
    if existing:
        flash("You have already applied for this job.", "info")
        return redirect(url_for("student_jobs"))

    try:
        db.execute(
            "INSERT INTO applications (job_id, student_id, status) VALUES (?, ?, 'Applied')",
            (job_id, student["id"]),
        )
        db.commit()
        record_activity(
            session["user_id"],
            f"Applied for '{job['title']}' at {job['company_name']}",
        )
        flash(
            f"Successfully applied for {job['title']} at {job['company_name']}!",
            "success",
        )
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Duplicate application prevented.", "warning")

    return redirect(url_for("student_jobs"))


@app.route("/student/applications")
@role_required("student")
def student_applications():
    db = get_db()
    student = db.execute(
        "SELECT * FROM students WHERE user_id = ?", (session["user_id"],)
    ).fetchone()

    applications = db.execute(
        """
        SELECT a.*, j.title AS job_title, j.package_lpa, j.deadline,
               c.company_name, c.location,
               i.interview_date, i.interview_time, i.mode AS interview_mode,
               i.meeting_link_or_venue, i.remarks AS interview_remarks
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        LEFT JOIN interviews i ON i.id = (
            SELECT MAX(id) FROM interviews WHERE application_id = a.id
        )
        WHERE a.student_id = ?
        ORDER BY a.applied_at DESC
        """,
        (student["id"],),
    ).fetchall()

    return render_template(
        "applications.html",
        view_role="student",
        student=student,
        applications=applications,
    )


# ---------------------------------------------------------------------------
# PLACEMENT OFFICER MODULE (/officer/...)
# ---------------------------------------------------------------------------
@app.route("/officer/dashboard")
@role_required("officer")
def officer_dashboard():
    db = get_db()
    total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    placed_students = db.execute(
        "SELECT COUNT(*) FROM students WHERE placement_status = 'Placed'"
    ).fetchone()[0]
    partner_companies = db.execute("SELECT COUNT(*) FROM companies").fetchone()[0]
    active_jobs = db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'Open'").fetchone()[0]
    total_applications = db.execute("SELECT COUNT(*) FROM applications").fetchone()[0]
    placement_rate = (
        round((placed_students / total_students) * 100, 1) if total_students else 0.0
    )

    students = db.execute(
        """
        SELECT s.*, u.name, u.email, u.is_active,
               (SELECT COUNT(*) FROM applications a WHERE a.student_id = s.id) AS app_count
        FROM students s
        JOIN users u ON s.user_id = u.id
        ORDER BY s.cgpa DESC, u.name ASC
        """
    ).fetchall()

    companies = db.execute(
        """
        SELECT c.*, u.name AS hr_name, u.email AS hr_email,
               (SELECT COUNT(*) FROM jobs j WHERE j.company_id = c.id) AS job_count
        FROM companies c
        JOIN users u ON c.user_id = u.id
        ORDER BY c.company_name ASC
        """
    ).fetchall()

    drives = db.execute(
        """
        SELECT pd.*, c.company_name
        FROM placement_drives pd
        JOIN companies c ON pd.company_id = c.id
        ORDER BY pd.drive_date DESC
        """
    ).fetchall()

    recent_applications = db.execute(
        """
        SELECT a.*, u.name AS student_name, s.roll_number, s.branch, s.cgpa,
               j.title AS job_title, j.package_lpa, c.company_name
        FROM applications a
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        ORDER BY a.applied_at DESC
        LIMIT 8
        """
    ).fetchall()

    notifications = db.execute(
        """
        SELECT n.*, u.name AS author_name
        FROM notifications n
        LEFT JOIN users u ON n.created_by = u.id
        ORDER BY n.created_at DESC
        """
    ).fetchall()

    # Placement Summary Reports (Branch-wise & Company-wise)
    branch_report = db.execute(
        """
        SELECT branch,
               COUNT(*) AS total_count,
               SUM(CASE WHEN placement_status = 'Placed' THEN 1 ELSE 0 END) AS placed_count,
               ROUND(AVG(cgpa), 2) AS avg_cgpa
        FROM students
        GROUP BY branch
        ORDER BY placed_count DESC, branch ASC
        """
    ).fetchall()

    company_report = db.execute(
        """
        SELECT c.company_name,
               COUNT(DISTINCT j.id) AS total_jobs,
               COUNT(DISTINCT a.id) AS total_apps,
               SUM(CASE WHEN a.status = 'Selected' THEN 1 ELSE 0 END) AS selected_count,
               MAX(j.package_lpa) AS max_package
        FROM companies c
        LEFT JOIN jobs j ON j.company_id = c.id
        LEFT JOIN applications a ON a.job_id = j.id
        GROUP BY c.id
        ORDER BY selected_count DESC, c.company_name ASC
        """
    ).fetchall()

    kpis = {
        "total_students": total_students,
        "placed_students": placed_students,
        "partner_companies": partner_companies,
        "active_jobs": active_jobs,
        "total_applications": total_applications,
        "placement_rate": placement_rate,
    }

    return render_template(
        "officer_dashboard.html",
        kpis=kpis,
        students=students,
        companies=companies,
        drives=drives,
        recent_applications=recent_applications,
        notifications=notifications,
        branch_report=branch_report,
        company_report=company_report,
    )


@app.route("/officer/students/add", methods=["POST"])
@role_required("officer")
def officer_add_student():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    roll_number = request.form.get("roll_number", "").strip().upper()
    branch = request.form.get("branch", "").strip()
    cgpa_raw = request.form.get("cgpa", "0").strip()
    phone = request.form.get("phone", "").strip()
    password = request.form.get("password", "").strip() or "student123"
    placement_status = request.form.get("placement_status", "Unplaced").strip()

    try:
        cgpa = float(cgpa_raw)
        if not (0.0 <= cgpa <= 10.0):
            raise ValueError()
    except ValueError:
        flash("CGPA must be a valid number between 0.0 and 10.0.", "danger")
        return redirect(url_for("officer_dashboard") + "#students-section")

    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, 'student', 1)",
            (name, email, generate_password_hash(password)),
        )
        uid = cur.lastrowid
        db.execute(
            """
            INSERT INTO students (user_id, roll_number, branch, cgpa, phone, resume_filename, placement_status)
            VALUES (?, ?, ?, ?, ?, '', ?)
            """,
            (uid, roll_number, branch, cgpa, phone, placement_status),
        )
        db.commit()
        record_activity(session["user_id"], f"Officer added student: {name} ({roll_number})")
        flash(f"Student {name} ({roll_number}) added successfully.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Could not add student: Email or Roll Number already exists.", "danger")

    return redirect(url_for("officer_dashboard") + "#students-section")


@app.route("/officer/students/edit/<int:student_id>", methods=["POST"])
@role_required("officer")
def officer_edit_student(student_id):
    name = request.form.get("name", "").strip()
    roll_number = request.form.get("roll_number", "").strip().upper()
    branch = request.form.get("branch", "").strip()
    cgpa_raw = request.form.get("cgpa", "0").strip()
    phone = request.form.get("phone", "").strip()
    placement_status = request.form.get("placement_status", "Unplaced").strip()

    try:
        cgpa = float(cgpa_raw)
        if not (0.0 <= cgpa <= 10.0):
            raise ValueError()
    except ValueError:
        flash("CGPA must be between 0.0 and 10.0.", "danger")
        return redirect(url_for("officer_dashboard") + "#students-section")

    db = get_db()
    student = db.execute("SELECT user_id FROM students WHERE id = ?", (student_id,)).fetchone()
    if not student:
        flash("Student record not found.", "danger")
        return redirect(url_for("officer_dashboard") + "#students-section")

    try:
        db.execute("UPDATE users SET name = ? WHERE id = ?", (name, student["user_id"]))
        db.execute(
            """
            UPDATE students
            SET roll_number = ?, branch = ?, cgpa = ?, phone = ?, placement_status = ?
            WHERE id = ?
            """,
            (roll_number, branch, cgpa, phone, placement_status, student_id),
        )
        db.commit()
        record_activity(
            session["user_id"],
            f"Officer updated student {roll_number} (CGPA: {cgpa}, Status: {placement_status})",
        )
        flash(f"Updated student record for {name}.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Update failed: Roll Number already belongs to another student.", "danger")

    return redirect(url_for("officer_dashboard") + "#students-section")


@app.route("/officer/students/delete/<int:student_id>", methods=["POST"])
@role_required("officer")
def officer_delete_student(student_id):
    db = get_db()
    student = db.execute(
        "SELECT s.user_id, s.roll_number, u.name FROM students s JOIN users u ON s.user_id = u.id WHERE s.id = ?",
        (student_id,),
    ).fetchone()
    if student:
        db.execute("DELETE FROM users WHERE id = ?", (student["user_id"],))
        db.commit()
        record_activity(
            session["user_id"],
            f"Officer deleted student {student['name']} ({student['roll_number']})",
        )
        flash(f"Deleted student {student['name']} ({student['roll_number']}).", "info")
    return redirect(url_for("officer_dashboard") + "#students-section")


@app.route("/officer/companies/add", methods=["POST"])
@role_required("officer")
def officer_add_company():
    company_name = request.form.get("company_name", "").strip()
    hr_name = request.form.get("hr_name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "").strip() or "company123"
    industry = request.form.get("industry", "").strip()
    location = request.form.get("location", "").strip()
    website = request.form.get("website", "").strip()
    hr_contact = request.form.get("hr_contact", "").strip()
    description = request.form.get("description", "").strip()

    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, 'company', 1)",
            (hr_name or company_name, email, generate_password_hash(password)),
        )
        uid = cur.lastrowid
        db.execute(
            """
            INSERT INTO companies (user_id, company_name, industry, location, website, hr_contact, description)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (uid, company_name, industry, location, website, hr_contact, description),
        )
        db.commit()
        record_activity(session["user_id"], f"Officer onboarded company: {company_name}")
        flash(f"Company '{company_name}' added successfully.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Could not add company: HR email is already registered.", "danger")

    return redirect(url_for("officer_dashboard") + "#companies-section")


@app.route("/officer/companies/delete/<int:company_id>", methods=["POST"])
@role_required("officer")
def officer_delete_company(company_id):
    db = get_db()
    comp = db.execute(
        "SELECT user_id, company_name FROM companies WHERE id = ?", (company_id,)
    ).fetchone()
    if comp:
        db.execute("DELETE FROM users WHERE id = ?", (comp["user_id"],))
        db.commit()
        record_activity(session["user_id"], f"Officer removed company: {comp['company_name']}")
        flash(f"Company '{comp['company_name']}' and its associated postings were removed.", "info")
    return redirect(url_for("officer_dashboard") + "#companies-section")


@app.route("/officer/drives/add", methods=["POST"])
@role_required("officer")
def officer_add_drive():
    drive_title = request.form.get("drive_title", "").strip()
    company_id = request.form.get("company_id", type=int)
    drive_date = request.form.get("drive_date", "").strip()
    venue = request.form.get("venue", "").strip()
    description = request.form.get("description", "").strip()
    status = request.form.get("status", "Upcoming").strip()

    if not all([drive_title, company_id, drive_date, venue]):
        flash("Drive Title, Company, Date, and Venue are required.", "danger")
        return redirect(url_for("officer_dashboard") + "#drives-section")

    db = get_db()
    db.execute(
        """
        INSERT INTO placement_drives (drive_title, company_id, drive_date, venue, description, status, created_by)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (drive_title, company_id, drive_date, venue, description, status, session["user_id"]),
    )
    db.commit()
    record_activity(session["user_id"], f"Created placement drive: {drive_title}")
    flash(f"Placement drive '{drive_title}' created successfully!", "success")
    return redirect(url_for("officer_dashboard") + "#drives-section")


@app.route("/officer/drives/status/<int:drive_id>", methods=["POST"])
@role_required("officer")
def officer_update_drive_status(drive_id):
    status = request.form.get("status", "Upcoming").strip()
    db = get_db()
    db.execute("UPDATE placement_drives SET status = ? WHERE id = ?", (status, drive_id))
    db.commit()
    record_activity(session["user_id"], f"Updated drive #{drive_id} status to {status}")
    flash("Placement drive status updated.", "success")
    return redirect(url_for("officer_dashboard") + "#drives-section")


@app.route("/officer/drives/delete/<int:drive_id>", methods=["POST"])
@role_required("officer")
def officer_delete_drive(drive_id):
    db = get_db()
    drive = db.execute("SELECT drive_title FROM placement_drives WHERE id = ?", (drive_id,)).fetchone()
    if drive:
        db.execute("DELETE FROM placement_drives WHERE id = ?", (drive_id,))
        db.commit()
        record_activity(session["user_id"], f"Deleted placement drive: {drive['drive_title']}")
        flash(f"Deleted placement drive '{drive['drive_title']}'.", "info")
    return redirect(url_for("officer_dashboard") + "#drives-section")


@app.route("/officer/notifications/add", methods=["POST"])
@role_required("officer")
def officer_add_notification():
    title = request.form.get("title", "").strip()
    message = request.form.get("message", "").strip()
    target_role = request.form.get("target_role", "all").strip()

    if not title or not message:
        flash("Notification title and message are required.", "danger")
        return redirect(url_for("officer_dashboard") + "#notifications-section")

    db = get_db()
    db.execute(
        "INSERT INTO notifications (title, message, target_role, created_by) VALUES (?, ?, ?, ?)",
        (title, message, target_role, session["user_id"]),
    )
    db.commit()
    record_activity(session["user_id"], f"Published notification ({target_role}): {title}")
    flash("Notification published successfully!", "success")
    return redirect(url_for("officer_dashboard") + "#notifications-section")


@app.route("/officer/notifications/delete/<int:notif_id>", methods=["POST"])
@role_required("officer")
def officer_delete_notification(notif_id):
    db = get_db()
    db.execute("DELETE FROM notifications WHERE id = ?", (notif_id,))
    db.commit()
    flash("Notification removed.", "info")
    return redirect(url_for("officer_dashboard") + "#notifications-section")


@app.route("/officer/jobs")
@role_required("officer")
def officer_jobs():
    db = get_db()
    jobs = db.execute(
        """
        SELECT j.*, c.company_name, pd.drive_title,
               (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS applicant_count
        FROM jobs j
        JOIN companies c ON j.company_id = c.id
        LEFT JOIN placement_drives pd ON j.drive_id = pd.id
        ORDER BY j.id DESC
        """
    ).fetchall()
    companies = db.execute("SELECT id, company_name FROM companies ORDER BY company_name ASC").fetchall()
    drives = db.execute(
        "SELECT id, drive_title, company_id FROM placement_drives ORDER BY drive_date DESC"
    ).fetchall()
    return render_template(
        "jobs.html",
        view_role="officer",
        jobs=jobs,
        companies=companies,
        drives=drives,
    )


@app.route("/officer/jobs/add", methods=["POST"])
@role_required("officer")
def officer_add_job():
    company_id = request.form.get("company_id", type=int)
    drive_id = request.form.get("drive_id", type=int) or None
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    package_lpa = request.form.get("package_lpa", type=float)
    min_cgpa = request.form.get("min_cgpa", type=float)
    eligible_branches = request.form.get("eligible_branches", "ALL").strip() or "ALL"
    vacancies = request.form.get("vacancies", type=int) or 1
    deadline = request.form.get("deadline", "").strip()

    if not all([company_id, title, deadline]) or package_lpa is None or min_cgpa is None:
        flash("Please complete all required job details.", "danger")
        return redirect(url_for("officer_jobs"))

    db = get_db()
    db.execute(
        """
        INSERT INTO jobs (
            company_id, drive_id, title, description, package_lpa,
            min_cgpa, eligible_branches, vacancies, deadline, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open')
        """,
        (
            company_id,
            drive_id,
            title,
            description,
            package_lpa,
            min_cgpa,
            eligible_branches,
            vacancies,
            deadline,
        ),
    )
    db.commit()
    record_activity(session["user_id"], f"Officer posted job: {title} ({package_lpa} LPA)")
    flash(f"Job '{title}' posted successfully!", "success")
    return redirect(url_for("officer_jobs"))


@app.route("/officer/jobs/toggle/<int:job_id>", methods=["POST"])
@role_required("officer")
def officer_toggle_job(job_id):
    db = get_db()
    job = db.execute("SELECT title, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job:
        new_status = "Closed" if job["status"] == "Open" else "Open"
        db.execute("UPDATE jobs SET status = ? WHERE id = ?", (new_status, job_id))
        db.commit()
        record_activity(session["user_id"], f"Changed job '{job['title']}' status to {new_status}")
        flash(f"Job '{job['title']}' marked as {new_status}.", "info")
    return redirect(url_for("officer_jobs"))


@app.route("/officer/jobs/delete/<int:job_id>", methods=["POST"])
@role_required("officer")
def officer_delete_job(job_id):
    db = get_db()
    job = db.execute("SELECT title FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job:
        db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        db.commit()
        record_activity(session["user_id"], f"Officer deleted job: {job['title']}")
        flash(f"Job '{job['title']}' deleted.", "info")
    return redirect(url_for("officer_jobs"))


@app.route("/officer/applications")
@role_required("officer")
def officer_applications():
    db = get_db()
    status_filter = request.args.get("status", "").strip()
    company_filter = request.args.get("company_id", type=int)

    query = """
        SELECT a.*, u.name AS student_name, u.email AS student_email,
               s.roll_number, s.branch, s.cgpa, s.resume_filename, s.placement_status,
               j.title AS job_title, j.package_lpa,
               c.id AS company_id, c.company_name,
               i.interview_date, i.interview_time, i.mode AS interview_mode,
               i.meeting_link_or_venue, i.remarks AS interview_remarks
        FROM applications a
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        LEFT JOIN interviews i ON i.id = (
            SELECT MAX(id) FROM interviews WHERE application_id = a.id
        )
        WHERE 1=1
    """
    params = []
    if status_filter:
        query += " AND a.status = ?"
        params.append(status_filter)
    if company_filter:
        query += " AND c.id = ?"
        params.append(company_filter)
    query += " ORDER BY a.applied_at DESC"

    applications = db.execute(query, params).fetchall()
    companies = db.execute("SELECT id, company_name FROM companies ORDER BY company_name ASC").fetchall()

    return render_template(
        "applications.html",
        view_role="officer",
        applications=applications,
        companies=companies,
        status_filter=status_filter,
        company_filter=company_filter,
    )


@app.route("/officer/applications/status/<int:app_id>", methods=["POST"])
@role_required("officer")
def officer_update_application_status(app_id):
    new_status = request.form.get("status", "").strip()
    if new_status not in APPLICATION_STATUSES:
        flash("Invalid application status.", "danger")
        return redirect(url_for("officer_applications"))

    db = get_db()
    app_row = db.execute(
        """
        SELECT a.student_id, u.name AS student_name, j.title AS job_title
        FROM applications a
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.id = ?
        """,
        (app_id,),
    ).fetchone()
    if not app_row:
        flash("Application not found.", "danger")
        return redirect(url_for("officer_applications"))

    db.execute("UPDATE applications SET status = ? WHERE id = ?", (new_status, app_id))
    sync_student_placement_status(db, app_row["student_id"])
    db.commit()
    record_activity(
        session["user_id"],
        f"Updated application #{app_id} ({app_row['student_name']} - {app_row['job_title']}) to {new_status}",
    )
    flash(f"Application status updated to '{new_status}'.", "success")
    return redirect(url_for("officer_applications"))


@app.route("/officer/interviews/schedule/<int:app_id>", methods=["POST"])
@role_required("officer")
def officer_schedule_interview(app_id):
    interview_date = request.form.get("interview_date", "").strip()
    interview_time = request.form.get("interview_time", "").strip()
    mode = request.form.get("mode", "Online").strip()
    meeting_link_or_venue = request.form.get("meeting_link_or_venue", "").strip()
    remarks = request.form.get("remarks", "").strip()

    if not all([interview_date, interview_time, meeting_link_or_venue]):
        flash("Date, Time, and Meeting Link / Venue are required.", "danger")
        return redirect(url_for("officer_applications"))

    db = get_db()
    app_row = db.execute(
        """
        SELECT a.id, u.name AS student_name, j.title AS job_title
        FROM applications a
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN jobs j ON a.job_id = j.id
        WHERE a.id = ?
        """,
        (app_id,),
    ).fetchone()
    if not app_row:
        flash("Application not found.", "danger")
        return redirect(url_for("officer_applications"))

    db.execute(
        """
        INSERT INTO interviews (application_id, interview_date, interview_time, mode, meeting_link_or_venue, remarks)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (app_id, interview_date, interview_time, mode, meeting_link_or_venue, remarks),
    )
    db.execute(
        "UPDATE applications SET status = 'Interview Scheduled' WHERE id = ?",
        (app_id,),
    )
    db.commit()
    record_activity(
        session["user_id"],
        f"Scheduled {mode} interview for {app_row['student_name']} ({app_row['job_title']}) on {interview_date}",
    )
    flash(
        f"Interview scheduled for {app_row['student_name']} on {interview_date} at {interview_time}.",
        "success",
    )
    return redirect(url_for("officer_applications"))


@app.route("/officer/applications/publish_result/<int:app_id>", methods=["POST"])
@role_required("officer")
def officer_publish_result(app_id):
    db = get_db()
    app_row = db.execute(
        """
        SELECT a.student_id, u.name AS student_name, s.roll_number,
               j.title AS job_title, j.package_lpa, c.company_name
        FROM applications a
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        WHERE a.id = ?
        """,
        (app_id,),
    ).fetchone()
    if not app_row:
        flash("Application not found.", "danger")
        return redirect(url_for("officer_applications"))

    db.execute("UPDATE applications SET status = 'Selected' WHERE id = ?", (app_id,))
    db.execute(
        "UPDATE students SET placement_status = 'Placed' WHERE id = ?",
        (app_row["student_id"],),
    )
    db.execute(
        "INSERT INTO notifications (title, message, target_role, created_by) VALUES (?, ?, 'student', ?)",
        (
            f"Placement Result Published — {app_row['company_name']}",
            f"Congratulations to {app_row['student_name']} ({app_row['roll_number']}) on being selected for {app_row['job_title']} at {app_row['company_name']} ({app_row['package_lpa']} LPA)!",
            session["user_id"],
        ),
    )
    db.commit()
    record_activity(
        session["user_id"],
        f"Published final result: {app_row['student_name']} placed at {app_row['company_name']}",
    )
    flash(
        f"Final result published! {app_row['student_name']} is now marked as Placed.",
        "success",
    )
    return redirect(url_for("officer_applications"))


@app.route("/officer/profile", methods=["GET", "POST"])
@role_required("officer")
def officer_profile():
    return _handle_basic_user_profile("officer")


# ---------------------------------------------------------------------------
# COMPANY / RECRUITER MODULE (/company/...)
# ---------------------------------------------------------------------------
def _get_current_company(db: sqlite3.Connection):
    return db.execute(
        """
        SELECT c.*, u.name AS hr_name, u.email AS hr_email
        FROM companies c
        JOIN users u ON c.user_id = u.id
        WHERE c.user_id = ?
        """,
        (session["user_id"],),
    ).fetchone()


@app.route("/company/dashboard")
@role_required("company")
def company_dashboard():
    db = get_db()
    company = _get_current_company(db)
    if not company:
        flash("Company profile not found for this account.", "danger")
        return redirect(url_for("logout"))

    jobs = db.execute(
        """
        SELECT j.*,
               (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS applicant_count
        FROM jobs j
        WHERE j.company_id = ?
        ORDER BY j.id DESC
        """,
        (company["id"],),
    ).fetchall()

    recent_applicants = db.execute(
        """
        SELECT a.*, u.name AS student_name, s.roll_number, s.branch, s.cgpa, s.resume_filename,
               j.title AS job_title
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        WHERE j.company_id = ?
        ORDER BY a.applied_at DESC
        LIMIT 8
        """,
        (company["id"],),
    ).fetchall()

    stats_row = db.execute(
        """
        SELECT COUNT(*) AS total_apps,
               SUM(CASE WHEN a.status = 'Shortlisted' THEN 1 ELSE 0 END) AS shortlisted,
               SUM(CASE WHEN a.status = 'Selected' THEN 1 ELSE 0 END) AS selected
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        WHERE j.company_id = ?
        """,
        (company["id"],),
    ).fetchone()

    notifications = db.execute(
        """
        SELECT n.*, u.name AS author_name
        FROM notifications n
        LEFT JOIN users u ON n.created_by = u.id
        WHERE n.target_role IN ('all', 'company')
        ORDER BY n.created_at DESC
        LIMIT 5
        """
    ).fetchall()

    drives = db.execute(
        "SELECT * FROM placement_drives WHERE company_id = ? ORDER BY drive_date ASC",
        (company["id"],),
    ).fetchall()

    kpis = {
        "active_jobs": sum(1 for j in jobs if j["status"] == "Open"),
        "total_jobs": len(jobs),
        "total_applicants": stats_row["total_apps"] or 0,
        "shortlisted": stats_row["shortlisted"] or 0,
        "selected": stats_row["selected"] or 0,
    }

    return render_template(
        "company_dashboard.html",
        company=company,
        kpis=kpis,
        jobs=jobs,
        recent_applicants=recent_applicants,
        notifications=notifications,
        drives=drives,
    )


@app.route("/company/profile", methods=["GET", "POST"])
@role_required("company")
def company_profile():
    db = get_db()
    company = _get_current_company(db)

    if request.method == "POST":
        hr_name = request.form.get("hr_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        company_name = request.form.get("company_name", "").strip()
        industry = request.form.get("industry", "").strip()
        location = request.form.get("location", "").strip()
        website = request.form.get("website", "").strip()
        hr_contact = request.form.get("hr_contact", "").strip()
        description = request.form.get("description", "").strip()
        new_password = request.form.get("new_password", "").strip()

        if not all([hr_name, email, company_name]):
            flash("HR Name, Email, and Company Name are required.", "danger")
            return redirect(url_for("company_profile"))

        if db.execute(
            "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
            (email, session["user_id"]),
        ).fetchone():
            flash("Email is already registered to another user.", "danger")
            return redirect(url_for("company_profile"))

        db.execute(
            "UPDATE users SET name = ?, email = ? WHERE id = ?",
            (hr_name, email, session["user_id"]),
        )
        if new_password:
            if len(new_password) < 6:
                flash("New password must be at least 6 characters.", "danger")
                return redirect(url_for("company_profile"))
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(new_password), session["user_id"]),
            )

        db.execute(
            """
            UPDATE companies
            SET company_name = ?, industry = ?, location = ?, website = ?, hr_contact = ?, description = ?
            WHERE id = ?
            """,
            (company_name, industry, location, website, hr_contact, description, company["id"]),
        )
        db.commit()
        session["name"] = hr_name
        session["email"] = email
        record_activity(session["user_id"], f"Updated company profile: {company_name}")
        flash("Company profile updated successfully!", "success")
        return redirect(url_for("company_profile"))

    return render_template("profile.html", profile_role="company", company=company)


@app.route("/company/jobs")
@role_required("company")
def company_jobs():
    db = get_db()
    company = _get_current_company(db)
    jobs = db.execute(
        """
        SELECT j.*, pd.drive_title,
               (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS applicant_count
        FROM jobs j
        LEFT JOIN placement_drives pd ON j.drive_id = pd.id
        WHERE j.company_id = ?
        ORDER BY j.id DESC
        """,
        (company["id"],),
    ).fetchall()
    drives = db.execute(
        "SELECT id, drive_title FROM placement_drives WHERE company_id = ? ORDER BY drive_date DESC",
        (company["id"],),
    ).fetchall()
    return render_template(
        "jobs.html",
        view_role="company",
        company=company,
        jobs=jobs,
        drives=drives,
    )


@app.route("/company/jobs/add", methods=["POST"])
@role_required("company")
def company_add_job():
    db = get_db()
    company = _get_current_company(db)

    drive_id = request.form.get("drive_id", type=int) or None
    title = request.form.get("title", "").strip()
    description = request.form.get("description", "").strip()
    package_lpa = request.form.get("package_lpa", type=float)
    min_cgpa = request.form.get("min_cgpa", type=float)
    eligible_branches = request.form.get("eligible_branches", "ALL").strip() or "ALL"
    vacancies = request.form.get("vacancies", type=int) or 1
    deadline = request.form.get("deadline", "").strip()

    if not all([title, deadline]) or package_lpa is None or min_cgpa is None:
        flash("Please fill in all required job fields.", "danger")
        return redirect(url_for("company_jobs"))

    db.execute(
        """
        INSERT INTO jobs (
            company_id, drive_id, title, description, package_lpa,
            min_cgpa, eligible_branches, vacancies, deadline, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open')
        """,
        (
            company["id"],
            drive_id,
            title,
            description,
            package_lpa,
            min_cgpa,
            eligible_branches,
            vacancies,
            deadline,
        ),
    )
    db.commit()
    record_activity(
        session["user_id"],
        f"{company['company_name']} posted job vacancy: {title} ({package_lpa} LPA)",
    )
    flash(f"Job vacancy '{title}' published successfully!", "success")
    return redirect(url_for("company_jobs"))


@app.route("/company/jobs/toggle/<int:job_id>", methods=["POST"])
@role_required("company")
def company_toggle_job(job_id):
    db = get_db()
    company = _get_current_company(db)
    job = db.execute(
        "SELECT title, status FROM jobs WHERE id = ? AND company_id = ?",
        (job_id, company["id"]),
    ).fetchone()
    if job:
        new_status = "Closed" if job["status"] == "Open" else "Open"
        db.execute("UPDATE jobs SET status = ? WHERE id = ?", (new_status, job_id))
        db.commit()
        record_activity(
            session["user_id"],
            f"{company['company_name']} marked job '{job['title']}' as {new_status}",
        )
        flash(f"Job '{job['title']}' is now {new_status}.", "info")
    return redirect(url_for("company_jobs"))


@app.route("/company/jobs/delete/<int:job_id>", methods=["POST"])
@role_required("company")
def company_delete_job(job_id):
    db = get_db()
    company = _get_current_company(db)
    job = db.execute(
        "SELECT title FROM jobs WHERE id = ? AND company_id = ?",
        (job_id, company["id"]),
    ).fetchone()
    if job:
        db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        db.commit()
        record_activity(session["user_id"], f"{company['company_name']} deleted job: {job['title']}")
        flash(f"Deleted job '{job['title']}'.", "info")
    return redirect(url_for("company_jobs"))


@app.route("/company/applications")
@role_required("company")
def company_applications():
    db = get_db()
    company = _get_current_company(db)
    status_filter = request.args.get("status", "").strip()
    job_filter = request.args.get("job_id", type=int)

    query = """
        SELECT a.*, u.name AS student_name, u.email AS student_email,
               s.roll_number, s.branch, s.cgpa, s.phone, s.resume_filename, s.placement_status,
               j.id AS job_id, j.title AS job_title, j.package_lpa,
               c.company_name,
               i.interview_date, i.interview_time, i.mode AS interview_mode,
               i.meeting_link_or_venue, i.remarks AS interview_remarks
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        LEFT JOIN interviews i ON i.id = (
            SELECT MAX(id) FROM interviews WHERE application_id = a.id
        )
        WHERE j.company_id = ?
    """
    params = [company["id"]]
    if status_filter:
        query += " AND a.status = ?"
        params.append(status_filter)
    if job_filter:
        query += " AND j.id = ?"
        params.append(job_filter)
    query += " ORDER BY a.applied_at DESC"

    applications = db.execute(query, params).fetchall()
    company_job_list = db.execute(
        "SELECT id, title FROM jobs WHERE company_id = ? ORDER BY title ASC",
        (company["id"],),
    ).fetchall()

    return render_template(
        "applications.html",
        view_role="company",
        company=company,
        applications=applications,
        company_jobs=company_job_list,
        status_filter=status_filter,
        job_filter=job_filter,
    )


@app.route("/company/applications/status/<int:app_id>", methods=["POST"])
@role_required("company")
def company_update_application_status(app_id):
    new_status = request.form.get("status", "").strip()
    if new_status not in ("Shortlisted", "Selected", "Rejected", "Interview Scheduled"):
        flash("Invalid status action.", "danger")
        return redirect(url_for("company_applications"))

    db = get_db()
    company = _get_current_company(db)
    app_row = db.execute(
        """
        SELECT a.id, a.student_id, u.name AS student_name, j.title AS job_title
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        WHERE a.id = ? AND j.company_id = ?
        """,
        (app_id, company["id"]),
    ).fetchone()

    if not app_row:
        flash("Application not found or does not belong to your company.", "danger")
        return redirect(url_for("company_applications"))

    db.execute("UPDATE applications SET status = ? WHERE id = ?", (new_status, app_id))
    sync_student_placement_status(db, app_row["student_id"])
    db.commit()
    record_activity(
        session["user_id"],
        f"{company['company_name']} marked {app_row['student_name']} as {new_status} for {app_row['job_title']}",
    )
    flash(f"Candidate {app_row['student_name']} marked as {new_status}.", "success")
    return redirect(request.referrer or url_for("company_applications"))


@app.route("/company/interviews/schedule/<int:app_id>", methods=["POST"])
@role_required("company")
def company_schedule_interview(app_id):
    interview_date = request.form.get("interview_date", "").strip()
    interview_time = request.form.get("interview_time", "").strip()
    mode = request.form.get("mode", "Online").strip()
    meeting_link_or_venue = request.form.get("meeting_link_or_venue", "").strip()
    remarks = request.form.get("remarks", "").strip()

    db = get_db()
    company = _get_current_company(db)
    app_row = db.execute(
        """
        SELECT a.id, u.name AS student_name, j.title AS job_title
        FROM applications a
        JOIN jobs j ON a.job_id = j.id
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        WHERE a.id = ? AND j.company_id = ?
        """,
        (app_id, company["id"]),
    ).fetchone()

    if not app_row or not all([interview_date, interview_time, meeting_link_or_venue]):
        flash("Unable to schedule interview. Check required fields.", "danger")
        return redirect(url_for("company_applications"))

    db.execute(
        """
        INSERT INTO interviews (application_id, interview_date, interview_time, mode, meeting_link_or_venue, remarks)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (app_id, interview_date, interview_time, mode, meeting_link_or_venue, remarks),
    )
    db.execute(
        "UPDATE applications SET status = 'Interview Scheduled' WHERE id = ?",
        (app_id,),
    )
    db.commit()
    record_activity(
        session["user_id"],
        f"{company['company_name']} scheduled interview for {app_row['student_name']} on {interview_date}",
    )
    flash(f"Interview scheduled for {app_row['student_name']}.", "success")
    return redirect(url_for("company_applications"))


# ---------------------------------------------------------------------------
# ADMIN MODULE (/admin/...)
# ---------------------------------------------------------------------------
@app.route("/admin/dashboard")
@role_required("admin")
def admin_dashboard():
    db = get_db()
    role_counts = {"student": 0, "officer": 0, "company": 0, "admin": 0}
    for row in db.execute("SELECT role, COUNT(*) AS cnt FROM users GROUP BY role").fetchall():
        role_counts[row["role"]] = row["cnt"]

    total_students = db.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    placed_students = db.execute(
        "SELECT COUNT(*) FROM students WHERE placement_status = 'Placed'"
    ).fetchone()[0]
    total_drives = db.execute("SELECT COUNT(*) FROM placement_drives").fetchone()[0]
    total_jobs = db.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    open_jobs = db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'Open'").fetchone()[0]
    placement_rate = (
        round((placed_students / total_students) * 100, 1) if total_students else 0.0
    )

    users = db.execute(
        "SELECT id, name, email, role, is_active, created_at FROM users ORDER BY created_at DESC, id DESC"
    ).fetchall()

    drives = db.execute(
        """
        SELECT pd.*, c.company_name, u.name AS creator_name
        FROM placement_drives pd
        JOIN companies c ON pd.company_id = c.id
        LEFT JOIN users u ON pd.created_by = u.id
        ORDER BY pd.drive_date DESC
        """
    ).fetchall()

    jobs = db.execute(
        """
        SELECT j.*, c.company_name,
               (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS applicant_count
        FROM jobs j
        JOIN companies c ON j.company_id = c.id
        ORDER BY j.id DESC
        """
    ).fetchall()

    logs = db.execute(
        """
        SELECT l.*, u.name AS user_name, u.role AS user_role
        FROM activity_logs l
        LEFT JOIN users u ON l.user_id = u.id
        ORDER BY l.timestamp DESC, l.id DESC
        LIMIT 50
        """
    ).fetchall()

    kpis = {
        "role_counts": role_counts,
        "total_users": sum(role_counts.values()),
        "total_drives": total_drives,
        "total_jobs": total_jobs,
        "open_jobs": open_jobs,
        "placed_students": placed_students,
        "total_students": total_students,
        "placement_rate": placement_rate,
    }

    return render_template(
        "admin_dashboard.html",
        kpis=kpis,
        users=users,
        drives=drives,
        jobs=jobs,
        logs=logs,
    )


@app.route("/admin/users/add", methods=["POST"])
@role_required("admin")
def admin_add_user():
    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    role = request.form.get("role", "").strip()
    password = request.form.get("password", "").strip()

    if role not in ("student", "officer", "company", "admin") or not all([name, email, password]):
        flash("Please provide Name, Email, Role, and Password.", "danger")
        return redirect(url_for("admin_dashboard") + "#users-section")

    if len(password) < 6:
        flash("Password must be at least 6 characters long.", "danger")
        return redirect(url_for("admin_dashboard") + "#users-section")

    db = get_db()
    try:
        cur = db.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active) VALUES (?, ?, ?, ?, 1)",
            (name, email, generate_password_hash(password), role),
        )
        uid = cur.lastrowid

        if role == "student":
            roll = request.form.get("roll_number", "").strip().upper() or f"23BQ1A{uid:04d}"
            branch = request.form.get("branch", "CSE").strip() or "CSE"
            cgpa = request.form.get("cgpa", type=float) or 7.0
            phone = request.form.get("phone", "").strip()
            db.execute(
                """
                INSERT INTO students (user_id, roll_number, branch, cgpa, phone, resume_filename, placement_status)
                VALUES (?, ?, ?, ?, ?, '', 'Unplaced')
                """,
                (uid, roll, branch, cgpa, phone),
            )
        elif role == "company":
            cname = request.form.get("company_name", "").strip() or name
            industry = request.form.get("industry", "IT Services").strip()
            location = request.form.get("location", "India").strip()
            hr_contact = request.form.get("hr_contact", "").strip()
            db.execute(
                """
                INSERT INTO companies (user_id, company_name, industry, location, website, hr_contact, description)
                VALUES (?, ?, ?, ?, '', ?, '')
                """,
                (uid, cname, industry, location, hr_contact),
            )

        db.commit()
        record_activity(session["user_id"], f"Admin created {role} account: {name} ({email})")
        flash(f"Created {role.title()} account for {name}.", "success")
    except sqlite3.IntegrityError:
        db.rollback()
        flash("Could not create account: Email or Roll Number already exists.", "danger")

    return redirect(url_for("admin_dashboard") + "#users-section")


@app.route("/admin/users/toggle/<int:user_id>", methods=["POST"])
@role_required("admin")
def admin_toggle_user(user_id):
    if user_id == session["user_id"]:
        flash("You cannot deactivate your own Admin account.", "warning")
        return redirect(url_for("admin_dashboard") + "#users-section")

    db = get_db()
    user = db.execute("SELECT name, email, is_active FROM users WHERE id = ?", (user_id,)).fetchone()
    if user:
        new_state = 0 if user["is_active"] else 1
        db.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_state, user_id))
        db.commit()
        state_label = "Activated" if new_state else "Deactivated"
        record_activity(session["user_id"], f"Admin {state_label.lower()} account: {user['email']}")
        flash(f"{state_label} account for {user['name']}.", "info")
    return redirect(url_for("admin_dashboard") + "#users-section")


@app.route("/admin/users/delete/<int:user_id>", methods=["POST"])
@role_required("admin")
def admin_delete_user(user_id):
    if user_id == session["user_id"]:
        flash("You cannot delete your own Admin account.", "danger")
        return redirect(url_for("admin_dashboard") + "#users-section")

    db = get_db()
    user = db.execute("SELECT name, email, role FROM users WHERE id = ?", (user_id,)).fetchone()
    if user:
        db.execute("DELETE FROM users WHERE id = ?", (user_id,))
        db.commit()
        record_activity(
            session["user_id"], f"Admin deleted {user['role']} account: {user['email']}"
        )
        flash(f"Deleted user {user['name']} ({user['email']}).", "info")
    return redirect(url_for("admin_dashboard") + "#users-section")


@app.route("/admin/jobs")
@role_required("admin")
def admin_jobs():
    db = get_db()
    jobs = db.execute(
        """
        SELECT j.*, c.company_name, pd.drive_title,
               (SELECT COUNT(*) FROM applications a WHERE a.job_id = j.id) AS applicant_count
        FROM jobs j
        JOIN companies c ON j.company_id = c.id
        LEFT JOIN placement_drives pd ON j.drive_id = pd.id
        ORDER BY j.id DESC
        """
    ).fetchall()
    return render_template("jobs.html", view_role="admin", jobs=jobs)


@app.route("/admin/jobs/toggle/<int:job_id>", methods=["POST"])
@role_required("admin")
def admin_toggle_job(job_id):
    db = get_db()
    job = db.execute("SELECT title, status FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job:
        new_status = "Closed" if job["status"] == "Open" else "Open"
        db.execute("UPDATE jobs SET status = ? WHERE id = ?", (new_status, job_id))
        db.commit()
        record_activity(session["user_id"], f"Admin changed job '{job['title']}' status to {new_status}")
        flash(f"Job '{job['title']}' marked as {new_status}.", "info")
    return redirect(request.referrer or url_for("admin_jobs"))


@app.route("/admin/jobs/delete/<int:job_id>", methods=["POST"])
@role_required("admin")
def admin_delete_job(job_id):
    db = get_db()
    job = db.execute("SELECT title FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job:
        db.execute("DELETE FROM jobs WHERE id = ?", (job_id,))
        db.commit()
        record_activity(session["user_id"], f"Admin deleted job: {job['title']}")
        flash(f"Job '{job['title']}' removed.", "info")
    return redirect(request.referrer or url_for("admin_jobs"))


@app.route("/admin/drives/delete/<int:drive_id>", methods=["POST"])
@role_required("admin")
def admin_delete_drive(drive_id):
    db = get_db()
    drive = db.execute("SELECT drive_title FROM placement_drives WHERE id = ?", (drive_id,)).fetchone()
    if drive:
        db.execute("DELETE FROM placement_drives WHERE id = ?", (drive_id,))
        db.commit()
        record_activity(session["user_id"], f"Admin deleted placement drive: {drive['drive_title']}")
        flash(f"Drive '{drive['drive_title']}' deleted.", "info")
    return redirect(url_for("admin_dashboard") + "#drives-section")


@app.route("/admin/applications")
@role_required("admin")
def admin_applications():
    db = get_db()
    status_filter = request.args.get("status", "").strip()
    query = """
        SELECT a.*, u.name AS student_name, s.roll_number, s.branch, s.cgpa, s.resume_filename,
               j.title AS job_title, j.package_lpa, c.company_name,
               i.interview_date, i.interview_time, i.mode AS interview_mode,
               i.meeting_link_or_venue, i.remarks AS interview_remarks
        FROM applications a
        JOIN students s ON a.student_id = s.id
        JOIN users u ON s.user_id = u.id
        JOIN jobs j ON a.job_id = j.id
        JOIN companies c ON j.company_id = c.id
        LEFT JOIN interviews i ON i.id = (
            SELECT MAX(id) FROM interviews WHERE application_id = a.id
        )
    """
    params = []
    if status_filter:
        query += " WHERE a.status = ?"
        params.append(status_filter)
    query += " ORDER BY a.applied_at DESC"

    applications = db.execute(query, params).fetchall()
    return render_template(
        "applications.html",
        view_role="admin",
        applications=applications,
        status_filter=status_filter,
    )


@app.route("/admin/profile", methods=["GET", "POST"])
@role_required("admin")
def admin_profile():
    return _handle_basic_user_profile("admin")


def _handle_basic_user_profile(role_name: str):
    """Shared profile update logic for Officer and Admin roles."""
    db = get_db()
    user = db.execute(
        "SELECT id, name, email, role, created_at FROM users WHERE id = ?",
        (session["user_id"],),
    ).fetchone()

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        new_password = request.form.get("new_password", "").strip()

        if not name or not email:
            flash("Name and Email are required.", "danger")
            return redirect(url_for(f"{role_name}_profile"))

        if db.execute(
            "SELECT id FROM users WHERE LOWER(email) = ? AND id != ?",
            (email, session["user_id"]),
        ).fetchone():
            flash("Email address is already in use.", "danger")
            return redirect(url_for(f"{role_name}_profile"))

        db.execute(
            "UPDATE users SET name = ?, email = ? WHERE id = ?",
            (name, email, session["user_id"]),
        )
        if new_password:
            if len(new_password) < 6:
                flash("Password must be at least 6 characters long.", "danger")
                return redirect(url_for(f"{role_name}_profile"))
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(new_password), session["user_id"]),
            )

        db.commit()
        session["name"] = name
        session["email"] = email
        record_activity(session["user_id"], f"Updated {role_name} account profile")
        flash("Account profile updated successfully!", "success")
        return redirect(url_for(f"{role_name}_profile"))

    return render_template("profile.html", profile_role=role_name, account=user)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    debug_mode = os.environ.get("FLASK_DEBUG", "True").lower() in ("true", "1")
    app.run(debug=debug_mode, host="0.0.0.0", port=port)

