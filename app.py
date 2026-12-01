from flask import Flask, render_template, request, redirect, session, flash
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
import os
from datetime import datetime
from flask_socketio import SocketIO, emit
from flask_socketio import SocketIO, emit
from datetime import datetime

from flask import jsonify



app = Flask(__name__)

@app.route("/search_users")
def search_users():
    query = request.args.get("q", "")

    users = User.query.filter(
        User.username.ilike(f"%{query}%")
    ).limit(10).all()

    return jsonify([
        {
            "username": user.username,
            "avatar": user.avatar
        }
        for user in users
    ])
socketio = SocketIO(app)
@socketio.on("send_message")
def handle_message(data):

    receiver = User.query.filter_by(
        username=data["receiver"]
    ).first()

    if not receiver:
        return

    msg = Message(
        sender_id=session["user_id"],
        receiver_id=receiver.id,
        text=data["text"]
    )

    db.session.add(msg)
    db.session.commit()

    emit(
        "new_message",
        {
            "sender": session["user"],
            "text": data["text"]
        },
        broadcast=True
    )
@socketio.on("connect")
def on_connect():

    if "user_id" not in session:
        return

    user = User.query.get(
        session["user_id"]
    )

    if user:

        user.is_online = True

        db.session.commit()

        emit(
            "user_online",
            {
                "user_id": user.id
            },
            broadcast=True
        )
@socketio.on("disconnect")
def on_disconnect():

    if "user_id" not in session:
        return

    user = User.query.get(
        session["user_id"]
    )

    if user:

        user.is_online = False

        user.last_seen = datetime.utcnow()

        db.session.commit()

        emit(
            "user_offline",
            {
                "user_id": user.id
            },
            broadcast=True
        )
# ---------------- CONFIG ----------------
app.config["SECRET_KEY"] = "super_secret_key"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///users.db"

UPLOAD_FOLDER = "uploads"
AVATAR_FOLDER = "static/avatars"

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["AVATAR_FOLDER"] = AVATAR_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(AVATAR_FOLDER, exist_ok=True)

db = SQLAlchemy(app)

# ---------------- MODELS ----------------
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    username = db.Column(db.String(50), unique=True)

    password = db.Column(db.String(255))

    avatar = db.Column(
        db.String(255),
        default="default.png"
    )

    is_online = db.Column(
        db.Boolean,
        default=False
    )

    last_seen = db.Column(
        db.DateTime
    )
class UserFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    filename = db.Column(db.String(255))
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)

    sender_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    receiver_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False
    )

    text = db.Column(db.Text, nullable=False)

    created_at = db.Column(
        db.DateTime,
        default=datetime.utcnow
    )
with app.app_context():
    db.create_all()

# ---------------- AUTH ----------------
@app.route("/")
def login_page():
    return render_template("login.html")

@app.route("/register")
def register_page():
    return render_template("register.html")

@app.route("/register", methods=["POST"])
def register():
    username = request.form["username"]
    password = request.form["password"]

    if User.query.filter_by(username=username).first():
        flash("Пользователь уже существует", "error")

        
        return redirect("/register")

    user = User(
        username=username,
        password=generate_password_hash(password)
    )

    db.session.add(user)
    db.session.commit()

    flash("Регистрация успешна", "success")
    return redirect("/")

@app.route("/login", methods=["POST"])

def login():
    
    username = request.form["username"]
    password = request.form["password"]

    user = User.query.filter_by(username=username).first()

    if user and check_password_hash(user.password, password):
        session["user_id"] = user.id
        session["user"] = user.username
        return redirect("/home")

    flash("Неверный логин или пароль", "error")
    return redirect("/")
    

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ---------------- HOME ----------------
@app.route("/home")
def home():
    if "user_id" not in session:
        return redirect("/")

    user_id = session["user_id"]

    messages = Message.query.filter(
        (Message.sender_id == user_id) |
        (Message.receiver_id == user_id)
    ).order_by(Message.created_at.desc()).all()

    chat_users = []
    seen = set()

    for msg in messages:

        other_id = (
            msg.receiver_id
            if msg.sender_id == user_id
            else msg.sender_id
        )

        if other_id not in seen:

            user = User.query.get(other_id)

            if user:

                chat_users.append({
                    "user": user,
                    "last_message": msg.text,
                    "time": msg.created_at
                })

            seen.add(other_id)

    return render_template(
        "home.html",
        username=session["user"],
        chat_users=chat_users
    )

