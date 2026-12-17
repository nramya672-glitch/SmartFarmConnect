import os
import re
import sqlite3
import math

from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash
)

from werkzeug.security import (
    generate_password_hash, check_password_hash
)


app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "smart-farm-demo-secret-change-before-deployment"
)

DATABASE = "farm.db"

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASSWORD = os.environ.get(
    "ADMIN_PASSWORD", "FarmConnect@2026"
)


# ---------------- DATABASE CONNECTION ----------------

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


# ---------------- CREATE DATABASE TABLES ----------------

def create_tables():

    conn = get_db()

    # PRODUCTS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            farmer_name TEXT NOT NULL,
            product_name TEXT NOT NULL,
            quantity REAL NOT NULL,
            price REAL NOT NULL,
            harvest_date TEXT,
            location TEXT
        )
    """)

    # CUSTOMERS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            notification_opt_in INTEGER NOT NULL DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # CUSTOMER TABLE MIGRATION
    customer_columns = [
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(customers)"
        ).fetchall()
    ]

    if "notification_opt_in" not in customer_columns:
        conn.execute("""
            ALTER TABLE customers
            ADD COLUMN notification_opt_in INTEGER NOT NULL DEFAULT 0
        """)

    # DELIVERY PARTNERS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS delivery_partners (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT UNIQUE NOT NULL,
            email TEXT,
            service_area TEXT,
            vehicle_type TEXT,
            password_hash TEXT NOT NULL,
            is_verified INTEGER DEFAULT 0,
            is_available INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # BOOKINGS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_name TEXT NOT NULL,
            product_id INTEGER NOT NULL,
            quantity REAL NOT NULL,
            phone TEXT NOT NULL,
            delivery_method TEXT NOT NULL,
            delivery_address TEXT,
            delivery_charge REAL DEFAULT 0,
            delivery_partner_id INTEGER,
            delivery_status TEXT DEFAULT 'Pending',
            payment_method TEXT DEFAULT 'COD',
            payment_status TEXT DEFAULT 'Pending',
            payment_reference TEXT,
            customer_id INTEGER,
            latitude REAL,
            longitude REAL,
            FOREIGN KEY (product_id) REFERENCES products(id),
            FOREIGN KEY (delivery_partner_id)
                REFERENCES delivery_partners(id),
            FOREIGN KEY (customer_id) REFERENCES customers(id)
        )
    """)

    # BOOKINGS TABLE MIGRATION
    booking_columns = [
        ("delivery_charge", "REAL DEFAULT 0"),
        ("delivery_partner_id", "INTEGER"),
        ("delivery_status", "TEXT DEFAULT 'Pending'"),
        ("payment_method", "TEXT DEFAULT 'COD'"),
        ("payment_status", "TEXT DEFAULT 'Pending'"),
        ("payment_reference", "TEXT"),
        ("customer_id", "INTEGER"),
        ("latitude", "REAL"),
        ("longitude", "REAL")
    ]

    existing_booking_columns = [
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(bookings)"
        ).fetchall()
    ]

    for column_name, column_type in booking_columns:
        if column_name not in existing_booking_columns:
            conn.execute(
                f"ALTER TABLE bookings ADD COLUMN "
                f"{column_name} {column_type}"
            )

    # NOTIFICATIONS TABLE
    conn.execute("""
        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL,
            product_id INTEGER,
            message TEXT NOT NULL,
            notification_status TEXT DEFAULT 'Demo Sent',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (customer_id) REFERENCES customers(id),
            FOREIGN KEY (product_id) REFERENCES products(id)
        )
    """)

    conn.commit()
    conn.close()


# ---------------- HOME PAGE ----------------

@app.route("/")
def home():
    return render_template("index.html")


# ---------------- FARMER PORTAL ----------------

