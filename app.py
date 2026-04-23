print("APP STARTED")

from flask import Flask, render_template, request, redirect, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import random
import db

app = Flask(__name__)
app.secret_key = "atm_secret"


def generate_unique_number(cur, field, length):
    while True:
        value = "".join(str(random.randint(0, 9)) for _ in range(length))
        cur.execute(f"SELECT id FROM account WHERE {field}=%s", (value,))
        if not cur.fetchone():
            return value


def generate_account_number(cur):
    return generate_unique_number(cur, "account_number", 12)


def generate_card_number(cur):
    return generate_unique_number(cur, "card_number", 16)


def generate_cvv():
    return random.randint(100, 999)


# ---------------- LOGIN ----------------
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form["username"]
        pin = request.form["pin"]

        conn = db.get_connection()
        cur = conn.cursor(dictionary=True)

        cur.execute("SELECT * FROM account WHERE username=%s", (username,))
        user = cur.fetchone()

        if user:
            if user["block_until"] and user["block_until"] > datetime.now():
                flash("Your account is locked for security reasons until " + user["block_until"].strftime("%d %b %Y %I:%M %p"))
            elif check_password_hash(user["pin"], pin):
                cur.execute("UPDATE account SET failed_attempts=0, block_until=NULL WHERE id=%s", (user["id"],))
                conn.commit()
                session["user_id"] = user["id"]
                session["username"] = user["username"]
                cur.close()
                conn.close()
                return redirect("/dashboard")
            elif check_password_hash(user["pin"], pin[::-1]):
                block_until = datetime.now() + timedelta(hours=24)
                cur.execute("UPDATE account SET block_until=%s WHERE id=%s", (block_until, user["id"]))
                conn.commit()
                flash("Suspicious PIN entry detected. Your account is locked for 24 hours.")
            else:
                flash("Invalid Username or PIN")
        else:
            flash("Invalid Username or PIN")

        cur.close()
        conn.close()

    return render_template("login.html")