# ---------------- PROFILE ----------------
@app.route("/profile")
def profile():
    if "user_id" not in session:
        return redirect("/")

    user = User.query.get(session["user_id"])
    return render_template("profile.html", user=user)

# ---------------- CHANGE USERNAME ----------------
@app.route("/change_username", methods=["POST"])
def change_username():
    if "user_id" not in session:
        return jsonify({"error": "not logged in"}), 401

    data = request.get_json()
    new_username = data.get("username", "").strip()

    if not new_username:
        return jsonify({"error": "empty"}), 400

    # проверка занятости
    if User.query.filter_by(username=new_username).first():
        return jsonify({"error": "taken"}), 409

    user = User.query.get(session["user_id"])
    user.username = new_username

    db.session.commit()

    session["user"] = new_username

    return jsonify({"success": True})
# ---------------- UPLOAD FILE ----------------
@app.route("/upload", methods=["POST"])
def upload():
    if "user_id" not in session:
        return redirect("/")

    file = request.files["file"]

    if file.filename == "":
        flash("Файл не выбран")
        return redirect("/home")

    filename = secure_filename(file.filename)

    file.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))

    flash("Файл загружен")
    return redirect("/home")

# ---------------- UPLOAD AVATAR ----------------
from werkzeug.utils import secure_filename
import uuid
import os

@app.route("/upload_avatar", methods=["POST"])
def upload_avatar():

    if "user_id" not in session:
        return redirect("/")

    if "avatar" not in request.files:
        flash("Файл не выбран")
        return redirect("/profile")

    file = request.files["avatar"]

    if file.filename == "":
        flash("Выберите фото")
        return redirect("/profile")

    ext = os.path.splitext(file.filename)[1]

    filename = f"{uuid.uuid4().hex}{ext}"

    save_path = os.path.join(
        app.config["AVATAR_FOLDER"],
        filename
    )

    file.save(save_path)

    user = User.query.get(session["user_id"])

    user.avatar = filename

    db.session.commit()

    print("Файл сохранён:", save_path)
    print("Аватар в БД:", user.avatar)

    flash("Аватар обновлён")

    return redirect("/profile")
@app.route("/chat/<username>")
def chat(username):
    if "user_id" not in session:
        return redirect("/")

    other_user = User.query.filter_by(
        username=username
    ).first()

    if not other_user:
        flash("Пользователь не найден")
        return redirect("/home")

    messages = Message.query.filter(
        (
            (Message.sender_id == session["user_id"]) &
            (Message.receiver_id == other_user.id)
        ) |
        (
            (Message.sender_id == other_user.id) &
            (Message.receiver_id == session["user_id"])
        )
    ).order_by(Message.created_at).all()

    return render_template(
        "chat.html",
        other_user=other_user,
        messages=messages
    )
@app.route("/send_message/<username>", methods=["POST"])
def send_message(username):
    if "user_id" not in session:
        return redirect("/")

    other_user = User.query.filter_by(
        username=username
    ).first()

    if not other_user:
        return redirect("/home")

    text = request.form["message"]

    if not text.strip():
        return redirect(f"/chat/{username}")

    msg = Message(
        sender_id=session["user_id"],
        receiver_id=other_user.id,
        text=text
    )

    db.session.add(msg)
    db.session.commit()

    return redirect(f"/chat/{username}")

@app.route("/find_user")
def find_user():
    username = request.args.get("username")

    user = User.query.filter_by(
        username=username
    ).first()

    if not user:
        flash("Пользователь не найден")
        return redirect("/home")

    return redirect(f"/chat/{username}")
@socketio.on("offer")
def offer(data):
    emit("offer", data, broadcast=True)

@socketio.on("answer")
def answer(data):
    emit("answer", data, broadcast=True)

@socketio.on("ice_candidate")
def ice_candidate(data):
    emit("ice_candidate", data, broadcast=True)
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
    socketio.run(app, debug=True)