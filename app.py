from flask import Flask, render_template, request, redirect, url_for, flash
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager,
    UserMixin,
    login_user,
    logout_user,
    login_required,
    current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone, timedelta
from sqlalchemy import func, or_
import os
# this is for the pdf
from io import BytesIO
from flask import send_file
from openpyxl import Workbook
from reportlab.lib.pagesizes import A4, landscape
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
app = Flask(__name__)

app.config["SECRET_KEY"] = "campuscare-dev-key"

# SQLite Database Configuration
db_path = os.path.join(app.root_path, "campuscare.db")
app.config["SQLALCHEMY_DATABASE_URI"] = (
    "sqlite:///" + db_path.replace("\\", "/")
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

# Indian Standard Time (UTC+05:30), without requiring timezone database
IST = timezone(timedelta(hours=5, minutes=30))

# Login Manager Configuration
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# Prevent browser from caching protected pages
@app.after_request
def add_no_cache_headers(response):

    response.headers["Cache-Control"] = (
        "no-cache, no-store, must-revalidate"
    )
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"

    return response


# User Database Model
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="student", nullable=False)

    complaints = db.relationship(
        "Complaint",
        backref="student",
        lazy=True,
        cascade="all, delete-orphan"
    )


# Complaint Database Model
class Complaint(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(150), nullable=False)
    description = db.Column(db.Text, nullable=False)
    category = db.Column(db.String(100), nullable=False)
    location = db.Column(db.String(150), nullable=False)
    department = db.Column(db.String(100), nullable=True)
    status = db.Column(
        db.String(30),
        default="Pending",
        nullable=False
    )

    # Save new complaint date/time in Indian Standard Time (IST)
    # Store as a naive datetime because SQLite DateTime columns commonly use this.
    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(IST).replace(tzinfo=None)
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# # Home Page
# # @app.route("/")
# # def home():
#     return """
#     <h1>Welcome to CampusCare!</h1>
#     <p>College Complaint Management System</p>
#     <a href="/register">Student Registration</a>
#     <br><br>
#     <a href="/login">Student Login</a>
#     """
@app.route("/")
def home():
    return render_template("home.html")


# Student Registration
@app.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("All fields are required.")
            return redirect(url_for("register"))

        if len(password) < 8:
            flash("Password must be at least 8 characters.")
            return redirect(url_for("register"))

        existing_user = User.query.filter_by(email=email).first()
        if existing_user:
            flash("This email is already registered.")
            return redirect(url_for("register"))

        new_user = User(
            name=name,
            email=email,
            password_hash=generate_password_hash(password),
            role="student"
        )
        db.session.add(new_user)
        db.session.commit()

        flash("Registration successful! Please login.")
        return redirect(url_for("login"))

    return render_template("register.html")


# Student Login

# Student and Admin Login
@app.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        if current_user.role == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if user and check_password_hash(user.password_hash, password):
            login_user(user)

            if user.role == "admin":
                return redirect(url_for("admin_dashboard"))

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.")

    return render_template("login.html")



# Student Dashboard
@app.route("/dashboard")
@login_required
def dashboard():

    if current_user.role == "admin":
        return redirect(url_for("admin_dashboard"))

    # Get Student Complaints
    complaints = Complaint.query.filter_by(
        user_id=current_user.id
    ).order_by(Complaint.created_at.desc()).all()

    return render_template(
        "student_dashboard.html",
        complaints=complaints
    )