@app.route("/farmer", methods=["GET", "POST"])
def farmer():

    if request.method == "POST":

        farmer_name = request.form.get(
            "farmer_name", ""
        ).strip()

        product_name = request.form.get(
            "product_name", ""
        ).strip()

        quantity = request.form.get("quantity", "")
        price = request.form.get("price", "")

        harvest_date = request.form.get(
            "harvest_date", ""
        )

        location = request.form.get(
            "location", ""
        ).strip()

        try:
            quantity = float(quantity)
            price = float(price)

            if not farmer_name or not product_name or not location:
                raise ValueError

            if (
                not math.isfinite(quantity)
                or not math.isfinite(price)
                or quantity <= 0
                or price <= 0
            ):
                raise ValueError

            conn = get_db()

            try:
                cursor = conn.execute("""
                    INSERT INTO products (
                        farmer_name, product_name,
                        quantity, price,
                        harvest_date, location
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    farmer_name,
                    product_name,
                    quantity,
                    price,
                    harvest_date,
                    location
                ))

                product_id = cursor.lastrowid

                # Create demo notifications for opted-in customers
                customers = conn.execute("""
                    SELECT id FROM customers
                    WHERE notification_opt_in = 1
                """).fetchall()

                message = (
                    f"New product available: {product_name}. "
                    f"Price: {price}."
                )

                for customer_data in customers:
                    conn.execute("""
                        INSERT INTO notifications (
                            customer_id, product_id, message
                        )
                        VALUES (?, ?, ?)
                    """, (
                        customer_data["id"],
                        product_id,
                        message
                    ))

                conn.commit()
                flash("Product added successfully!")

            finally:
                conn.close()

        except (ValueError, TypeError):
            flash("Please enter valid product details.")

        return redirect(url_for("farmer"))

    conn = get_db()

    products = conn.execute("""
        SELECT * FROM products
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    return render_template(
        "farmer.html",
        products=products
    )

# ---------------- CUSTOMER PORTAL ----------------

@app.route("/customer")
def customer():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    conn = get_db()

    products = conn.execute("""
        SELECT * FROM products
        WHERE quantity > 0
        ORDER BY id DESC
    """).fetchall()

    notifications = conn.execute("""
        SELECT * FROM notifications
        WHERE customer_id = ?
        ORDER BY id DESC
        LIMIT 3
    """, (session["customer_id"],)).fetchall()

    conn.close()

    return render_template(
        "customer.html",
        products=products,
        notifications=notifications
    )


# ---------------- CUSTOMER REGISTRATION ----------------

@app.route("/customer-register", methods=["GET", "POST"])
def customer_register():

    if request.method == "POST":

        full_name = request.form.get(
            "full_name", ""
        ).strip()

        phone = request.form.get(
            "phone", ""
        ).strip()

        password = request.form.get("password", "")

        notification_opt_in = (
            1 if request.form.get("notification_opt_in") == "yes"
            else 0
        )

        if not full_name:
            flash("Please enter your name.")
            return redirect(url_for("customer_register"))

        if not re.fullmatch(r"[0-9]{10}", phone):
            flash("Phone number must contain exactly 10 digits.")
            return redirect(url_for("customer_register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("customer_register"))

        password_hash = generate_password_hash(password)

        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO customers (
                    full_name, phone,
                    password_hash, notification_opt_in
                )
                VALUES (?, ?, ?, ?)
            """, (
                full_name,
                phone,
                password_hash,
                notification_opt_in
            ))

            conn.commit()

            flash("Registration successful! Please log in.")

            return redirect(url_for("customer_login"))

        except sqlite3.IntegrityError:
            flash("This phone number is already registered.")

        finally:
            conn.close()

    return render_template("customer_register.html")


# ---------------- CUSTOMER LOGIN ----------------

@app.route("/customer-login", methods=["GET", "POST"])
def customer_login():

    if request.method == "POST":

        phone = request.form.get(
            "phone", ""
        ).strip()

        password = request.form.get("password", "")

        conn = get_db()

        customer_data = conn.execute("""
            SELECT * FROM customers
            WHERE phone = ?
        """, (phone,)).fetchone()

        conn.close()

        if (
            customer_data
            and check_password_hash(
                customer_data["password_hash"],
                password
            )
        ):

            session.clear()

            session["customer_id"] = customer_data["id"]
            session["customer_name"] = customer_data["full_name"]
            session["customer_phone"] = customer_data["phone"]

            flash("Login successful!")

            return redirect(url_for("customer"))

        flash("Invalid phone number or password.")

    return render_template("customer_login.html")


# ---------------- CUSTOMER LOGOUT ----------------

@app.route("/customer-logout")
def customer_logout():

    session.pop("customer_id", None)
    session.pop("customer_name", None)
    session.pop("customer_phone", None)

    flash("You have been logged out.")

    return redirect(url_for("home"))
    # ---------------- BOOKING SYSTEM ----------------

@app.route("/booking", methods=["GET", "POST"])
def booking():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    conn = get_db()

    if request.method == "POST":

        product_id = request.form.get("product_id")
        quantity = request.form.get("quantity")
        delivery_method = request.form.get("delivery_method")

        delivery_address = request.form.get(
            "delivery_address", ""
        ).strip()

        payment_method = request.form.get(
            "payment_method", "COD"
        )

        customer_id = session["customer_id"]
        customer_name = session["customer_name"]
        phone = session["customer_phone"]

        latitude = request.form.get("latitude", "").strip()
        longitude = request.form.get("longitude", "").strip()

        try:
            product_id = int(product_id)
            quantity = float(quantity)

            if (
                not math.isfinite(quantity)
                or quantity <= 0
            ):
                raise ValueError

            if delivery_method not in ["pickup", "home"]:
                raise ValueError

            if payment_method not in ["COD", "Online"]:
                raise ValueError

            if delivery_method == "home":

                if not delivery_address:
                    flash("Please enter your delivery address.")
                    return redirect(url_for("booking"))

                latitude = float(latitude)
                longitude = float(longitude)

                if not (
                    math.isfinite(latitude)
                    and math.isfinite(longitude)
                    and -90 <= latitude <= 90
                    and -180 <= longitude <= 180
                ):
                    flash("Please select a valid map location.")
                    return redirect(url_for("booking"))

            else:
                latitude = None
                longitude = None

            conn.execute("BEGIN IMMEDIATE")

            product = conn.execute("""
                SELECT * FROM products
                WHERE id = ?
            """, (product_id,)).fetchone()

            if not product:
                raise ValueError("Product not found.")

            if product["quantity"] < quantity:
                raise ValueError("Not enough stock available.")

            # Save the booking with the logged-in customer's ID.
            conn.execute("""
                INSERT INTO bookings (
                    customer_name,
                    product_id,
                    quantity,
                    phone,
                    delivery_method,
                    delivery_address,
                    delivery_charge,
                    delivery_status,
                    payment_method,
                    payment_status,
                    customer_id,
                    latitude,
                    longitude
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, 0,
                    'Pending', ?, 'Pending', ?, ?, ?
                )
            """, (
                customer_name,
                product_id,
                quantity,
                phone,
                delivery_method,
                delivery_address,
                payment_method,
                customer_id,
                latitude,
                longitude
            ))

            # Reduce product stock.
            conn.execute("""
                UPDATE products
                SET quantity = quantity - ?
                WHERE id = ?
            """, (quantity, product_id))

            conn.commit()

            flash("Booking submitted successfully!")

            conn.close()

            return redirect(url_for("my_orders"))

        except (ValueError, TypeError) as error:

            conn.rollback()

            if str(error):
                flash(str(error))
            else:
                flash("Please enter valid booking details.")

        except sqlite3.Error:
            conn.rollback()
            flash("Unable to submit booking. Please try again.")

        finally:
            conn.close()

    products = conn.execute("""
        SELECT * FROM products
        WHERE quantity > 0
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    return render_template(
        "booking.html",
        products=products
    )


# ---------------- NOTIFICATION HISTORY ----------------

@app.route("/notifications")
def notifications():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    conn = get_db()

    notification_list = conn.execute("""
        SELECT
            notifications.*,
            products.product_name
        FROM notifications
        LEFT JOIN products
            ON notifications.product_id = products.id
        WHERE notifications.customer_id = ?
        ORDER BY notifications.id DESC
    """, (session["customer_id"],)).fetchall()

    conn.close()

    return render_template(
        "notifications.html",
        notifications=notification_list
    )
    # ---------------- DELIVERY PARTNER REGISTRATION ----------------

@app.route("/delivery-register", methods=["GET", "POST"])
def delivery_register():

    if request.method == "POST":

        full_name = request.form.get(
            "full_name", ""
        ).strip()

        phone = request.form.get(
            "phone", ""
        ).strip()

        email = request.form.get(
            "email", ""
        ).strip()

        service_area = request.form.get(
            "service_area", ""
        ).strip()

        vehicle_type = request.form.get(
            "vehicle_type", ""
        ).strip()

        password = request.form.get("password", "")

        if not re.fullmatch(r"[0-9]{10}", phone):
            flash("Phone number must contain exactly 10 digits.")
            return redirect(url_for("delivery_register"))

        if len(password) < 8:
            flash("Password must contain at least 8 characters.")
            return redirect(url_for("delivery_register"))

        if not full_name:
            flash("Please enter your full name.")
            return redirect(url_for("delivery_register"))

        password_hash = generate_password_hash(password)

        conn = get_db()

        try:
            conn.execute("""
                INSERT INTO delivery_partners (
                    full_name, phone, email,
                    service_area, vehicle_type,
                    password_hash
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                full_name,
                phone,
                email,
                service_area,
                vehicle_type,
                password_hash
            ))

            conn.commit()

            flash(
                "Registration submitted. "
                "Wait for admin approval."
            )

        except sqlite3.IntegrityError:
            flash("This phone number is already registered.")

        finally:
            conn.close()

        return redirect(url_for("delivery_register"))

    return render_template("delivery_register.html")


# ---------------- DELIVERY PARTNER LOGIN ----------------

@app.route("/delivery-login", methods=["GET", "POST"])
def delivery_login():

    if request.method == "POST":

        phone = request.form.get(
            "phone", ""
        ).strip()

        password = request.form.get("password", "")

        conn = get_db()

        partner = conn.execute("""
            SELECT * FROM delivery_partners
            WHERE phone = ?
        """, (phone,)).fetchone()

        conn.close()

        if partner and check_password_hash(
            partner["password_hash"], password
        ):

            if partner["is_verified"] != 1:
                flash(
                    "Your account is waiting for admin approval."
                )
                return redirect(url_for("delivery_login"))

            session.clear()

            session["partner_id"] = partner["id"]
            session["partner_name"] = partner["full_name"]

            return redirect(url_for("delivery"))

        flash("Invalid phone number or password.")

    return render_template("delivery_login.html")


# ---------------- DELIVERY DASHBOARD ----------------

@app.route("/delivery")
def delivery():

    if "partner_id" not in session:
        return redirect(url_for("delivery_login"))

    conn = get_db()

    partner = conn.execute("""
        SELECT * FROM delivery_partners
        WHERE id = ?
    """, (session["partner_id"],)).fetchone()

    deliveries = conn.execute("""
        SELECT
            bookings.*,
            products.product_name,
            products.farmer_name
        FROM bookings
        JOIN products
            ON bookings.product_id = products.id
        WHERE bookings.delivery_partner_id = ?
        ORDER BY bookings.id DESC
    """, (session["partner_id"],)).fetchall()

    conn.close()

    if not partner:
        session.clear()
        return redirect(url_for("delivery_login"))

    return render_template(
        "delivery.html",
        deliveries=deliveries,
        partner=partner
    )


# ---------------- UPDATE DELIVERY STATUS ----------------

@app.route(
    "/delivery-update/<int:booking_id>",
    methods=["POST"]
)
def delivery_update(booking_id):

    if "partner_id" not in session:
        return redirect(url_for("delivery_login"))

    new_status = request.form.get("delivery_status")

    allowed_statuses = [
        "Accepted",
        "Out for Delivery",
        "Delivered"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid delivery status.")
        return redirect(url_for("delivery"))

    conn = get_db()

    booking_data = conn.execute("""
        SELECT * FROM bookings
        WHERE id = ? AND delivery_partner_id = ?
    """, (
        booking_id,
        session["partner_id"]
    )).fetchone()

    if not booking_data:
        flash("Order not found.")

    elif booking_data["delivery_status"] == "Cancelled":
        flash("This order has been cancelled.")

    else:
        conn.execute("""
            UPDATE bookings
            SET delivery_status = ?
            WHERE id = ?
        """, (new_status, booking_id))

        conn.commit()

        flash("Delivery status updated.")

    conn.close()

    return redirect(url_for("delivery"))


# ---------------- DELIVERY LOGOUT ----------------

@app.route("/delivery-logout")
def delivery_logout():

    session.pop("partner_id", None)
    session.pop("partner_name", None)

    return redirect(url_for("home"))


# ---------------- FARMER DELIVERY MANAGEMENT ----------------

@app.route("/farmer-deliveries")
def farmer_deliveries():

    conn = get_db()

    deliveries = conn.execute("""
        SELECT
            bookings.id AS booking_id,
            bookings.customer_name,
            bookings.phone,
            bookings.quantity,
            bookings.delivery_address,
            bookings.delivery_status,
            bookings.delivery_charge,
            products.product_name,
            products.farmer_name,
            delivery_partners.full_name AS partner_name
        FROM bookings
        JOIN products
            ON bookings.product_id = products.id
        LEFT JOIN delivery_partners
            ON bookings.delivery_partner_id = delivery_partners.id
        WHERE bookings.delivery_method = 'home'
        ORDER BY bookings.id DESC
    """).fetchall()

    partners = conn.execute("""
        SELECT * FROM delivery_partners
        WHERE is_verified = 1 AND is_available = 1
    """).fetchall()

    conn.close()

    return render_template(
        "farmer_deliveries.html",
        deliveries=deliveries,
        partners=partners
    )


# ---------------- ASSIGN DELIVERY PARTNER ----------------

@app.route("/assign-delivery", methods=["POST"])
def assign_delivery():

    booking_id = request.form.get("booking_id")
    partner_id = request.form.get("partner_id")

    delivery_charge = request.form.get(
        "delivery_charge", "0"
    )

    try:
        booking_id = int(booking_id)
        partner_id = int(partner_id)
        delivery_charge = float(delivery_charge)

        if (
            not math.isfinite(delivery_charge)
            or delivery_charge < 0
        ):
            raise ValueError

    except (ValueError, TypeError):
        flash("Please enter valid assignment details.")
        return redirect(url_for("farmer_deliveries"))

    conn = get_db()

    order = conn.execute("""
        SELECT * FROM bookings
        WHERE id = ?
    """, (booking_id,)).fetchone()

    partner = conn.execute("""
        SELECT * FROM delivery_partners
        WHERE id = ?
        AND is_verified = 1
        AND is_available = 1
    """, (partner_id,)).fetchone()

    if not order or not partner:
        flash("Order or delivery partner not found.")

    elif order["delivery_status"] == "Cancelled":
        flash("Cancelled orders cannot be assigned.")

    elif order["delivery_method"] != "home":
        flash("Only home delivery orders can be assigned.")

    else:
        conn.execute("""
            UPDATE bookings
            SET delivery_partner_id = ?,
                delivery_charge = ?,
                delivery_status = 'Assigned'
            WHERE id = ?
        """, (
            partner_id,
            delivery_charge,
            booking_id
        ))

        conn.commit()

        flash("Delivery partner assigned successfully.")

    conn.close()

    return redirect(url_for("farmer_deliveries"))


# ---------------- TRACK ORDER ----------------

@app.route("/track-order", methods=["GET", "POST"])
def track_order():

    bookings = []

    if request.method == "POST":

        phone = request.form.get(
            "phone", ""
        ).strip()

        if not re.fullmatch(r"[0-9]{10}", phone):
            flash("Enter a valid 10-digit phone number.")

            return render_template(
                "track_order.html",
                bookings=bookings
            )

        conn = get_db()

        bookings = conn.execute("""
            SELECT
                bookings.*,
                products.product_name,
                products.price,
                delivery_partners.full_name AS partner_name
            FROM bookings
            JOIN products
                ON bookings.product_id = products.id
            LEFT JOIN delivery_partners
                ON bookings.delivery_partner_id = delivery_partners.id
            WHERE bookings.phone = ?
            ORDER BY bookings.id DESC
        """, (phone,)).fetchall()

        conn.close()

        bookings = [dict(row) for row in bookings]

        for order in bookings:

            order["subtotal"] = (
                order["quantity"] * order["price"]
            )

            order["total"] = (
                order["subtotal"]
                + (order["delivery_charge"] or 0)
            )

    return render_template(
        "track_order.html",
        bookings=bookings
    )


# ---------------- DEMO PAYMENT ----------------

@app.route(
    "/simulate-payment/<int:booking_id>",
    methods=["POST"]
)
def simulate_payment(booking_id):

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    conn = get_db()

    order = conn.execute("""
        SELECT * FROM bookings
        WHERE id = ? AND customer_id = ?
    """, (
        booking_id,
        session["customer_id"]
    )).fetchone()

    if not order:
        flash("Order not found.")

    elif order["delivery_status"] == "Cancelled":
        flash("Cancelled orders cannot be paid.")

    elif order["payment_method"] != "Online":
        flash("This order does not use online payment.")

    elif order["payment_status"] == "Paid (Demo)":
        flash("This demo payment is already completed.")

    else:
        conn.execute("""
            UPDATE bookings
            SET payment_status = ?,
                payment_reference = ?
            WHERE id = ?
        """, (
            "Paid (Demo)",
            f"DEMO-{booking_id}",
            booking_id
        ))

        conn.commit()

        flash("Demo payment completed successfully.")

    conn.close()

    return redirect(url_for("my_orders"))


# ---------------- CUSTOMER MY ORDERS ----------------

@app.route("/my-orders")
def my_orders():

    if "customer_id" not in session:
        return redirect(url_for("customer_login"))

    conn = get_db()

    bookings = conn.execute("""
        SELECT
            bookings.*,
            products.product_name,
            products.price,
            delivery_partners.full_name AS partner_name
        FROM bookings
        JOIN products
            ON bookings.product_id = products.id
        LEFT JOIN delivery_partners
            ON bookings.delivery_partner_id = delivery_partners.id
        WHERE bookings.customer_id = ?
        ORDER BY bookings.id DESC
    """, (session["customer_id"],)).fetchall()

    conn.close()

    bookings = [dict(row) for row in bookings]

    for order in bookings:

        order["subtotal"] = (
            order["quantity"] * order["price"]
        )

        order["total"] = (
            order["subtotal"]
            + (order["delivery_charge"] or 0)
        )

    return render_template(
        "my_orders.html",
        bookings=bookings
    )
    # ---------------- ADMIN LOGIN ----------------

@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():

    if request.method == "POST":

        username = request.form.get("username", "")
        password = request.form.get("password", "")

        if (
            username == ADMIN_USERNAME
            and password == ADMIN_PASSWORD
        ):

            session.clear()
            session["admin"] = True

            return redirect(url_for("admin"))

        flash("Invalid admin username or password.")

    return render_template("login.html")


# ---------------- ADMIN DASHBOARD ----------------

@app.route("/admin")
def admin():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db()

    products = conn.execute("""
        SELECT * FROM products
        ORDER BY id DESC
    """).fetchall()

    bookings = conn.execute("""
        SELECT
            bookings.*,
            products.product_name,
            products.price,
            delivery_partners.full_name AS partner_name
        FROM bookings
        JOIN products
            ON bookings.product_id = products.id
        LEFT JOIN delivery_partners
            ON bookings.delivery_partner_id = delivery_partners.id
        ORDER BY bookings.id DESC
    """).fetchall()

    partners = conn.execute("""
        SELECT * FROM delivery_partners
        ORDER BY id DESC
    """).fetchall()

    conn.close()

    bookings = [dict(row) for row in bookings]

    for order in bookings:

        order["subtotal"] = (
            order["quantity"] * order["price"]
        )

        order["total"] = (
            order["subtotal"]
            + (order["delivery_charge"] or 0)
        )

    total_bookings = len(bookings)

    total_revenue = sum(
        order["total"]
        for order in bookings
        if order["delivery_status"] != "Cancelled"
    )

    return render_template(
        "admin.html",
        products=products,
        bookings=bookings,
        partners=partners,
        total_bookings=total_bookings,
        total_revenue=total_revenue
    )


# ---------------- ADMIN UPDATE BOOKING ----------------

@app.route(
    "/admin-update-booking/<int:booking_id>",
    methods=["POST"]
)
def admin_update_booking(booking_id):

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    new_status = request.form.get("delivery_status")

    allowed_statuses = [
        "Confirmed",
        "Processing",
        "Ready for Pickup",
        "Cancelled"
    ]

    if new_status not in allowed_statuses:
        flash("Invalid booking status.")
        return redirect(url_for("admin"))

    conn = get_db()

    try:
        conn.execute("BEGIN IMMEDIATE")

        order = conn.execute("""
            SELECT * FROM bookings
            WHERE id = ?
        """, (booking_id,)).fetchone()

        if not order:
            flash("Booking not found.")

        elif order["delivery_status"] == "Cancelled":
            flash("This booking is already cancelled.")

        elif new_status == "Cancelled":

            # Restore stock only once.
            conn.execute("""
                UPDATE products
                SET quantity = quantity + ?
                WHERE id = ?
            """, (
                order["quantity"],
                order["product_id"]
            ))

            conn.execute("""
                UPDATE bookings
                SET delivery_status = ?,
                    payment_status = CASE
                        WHEN payment_status = 'Paid (Demo)'
                        THEN 'Cancelled (Demo)'
                        ELSE payment_status
                    END
                WHERE id = ?
            """, (
                "Cancelled",
                booking_id
            ))

            flash("Booking cancelled and stock restored.")

        else:
            conn.execute("""
                UPDATE bookings
                SET delivery_status = ?
                WHERE id = ?
            """, (
                new_status,
                booking_id
            ))

            flash("Booking status updated.")

        conn.commit()

    except sqlite3.Error:
        conn.rollback()
        flash("Unable to update booking.")

    finally:
        conn.close()

    return redirect(url_for("admin"))


# ---------------- VERIFY DELIVERY PARTNER ----------------

@app.route(
    "/verify-partner/<int:partner_id>",
    methods=["POST"]
)
def verify_partner(partner_id):

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    action = request.form.get("action")

    conn = get_db()

    partner = conn.execute("""
        SELECT * FROM delivery_partners
        WHERE id = ?
    """, (partner_id,)).fetchone()

    if not partner:
        flash("Delivery partner not found.")

    elif action == "approve":

        conn.execute("""
            UPDATE delivery_partners
            SET is_verified = 1
            WHERE id = ?
        """, (partner_id,))

        flash("Delivery partner approved.")

    elif action == "reject":

        conn.execute("""
            DELETE FROM delivery_partners
            WHERE id = ? AND is_verified = 0
        """, (partner_id,))

        flash("Pending delivery partner rejected.")

    else:
        flash("Invalid action.")

    try:
        conn.commit()

    except sqlite3.IntegrityError:
        conn.rollback()
        flash(
            "This delivery partner cannot be deleted "
            "because they are linked to an order."
        )

    conn.close()

    return redirect(url_for("admin"))


# ---------------- ADMIN LOGOUT ----------------

@app.route("/admin-logout")
def admin_logout():

    session.pop("admin", None)

    return redirect(url_for("home"))

# ---------------- SUPPLY NETWORK ----------------

@app.route("/supply-network")
def supply_network():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db()

    orders = conn.execute("""
        SELECT
            bookings.*,
            products.product_name,
            products.farmer_name,
            products.location AS farm_location,
            delivery_partners.full_name AS partner_name
        FROM bookings
        JOIN products
            ON bookings.product_id = products.id
        LEFT JOIN delivery_partners
            ON bookings.delivery_partner_id = delivery_partners.id
        ORDER BY bookings.id DESC
    """).fetchall()

    conn.close()

    pickup_orders = [
        order for order in orders
        if order["delivery_method"] == "pickup"
    ]

    home_orders = [
        order for order in orders
        if order["delivery_method"] == "home"
    ]

    return render_template(
        "supply_network.html",
        orders=orders,
        pickup_orders=pickup_orders,
        home_orders=home_orders
    )

    # ---------------- COMMUNITY NETWORK ----------------

@app.route("/community-network")
def community_network():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db()

    farmer_count = conn.execute("""
        SELECT COUNT(DISTINCT farmer_name)
        FROM products
        WHERE farmer_name IS NOT NULL
          AND farmer_name != ''
    """).fetchone()[0]

    customer_count = conn.execute("""
        SELECT COUNT(*) FROM customers
    """).fetchone()[0]

    partner_count = conn.execute("""
        SELECT COUNT(*) FROM delivery_partners
    """).fetchone()[0]

    booking_count = conn.execute("""
        SELECT COUNT(*) FROM bookings
    """).fetchone()[0]

    conn.close()

    return render_template(
        "community_network.html",
        farmer_count=farmer_count,
        customer_count=customer_count,
        partner_count=partner_count,
        booking_count=booking_count
    )

    # ---------------- COMMUNICATION NETWORK ----------------

@app.route("/communication-network")
def communication_network():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db()

    notifications = conn.execute("""
        SELECT
            notifications.*,
            customers.full_name,
            customers.phone,
            products.product_name
        FROM notifications
        JOIN customers
            ON notifications.customer_id = customers.id
        LEFT JOIN products
            ON notifications.product_id = products.id
        ORDER BY notifications.id DESC
    """).fetchall()

    notification_count = conn.execute("""
        SELECT COUNT(*) FROM notifications
    """).fetchone()[0]

    conn.close()

    return render_template(
        "communication_network.html",
        notifications=notifications,
        notification_count=notification_count
    )

    # ---------------- PROJECT ANALYTICS ----------------

@app.route("/analytics")
def analytics():

    if not session.get("admin"):
        return redirect(url_for("admin_login"))

    conn = get_db()

    farmer_count = conn.execute("""
        SELECT COUNT(DISTINCT farmer_name)
        FROM products
        WHERE farmer_name IS NOT NULL
          AND farmer_name != ''
    """).fetchone()[0]

    customer_count = conn.execute("""
        SELECT COUNT(*) FROM customers
    """).fetchone()[0]

    product_count = conn.execute("""
        SELECT COUNT(*) FROM products
    """).fetchone()[0]

    booking_count = conn.execute("""
        SELECT COUNT(*) FROM bookings
    """).fetchone()[0]

    completed_count = conn.execute("""
       SELECT COUNT(*) FROM bookings
       WHERE delivery_status = 'Delivered'
    """).fetchone()[0]   

    pending_count = conn.execute("""
        SELECT COUNT(*) FROM bookings
        WHERE delivery_status IS NULL
       OR delivery_status NOT IN ('Delivered', 'Cancelled')
    """).fetchone()[0]

    payment_count = conn.execute("""
        SELECT COUNT(*) FROM bookings
        WHERE payment_status IN ('Paid', 'Paid (Demo)')
    """).fetchone()[0]

    conn.close()

    return render_template(
        "analytics.html",
        farmer_count=farmer_count,
        customer_count=customer_count,
        product_count=product_count,
        booking_count=booking_count,
        completed_count=completed_count,
        pending_count=pending_count,
        payment_count=payment_count
    )

# ---------------- START APPLICATION ----------------

create_tables()


if __name__ == "__main__":
    app.run(debug=True)