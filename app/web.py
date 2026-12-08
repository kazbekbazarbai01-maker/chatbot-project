import os
from functools import wraps
from flask import (
    Flask,
    Response,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_wtf.csrf import CSRFProtect
from app import service

csrf = CSRFProtect()


def create_app(config: dict | None = None) -> Flask:
    app = Flask(__name__, template_folder="../templates", instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "dev-change-in-production"),
        DATABASE=os.path.join(app.instance_path, "chatbot.sqlite"),
    )
    if config:
        app.config.update(config)

    os.makedirs(app.instance_path, exist_ok=True)
    csrf.init_app(app)

    def get_db():
        if "db" not in g:
            g.db = service.connect(app.config["DATABASE"])
            service.init_default_data(g.db)
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        db = g.pop("db", None)
        if db is not None:
            db.close()

    def login_required(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not session.get("applicant_name") and not session.get("is_admin"):
                flash("Алдымен жүйеге кіріңіз.", "warning")
                return redirect(url_for("index"))
            return view_func(*args, **kwargs)

        return wrapped

    # 1-КӨРІНІС: КІРУ БЕТІ
    @app.get("/")
    def index():
        if session.get("applicant_name") or session.get("is_admin"):
            return redirect(url_for("menu"))
        return render_template("login.html")

    @app.post("/login")
    def login():
        db = get_db()
        role = request.form.get("role", "applicant")
        if role == "admin":
            username = request.form.get("username", "")
            password = request.form.get("password", "")
            if service.verify_admin(db, username, password):
                session["is_admin"] = True
                flash("Әкімші ретінде кірдіңіз.", "success")
                return redirect(url_for("menu"))
            flash("Логин немесе құпия сөз қате.", "danger")
            return redirect(url_for("index"))

        name = request.form.get("applicant_name", "").strip()
        if not name:
            flash("Аты-жөніңізді жазыңыз.", "warning")
            return redirect(url_for("index"))

        session["applicant_name"] = name
        flash(f"Қош келдіңіз, {name}!", "success")
        return redirect(url_for("menu"))

    @app.post("/logout")
    def logout():
        session.pop("applicant_name", None)
        session.pop("is_admin", None)
        flash("Жүйеден шықтыңыз.", "info")
        return redirect(url_for("index"))

    # 2-КӨРІНІС: ЕКІ ОКНО ТҰРАТЫН МӘЗІР БЕТІ (Чатбот | Жиі қойылатын сұрақтар)
    @app.get("/menu")
    @login_required
    def menu():
        return render_template(
            "menu.html",
            applicant_name=session.get("applicant_name", ""),
            is_admin=bool(session.get("is_admin")),
        )

    # 3А-КӨРІНІС: БӨЛЕК ЧАТБОТ БЕТІ
    @app.get("/chat")
    @login_required
    def chat():
        db = get_db()
        logs = service.list_chat_logs(db, limit=30)
        return render_template(
            "chat.html",
            logs=logs,
            applicant_name=session.get("applicant_name", ""),
            is_admin=bool(session.get("is_admin")),
        )

    @app.post("/ask")
    @login_required
    def ask():
        db = get_db()
        applicant = session.get("applicant_name") or ("Әкімші" if session.get("is_admin") else "Үміткер")
        try:
            service.ask_bot(db, applicant, request.form.get("user_query", ""))
        except service.ChatbotError as err:
            flash(f"Қате: {err}", "danger")
        return redirect(url_for("chat"))

    # 3Б-КӨРІНІС: БӨЛЕК ЖИІ ҚОЙЫЛАТЫН СҰРАҚТАР БЕТІ
    @app.get("/faq")
    @login_required
    def faq():
        db = get_db()
        search_query = request.args.get("q", "")
        faqs = service.list_faqs(db, search_query)
        return render_template(
            "faq.html",
            faqs=faqs,
            search_query=search_query,
            applicant_name=session.get("applicant_name", ""),
            is_admin=bool(session.get("is_admin")),
        )

    # ӘКІМШІ ПАНЕЛІ
    @app.get("/admin")
    def admin():
        if not session.get("is_admin"):
            flash("Әкімші панеліне тек әкімші кіре алады.", "warning")
            return redirect(url_for("menu"))
        db = get_db()
        faqs = service.list_faqs(db)
        logs = service.list_chat_logs(db, limit=50)
        return render_template("admin.html", faqs=faqs, logs=logs)

    @app.post("/admin/faq/add")
    def admin_add_faq():
        if not session.get("is_admin"):
            return redirect(url_for("index"))
        db = get_db()
        try:
            service.add_faq(
                db,
                request.form.get("category", ""),
                request.form.get("question", ""),
                request.form.get("answer", ""),
                request.form.get("keywords", ""),
            )
            flash("Сұрақ білім базасына қосылды.", "success")
        except service.ChatbotError as err:
            flash(f"Қате: {err}", "danger")
        return redirect(url_for("admin"))

    @app.post("/admin/faq/delete/<int:faq_id>")
    def admin_delete_faq(faq_id: int):
        if not session.get("is_admin"):
            return redirect(url_for("index"))
        db = get_db()
        try:
            service.delete_faq(db, faq_id)
            flash("Сұрақ өшірілді.", "info")
        except service.ChatbotError as err:
            flash(f"Қате: {err}", "danger")
        return redirect(url_for("admin"))

    @app.get("/admin/backup")
    def admin_backup():
        if not session.get("is_admin"):
            return redirect(url_for("index"))
        db = get_db()
        payload = service.export_backup_json(db)
        return Response(
            payload,
            mimetype="application/json",
            headers={"Content-Disposition": "attachment;filename=chatbot_backup.json"},
        )

    @app.post("/admin/restore")
    def admin_restore():
        if not session.get("is_admin"):
            return redirect(url_for("index"))
        db = get_db()
        uploaded = request.files.get("backup_file")
        if not uploaded or not uploaded.filename:
            flash("Қалпына келтіру үшін JSON файлын таңдаңыз.", "danger")
            return redirect(url_for("admin"))
        try:
            content = uploaded.read().decode("utf-8")
            stats = service.restore_backup_json(db, content)
            flash(
                f"Қалпына келтірілді: FAQ={stats['restored_faq']}, Журнал={stats['restored_logs']}.",
                "success",
            )
        except (UnicodeDecodeError, service.ChatbotError) as err:
            flash(f"Қате: {err}", "danger")
        return redirect(url_for("admin"))

    return app