# Admin Dashboard with Search and Filters
@app.route("/admin/dashboard")
@login_required
def admin_dashboard():

    if current_user.role != "admin":
        flash("Access denied! Admin only.")
        return redirect(url_for("dashboard"))

    # Get filter values from URL
    search = request.args.get("search", "").strip()
    status_filter = request.args.get("status", "").strip()
    department_filter = request.args.get("department", "").strip()
    category_filter = request.args.get("category", "").strip()

    # Base complaint query
    complaint_query = Complaint.query.join(
        User, Complaint.user_id == User.id
    )

    # Search by Student Name, Complaint Title or Description
    if search:
        complaint_query = complaint_query.filter(
            or_(
                User.name.ilike(f"%{search}%"),
                Complaint.title.ilike(f"%{search}%"),
                Complaint.description.ilike(f"%{search}%")
            )
        )

    # Filter by Status
    if status_filter:
        complaint_query = complaint_query.filter(
            Complaint.status == status_filter
        )

    # Filter by Department
    if department_filter:
        complaint_query = complaint_query.filter(
            Complaint.department == department_filter
        )

    # Filter by Category
    if category_filter:
        complaint_query = complaint_query.filter(
            Complaint.category == category_filter
        )

    # Get filtered complaints
    complaints = complaint_query.order_by(
        Complaint.id.desc()
    ).all()

    # Dashboard statistics (overall counts)
    total_complaints = Complaint.query.count()

    pending_complaints = Complaint.query.filter_by(
        status="Pending"
    ).count()

    progress_complaints = Complaint.query.filter_by(
        status="In Progress"
    ).count()

    resolved_complaints = Complaint.query.filter_by(
        status="Resolved"
    ).count()

    # Department-wise Complaint Report (overall counts)
    department_reports = db.session.query(
        Complaint.department,
        func.count(Complaint.id)
    ).filter(
        Complaint.department.isnot(None),
        Complaint.department != ""
    ).group_by(
        Complaint.department
    ).all()

    # Get available departments and categories
    departments = [
        row[0] for row in db.session.query(
            Complaint.department
        ).filter(
            Complaint.department.isnot(None),
            Complaint.department != ""
        ).distinct().order_by(Complaint.department).all()
    ]

    categories = [
        row[0] for row in db.session.query(
            Complaint.category
        ).filter(
            Complaint.category.isnot(None),
            Complaint.category != ""
        ).distinct().order_by(Complaint.category).all()
    ]

    return render_template(
        "admin_dashboard.html",
        complaints=complaints,
        total_complaints=total_complaints,
        pending_complaints=pending_complaints,
        progress_complaints=progress_complaints,
        resolved_complaints=resolved_complaints,
        department_reports=department_reports,
        departments=departments,
        categories=categories,
        search=search,
        status_filter=status_filter,
        department_filter=department_filter,
        category_filter=category_filter
    )



# Admin Update Complaint Status
@app.route(
    "/admin/update-status/<int:complaint_id>",
    methods=["POST"]
)
@login_required
def update_status(complaint_id):

    if current_user.role != "admin":
        flash("Access denied! Admin only.")
        return redirect(url_for("dashboard"))

    complaint = db.session.get(Complaint, complaint_id)

    if complaint is None:
        flash("Complaint not found.")
        return redirect(url_for("admin_dashboard"))

    new_status = request.form.get("status", "").strip()

    allowed_statuses = ["Pending", "In Progress", "Resolved"]

    if new_status not in allowed_statuses:
        flash("Invalid complaint status.")
        return redirect(url_for("admin_dashboard"))

    complaint.status = new_status
    db.session.commit()

    flash("Complaint status updated successfully!")

    return redirect(url_for("admin_dashboard"))