# ---------------- REGISTER ----------------
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        data = request.form

        conn = db.get_connection()
        cur = conn.cursor()

        try:
            account_number = generate_account_number(cur)
            card_number = generate_card_number(cur)
            cvv = generate_cvv()

            cur.execute("""
            INSERT INTO account
            (username,pin,balance,dob,phone,father_name,mother_name,address,account_number,card_number,cvv)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (
                data["username"],
                generate_password_hash(data["pin"]),
                data["balance"],
                data["dob"],
                data["phone"],
                data["father_name"],
                data["mother_name"],
                data["address"],
                account_number,
                card_number,
                cvv
            ))

            conn.commit()
            session["register_success"] = {
                "username": data["username"],
                "account_number": account_number,
                "card_number": card_number,
                "cvv": cvv
            }
            cur.close()
            conn.close()
            return redirect("/register-success")

        except:
            flash("Username already exists")

        cur.close()
        conn.close()

    return render_template("register.html")


# ---------------- DASHBOARD ----------------
@app.route("/dashboard")
def dashboard():
    if "user_id" not in session:
        return redirect("/login")

    conn = db.get_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("SELECT * FROM account WHERE id=%s", (session["user_id"],))
    user = cur.fetchone()

    # mask card
    user["card_last"] = user["card_number"][-4:]
    user["cvv_mask"] = "XXX"

    cur.execute("""
    SELECT * FROM transactions
    WHERE account_id=%s
    ORDER BY date DESC LIMIT 10
    """, (session["user_id"],))

    transactions = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("dashboard.html", user=user, transactions=transactions)


# ---------------- DEPOSIT ----------------
@app.route("/deposit", methods=["POST"])
def deposit():
    if "user_id" not in session:
        return redirect("/login")

    amount = float(request.form["amount"])

    if amount <= 0:
        flash("❌ Amount must be greater than 0")
        return redirect("/dashboard")

    conn = db.get_connection()
    cur = conn.cursor()

    cur.execute("""
    UPDATE account SET balance = balance + %s WHERE id=%s
    """, (amount, session["user_id"]))

    cur.execute("""
    INSERT INTO transactions(account_id,type,amount,date)
    VALUES(%s,%s,%s,%s)
    """, (session["user_id"], "Deposit", amount, datetime.now()))

    conn.commit()

    cur.close()
    conn.close()

    flash(f"✅ ₹{amount:.2f} deposited successfully!")
    return redirect("/dashboard")


# ---------------- WITHDRAW ----------------
@app.route("/withdraw", methods=["POST"])
def withdraw():
    if "user_id" not in session:
        return redirect("/login")

    amount = float(request.form["amount"])

    if amount <= 0:
        flash("❌ Amount must be greater than 0")
        return redirect("/dashboard")

    conn = db.get_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("SELECT balance FROM account WHERE id=%s", (session["user_id"],))
    user = cur.fetchone()

    if user["balance"] >= amount:
        cur.execute("""
        UPDATE account SET balance = balance - %s WHERE id=%s
        """, (amount, session["user_id"]))

        cur.execute("""
        INSERT INTO transactions(account_id,type,amount,date)
        VALUES(%s,%s,%s,%s)
        """, (session["user_id"], "Withdraw", amount, datetime.now()))

        conn.commit()
        flash(f"✅ ₹{amount:.2f} withdrawn successfully!")

    else:
        flash("❌ Insufficient Balance")

    cur.close()
    conn.close()

    return redirect("/dashboard")


# ---------------- FULL TRANSACTIONS ----------------
@app.route("/transactions")
def transactions():
    if "user_id" not in session:
        return redirect("/login")

    conn = db.get_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("""
    SELECT * FROM transactions
    WHERE account_id=%s
    ORDER BY date DESC
    """, (session["user_id"],))

    data = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("transaction.html", transactions=data)


# ---------------- PROFILE ----------------
@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect("/login")

    conn = db.get_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("SELECT * FROM account WHERE id=%s", (session["user_id"],))
    user = cur.fetchone()

    user["card_last"] = user["card_number"][-4:]
    user["cvv_mask"] = "XXX"

    cur.close()
    conn.close()

    return render_template("profile.html", user=user)


# ---------------- CHANGE PIN ----------------
@app.route("/change-pin", methods=["GET", "POST"])
def change_pin():
    if "user_id" not in session:
        return redirect("/login")

    if request.method == "POST":
        old = request.form["old"]
        new = request.form["new"]
        confirm = request.form.get("confirm")

        conn = db.get_connection()
        cur = conn.cursor(dictionary=True)

        cur.execute("SELECT * FROM account WHERE id=%s", (session["user_id"],))
        user = cur.fetchone()

        if not check_password_hash(user["pin"], old):
            flash("Wrong Old PIN")
        elif new != confirm:
            flash("New PINs do not match")
        else:
            cur.execute("""
            UPDATE account SET pin=%s WHERE id=%s
            """, (generate_password_hash(new), session["user_id"]))
            conn.commit()
            flash("PIN Changed Successfully")

        cur.close()
        conn.close()

    return render_template("change_pin.html")


# ---------------- TRANSFER MONEY (by Phone Number) ----------------
@app.route("/transfer", methods=["GET", "POST"])
def transfer():
    if "user_id" not in session:
        return redirect("/login")

    conn = db.get_connection()
    cur = conn.cursor(dictionary=True)

    if request.method == "POST":
        try:
            recipient_phone = request.form.get("recipient_phone", "").strip()
            amount_str = request.form.get("amount", "0")
            description = request.form.get("description", "Transfer")

            # Validate inputs
            if not recipient_phone:
                flash("❌ Please enter recipient's phone number")
            else:
                amount = float(amount_str)

                # Get sender details
                cur.execute("SELECT * FROM account WHERE id=%s", (session["user_id"],))
                sender = cur.fetchone()

                if not sender:
                    flash("❌ Your account not found")
                else:
                    # Get recipient by phone number
                    cur.execute("SELECT * FROM account WHERE phone=%s", (recipient_phone,))
                    recipient = cur.fetchone()

                    if not recipient:
                        flash("❌ No account found with this phone number")
                    elif sender["id"] == recipient["id"]:
                        flash("⚠️ Cannot transfer to yourself")
                    elif amount <= 0:
                        flash("❌ Amount must be greater than 0")
                    elif sender["balance"] < amount:
                        flash("❌ Insufficient Balance")
                    else:
                        # Process transfer
                        cur.execute("""
                        UPDATE account SET balance = balance - %s WHERE id=%s
                        """, (amount, session["user_id"]))

                        cur.execute("""
                        UPDATE account SET balance = balance + %s WHERE id=%s
                        """, (amount, recipient["id"]))

                        # Record transaction for sender
                        cur.execute("""
                        INSERT INTO transactions(account_id,type,amount,date)
                        VALUES(%s,%s,%s,%s)
                        """, (session["user_id"], "Transfer Out", amount, datetime.now()))

                        # Record transaction for recipient
                        cur.execute("""
                        INSERT INTO transactions(account_id,type,amount,date)
                        VALUES(%s,%s,%s,%s)
                        """, (recipient["id"], "Transfer In", amount, datetime.now()))

                        conn.commit()

                        # Store transfer success details in session for the success page
                        session["transfer_success"] = {
                            "amount": amount,
                            "recipient_name": recipient["username"],
                            "recipient_phone": recipient_phone,
                            "sender_name": sender["username"],
                            "date": datetime.now().strftime("%d %b %Y, %I:%M %p")
                        }

                        cur.close()
                        conn.close()
                        return redirect("/transfer-success")

        except ValueError:
            flash("❌ Invalid amount entered")
        except Exception as e:
            flash(f"❌ Transfer failed: {str(e)}")
            print(f"Transfer error: {str(e)}")

    # GET request or error occurred - fetch current balance & phone
    cur.execute("SELECT balance, phone FROM account WHERE id=%s", (session["user_id"],))
    balance_result = cur.fetchone()
    user_balance = balance_result["balance"] if balance_result else 0
    user_phone = balance_result["phone"] if balance_result else ""

    cur.close()
    conn.close()

    return render_template("transfer.html", user={"balance": user_balance, "phone": user_phone})


# ---------------- TRANSFER SUCCESS PAGE ----------------
@app.route("/transfer-success")
def transfer_success():
    if "user_id" not in session:
        return redirect("/login")

    transfer_data = session.pop("transfer_success", None)
    if not transfer_data:
        return redirect("/dashboard")

    return render_template("transfer_success.html", transfer=transfer_data)


# ---------------- REGISTER SUCCESS PAGE ----------------
@app.route("/register-success")
def register_success():
    register_data = session.pop("register_success", None)
    if not register_data:
        return redirect("/register")

    return render_template("register_success.html", register=register_data)


# ---------------- ACCOUNT SETTINGS ----------------
@app.route("/settings")
def settings():
    if "user_id" not in session:
        return redirect("/login")

    return render_template("settings.html")


# ---------------- ADMIN ----------------
@app.route("/admin")
def admin():
    conn = db.get_connection()
    cur = conn.cursor(dictionary=True)

    cur.execute("SELECT username,balance FROM account")
    users = cur.fetchall()

    cur.close()
    conn.close()

    return render_template("admin.html", users=users)


# ---------------- LOGOUT ----------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


# ---------------- RUN ----------------
if __name__ == "__main__":
    app.run(debug=True)