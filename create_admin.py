

from app import app, db, User
from werkzeug.security import generate_password_hash
from getpass import getpass

with app.app_context():

    print("===== CampusCare Admin Registration =====")

    name = input("Enter Admin Name: ").strip()
    email = input("Enter Admin Email: ").strip().lower()
    password = getpass("Enter Admin Password: ")

    if not name or not email or not password:
        print("All fields are required.")

    elif len(password) < 8:
        print("Password must be at least 8 characters.")

    else:
        existing_admin = User.query.filter_by(email=email).first()

        if existing_admin:
            print("This email is already registered.")

        else:
            admin = User(
                name=name,
                email=email,
                password_hash=generate_password_hash(password),
                role="admin"
            )

            db.session.add(admin)
            db.session.commit()

            print("Admin account created successfully!")