# Submit Complaint
@app.route("/submit-complaint", methods=["GET", "POST"])
@login_required
def submit_complaint():
    if current_user.role != "student":
        flash("Only students can submit complaints.")
        return redirect(url_for("home"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        location = request.form.get("location", "").strip()

        if not title or not description or not category or not location:
            flash("Please fill in all complaint fields.")
            return redirect(url_for("submit_complaint"))

        complaint = Complaint(
            title=title,
            description=description,
            category=category,
            location=location,
            user_id=current_user.id
        )
        db.session.add(complaint)
        db.session.commit()

        flash("Complaint submitted successfully!")
        return redirect(url_for("dashboard"))

    return render_template("submit_complaint.html")

# Assign Department to Complaint
@app.route("/admin/assign-department/<int:complaint_id>", methods=["POST"])
@login_required
def assign_department(complaint_id):

    if current_user.role != "admin":
        flash("Access denied!")
        return redirect(url_for("login"))

    complaint = Complaint.query.get_or_404(complaint_id)

    department = request.form.get("department", "").strip()

    print("Complaint ID:", complaint_id)
    print("Selected Department:", department)

    if not department:
        flash("Please select a department.")
        return redirect(url_for("admin_dashboard"))

    complaint.department = department
    db.session.commit()

    print("Saved Department:", complaint.department)

    flash("Department assigned successfully!")
    return redirect(url_for("admin_dashboard"))


# Download Complaint Report in Excel
@app.route("/admin/download-excel")
@login_required
def download_excel():

    if current_user.role != "admin":
        flash("Access denied! Admin only.")
        return redirect(url_for("dashboard"))

    complaints = Complaint.query.order_by(
        Complaint.id.desc()
    ).all()

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Complaint Report"

    headers = [
        "ID",
        "Student Name",
        "Student Email",
        "Title",
        "Category",
        "Location",
        "Description",
        "Department",
        "Status",
        "Date"
    ]

    sheet.append(headers)

    for complaint in complaints:

        sheet.append([
            complaint.id,
            complaint.student.name,
            complaint.student.email,
            complaint.title,
            complaint.category,
            complaint.location,
            complaint.description,
            complaint.department or "Not Assigned",
            complaint.status,
            complaint.created_at.strftime("%d-%m-%Y %I:%M %p")
        ])

    # Make header bold
    for cell in sheet[1]:
        cell.font = cell.font.copy(bold=True)

    # Adjust column widths
    column_widths = [8, 20, 28, 25, 18, 20, 40, 30, 18, 22]

    for index, width in enumerate(column_widths, start=1):
        sheet.column_dimensions[
            sheet.cell(row=1, column=index).column_letter
        ].width = width

    output = BytesIO()
    workbook.save(output)
    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="CampusCare_Complaint_Report.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# Download Complaint Report in PDF
@app.route("/admin/download-pdf")
@login_required
def download_pdf():

    if current_user.role != "admin":
        flash("Access denied! Admin only.")
        return redirect(url_for("dashboard"))

    complaints = Complaint.query.order_by(
        Complaint.id.desc()
    ).all()

    output = BytesIO()

    document = SimpleDocTemplate(
        output,
        pagesize=landscape(A4),
        rightMargin=20,
        leftMargin=20,
        topMargin=25,
        bottomMargin=25
    )

    styles = getSampleStyleSheet()

    elements = []

    elements.append(
        Paragraph("CampusCare - Complaint Report", styles["Title"])
    )

    elements.append(Spacer(1, 15))

    data = [[
        "ID",
        "Student",
        "Title",
        "Category",
        "Location",
        "Department",
        "Status",
        "Date"
    ]]

    for complaint in complaints:

        data.append([
            str(complaint.id),
            Paragraph(complaint.student.name, styles["BodyText"]),
            Paragraph(complaint.title, styles["BodyText"]),
            Paragraph(complaint.category, styles["BodyText"]),
            Paragraph(complaint.location, styles["BodyText"]),
            Paragraph(
                complaint.department or "Not Assigned",
                styles["BodyText"]
            ),
            Paragraph(complaint.status, styles["BodyText"]),
            complaint.created_at.strftime("%d-%m-%Y")
        ])

    table = Table(
        data,
        repeatRows=1,
        colWidths=[30, 75, 95, 65, 70, 110, 65, 65]
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#212529")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("FONTSIZE", (0, 0), (-1, -1), 7),
        ("PADDING", (0, 0), (-1, -1), 5),
    ]))

    elements.append(table)

    document.build(elements)

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="CampusCare_Complaint_Report.pdf",
        mimetype="application/pdf"
    )



# Logout
@app.route("/logout")
@login_required
def logout():

    logout_user()

    return redirect(url_for("login"))


# Create Database Tables
with app.app_context():
    db.create_all()


# Run Application
if __name__ == "__main__":
    app.run(debug=True)
