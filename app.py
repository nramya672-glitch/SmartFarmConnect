from flask import Flask, render_template, request, redirect, session
import sqlite3

app = Flask(__name__)

# Demo secret key - change before public deployment
app.secret_key = "smart-farm-demo-secret-change-this"

# Demo administrator credentials
ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "FarmConnect@2026"


# Database connection
def get_db_connection():
    conn = sqlite3.connect("farm.db")
    conn.row_factory = sqlite3.Row
    return conn


# Create database tables
def create_tables():
    conn = get_db_connection()

    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_name TEXT,
            product_name TEXT,
            quantity REAL,
            price REAL,
            harvest_date TEXT,
            location TEXT
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT,
            product_id INTEGER,
            quantity REAL,
            phone TEXT
        )
    """)

    conn.commit()
    conn.close()


# Home Page
@app.route("/")
def home():
    return render_template("index.html")


# Farmer Portal
@app.route("/farmer", methods=["GET", "POST"])
def farmer():
    if request.method == "POST":
        conn = get_db_connection()

        conn.execute("""
            INSERT INTO products
            (farmer_name, product_name, quantity, price,
             harvest_date, location)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            request.form["farmer_name"],
            request.form["product_name"],
            request.form["quantity"],
            request.form["price"],
            request.form["harvest_date"],
            request.form["location"]
        ))

        conn.commit()
        conn.close()

        return redirect("/farmer")

    return render_template("farmer.html")


# Customer Portal
@app.route("/customer")
def customer():
    conn = get_db_connection()

    products = conn.execute(
        "SELECT * FROM products ORDER BY id DESC"
    ).fetchall()

    conn.close()

    return render_template("customer.html", products=products)


# Booking System
@app.route("/booking", methods=["GET", "POST"])
def booking():
    conn = get_db_connection()

    if request.method == "POST":
        customer_name = request.form["customer_name"]
        product_id = request.form["product_id"]
        quantity = float(request.form["quantity"])
        phone = request.form["phone"]

        product = conn.execute(
            "SELECT * FROM products WHERE id = ?",
            (product_id,)
        ).fetchone()

        if product is None:
            conn.close()
            return "Product not found."

        if quantity <= 0 or quantity > product["quantity"]:
            conn.close()
            return "Invalid quantity or insufficient stock."

        conn.execute("""
            INSERT INTO bookings
            (customer_name, product_id, quantity, phone)
            VALUES (?, ?, ?, ?)
        """, (customer_name, product_id, quantity, phone))

        conn.execute("""
            UPDATE products
            SET quantity = quantity - ?
            WHERE id = ?
        """, (quantity, product_id))

        conn.commit()
        conn.close()

        return render_template(
            "confirmation.html",
            customer_name=customer_name,
            product_name=product["product_name"],
            quantity=quantity
        )

    products = conn.execute(
        "SELECT * FROM products WHERE quantity > 0"
    ).fetchall()

    conn.close()

    return render_template("booking.html", products=products)


# Admin Login Page
@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form["username"]
        password = request.form["password"]

        if username == ADMIN_USERNAME and password == ADMIN_PASSWORD:
            session.clear()
            session["admin_logged_in"] = True
            return redirect("/admin")

        return render_template(
            "login.html",
            error="Invalid username or password!"
        )

    return render_template("login.html")


# Protected Admin Dashboard
@app.route("/admin")
def admin():
    if not session.get("admin_logged_in"):
        return redirect("/admin-login")

    conn = get_db_connection()

    products = conn.execute(
        "SELECT * FROM products ORDER BY id DESC"
    ).fetchall()

    bookings = conn.execute("""
        SELECT bookings.*, products.product_name
        FROM bookings
        LEFT JOIN products
        ON bookings.product_id = products.id
        ORDER BY bookings.id DESC
    """).fetchall()

    conn.close()

    return render_template(
        "admin.html",
        products=products,
        bookings=bookings
    )


# Admin Logout
@app.route("/admin-logout")
def admin_logout():
    session.clear()
    return redirect("/admin-login")


if __name__ == "__main__":
    create_tables()
    app.run(debug=True)