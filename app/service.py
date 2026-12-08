import json
import sqlite3
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash

SCHEMA = """
CREATE TABLE IF NOT EXISTS faq (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    question TEXT NOT NULL UNIQUE,
    answer TEXT NOT NULL,
    keywords TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    applicant_name TEXT NOT NULL,
    user_query TEXT NOT NULL,
    bot_response TEXT NOT NULL,
    matched_faq_id INTEGER,
    created_at TEXT NOT NULL,
    FOREIGN KEY (matched_faq_id) REFERENCES faq(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS admins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL
);
"""


class ChatbotError(Exception):
    """Бизнес-логика немесе енгізілген деректер қателігі."""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    """SQLite дерекқорына қосылып, кестелерді құрады."""
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(SCHEMA)
    return db


def init_default_data(db: sqlite3.Connection) -> None:
    """Әкімші аккаунтын және 11-сынып түлектеріне арналған бастапқы сұрақтарды қосады."""
    admin_row = db.execute("SELECT 1 FROM admins WHERE username = ?", ("admin",)).fetchone()
    if not admin_row:
        pw_hash = generate_password_hash("admin123")
        db.execute(
            "INSERT INTO admins (username, password_hash) VALUES (?, ?)",
            ("admin", pw_hash),
        )
        db.commit()

    count = db.execute("SELECT COUNT(*) AS cnt FROM faq").fetchone()["cnt"]
    if count == 0:
        samples = [
            (
                "ҰБТ / ЕНТ",
                "11-сыныптан кейін ҰБТ-ны қашан және қанша рет тапсыруға болады?",
                "Негізгі ҰБТ мамыр–шілде айларында өтеді және түлектерге 2 мүмкіндік беріледі (ең жоғары балл есептеледі). Сонымен қатар қаңтар, наурыз, тамыз айларында ақылы ҰБТ өтеді.",
                "ұбт, ент, тест, мүмкіндік, мамыр, шілде, тапсыру",
            ),
            (
                "Грант",
                "Мемлекеттік грантқа түсу үшін қандай балл қажет?",
                "Конкурсқа қатысу үшін шекті балдан жоғары жинау керек (жалпы бағыттарға әдетте кемінде 65 балл, педагогикалық және кейбір бағыттарға 70–75+ балл). Нақты өту балы жыл сайынғы конкурсқа байланысты өзгереді.",
                "грант, балл, шекті, конкурс, тегін, түсу",
            ),
            (
                "Мамандық",
                "Бейіндік пәндерді қалай дұрыс таңдау керек?",
                "Қызығатын салаңызды анықтаңыз: IT/инженерия (Математика + Физика/Информатика), гуманитарлық/педагогика (Тарих, Әдебиет, Шет тілі), медицина (Биология + Химия). Таңдалған 2 пән мамандықтарға сәйкес болуы тиіс.",
                "мамандық, бейіндік, пән, математика, физика, биология, тарих, ағылшын",
            ),
            (
                "Құжаттар",
                "ЖОО-ға құжат тапсыру үшін не қажет?",
                "Жеке куәлік, 11-сынып аттестаты (түпнұсқа және көшірме), ҰБТ сертификаты, 3х4 фото (6–8 дана), 075/у медициналық анықтама, қажет болса квота/жеңілдік құжаттары.",
                "құжат, аттестат, куәлік, сертификат, фото, анықтама, қабылдау",
            ),
            (
                "Жатақхана",
                "1-курс студенттеріне жатақхана беріле ме?",
                "Иә, орын санына қарай бөлінеді. Әлеуметтік осал топтағы, жетім/ата-ана қамқорлығынсыз қалған, ерекше білім беру қажеттілігі бар және жоғары балл жинаған талапкерлерге басымдық беріледі.",
                "жатақхана, тұру, орын, бөлме, студенттер үйі",
            ),
            (
                "Стипендия",
                "1-курста стипендия қалай тағайындалады?",
                "Мемлекеттік грантпен оқитын және емтихандарды сәтті тапсырған студенттерге ай сайын мемлекеттік стипендия төленеді. Педагогикалық бағыттарда стипендия мөлшері жоғарырақ болады.",
                "стипендия, ақша, төлем, грант, сессия",
            ),
            (
                "Оқу ақысы",
                "Грантқа түспесе, оқу ақысын бөліп төлеуге бола ма?",
                "Көптеген ЖОО-лар келісімшарт бойынша оқу ақысын семестр немесе ай сайын бөліп төлеуді қарастырады. Сондай-ақ жоғары балл немесе жетістіктер үшін жеңілдіктер болуы мүмкін.",
                "ақылы, төлем, бөліп төлеу, жеңілдік, баға, оқу ақысы",
            ),
            (
                "Квота",
                "Ауылдық квотаның артықшылығы қандай?",
                "Ауыл мектебін бітірген түлектерге белгіленген мамандықтар бойынша бөлек квота қарастырылады, бұл кейбір жағдайларда өту балының төменірек болуына мүмкіндік береді.",
                "ауыл, квота, мектеп, жеңілдік",
            ),
        ]
        for category, question, answer, keywords in samples:
            add_faq(db, category, question, answer, keywords)


def verify_admin(db: sqlite3.Connection, username: str, password: str) -> bool:
    """Әкімші логині мен құпия сөзін тексереді."""
    username = (username or "").strip()
    if not username or not password:
        return False
    row = db.execute("SELECT password_hash FROM admins WHERE username = ?", (username,)).fetchone()
    if not row:
        return False
    return check_password_hash(row["password_hash"], password)


def add_faq(db: sqlite3.Connection, category: str, question: str, answer: str, keywords: str) -> int:
    """Білім базасына жаңа сұрақ-жауап қосады."""
    category = (category or "").strip()
    question = (question or "").strip()
    answer = (answer or "").strip()
    keywords = (keywords or "").strip().lower()

    if not category or not question or not answer:
        raise ChatbotError("Санат, сұрақ және жауап өрістері бос болмауы керек.")

    try:
        cur = db.execute(
            "INSERT INTO faq (category, question, answer, keywords) VALUES (?, ?, ?, ?)",
            (category, question, answer, keywords),
        )
        db.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        raise ChatbotError("Мұндай сұрақ білім базасында бұрыннан бар.")


def delete_faq(db: sqlite3.Connection, faq_id: int) -> None:
    """ID бойынша сұрақты өшіреді."""
    cur = db.execute("DELETE FROM faq WHERE id = ?", (faq_id,))
    db.commit()
    if cur.rowcount == 0:
        raise ChatbotError("Өшірілетін жазба табылмады.")


def list_faqs(db: sqlite3.Connection, search_query: str = "") -> list[sqlite3.Row]:
    """Барлық сұрақтарды қайтарады немесе іздеу сөзі бойынша сүзеді."""
    q = (search_query or "").strip()
    if not q:
        return db.execute("SELECT * FROM faq ORDER BY category, id").fetchall()
    pattern = f"%{q}%"
    return db.execute(
        """SELECT * FROM faq
           WHERE question LIKE ? OR answer LIKE ? OR keywords LIKE ? OR category LIKE ?
           ORDER BY category, id""",
        (pattern, pattern, pattern, pattern),
    ).fetchall()


def _normalize_tokens(text: str) -> set[str]:
    """Сөздерді бөліп, қарапайым жалғаулардан ажыратады."""
    cleaned = "".join(ch.lower() if ch.isalnum() or ch.isspace() else " " for ch in (text or ""))
    suffixes = (
        "лары", "лері", "тары", "тері", "дары", "дері",
        "ның", "нің", "дың", "дің", "тың", "тің",
        "дан", "ден", "тан", "тен", "нан", "нен",
        "ға", "ге", "қа", "ке", "а", "е", "ы", "і", "у",
    )
    tokens: set[str] = set()
    for word in cleaned.split():
        if len(word) < 2:
            continue
        token = word
        for suf in suffixes:
            if len(token) - len(suf) >= 3 and token.endswith(suf):
                token = token[: -len(suf)]
                break
        tokens.add(token)
    return tokens


def ask_bot(db: sqlite3.Connection, applicant_name: str, user_query: str) -> dict:
    """Үміткер сұрағына жауап табады және журналға сақтайды."""
    applicant_name = (applicant_name or "").strip() or "Үміткер"
    user_query = (user_query or "").strip()
    if not user_query:
        raise ChatbotError("Сұрақ мәтінін жазыңыз.")

    query_tokens = _normalize_tokens(user_query)
    faqs = db.execute("SELECT * FROM faq").fetchall()

    best_faq = None
    best_score = 0

    for item in faqs:
        target_tokens = _normalize_tokens(f"{item['question']} {item['keywords']} {item['category']}")
        score = len(query_tokens & target_tokens)
        if score > best_score:
            best_score = score
            best_faq = item

    if best_faq and best_score > 0:
        bot_response = best_faq["answer"]
        matched_id = best_faq["id"]
    else:
        bot_response = (
            "Кешіріңіз, бұл сұрақ бойынша білім базасында нақты жауап табылмады. "
            "Қабылдау комиссиясының байланыс орталығына хабарласыңыз."
        )
        matched_id = None

    created_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    db.execute(
        """INSERT INTO chat_logs (applicant_name, user_query, bot_response, matched_faq_id, created_at)
           VALUES (?, ?, ?, ?, ?)""",
        (applicant_name, user_query, bot_response, matched_id, created_at),
    )
    db.commit()

    return {
        "applicant_name": applicant_name,
        "user_query": user_query,
        "bot_response": bot_response,
        "matched_faq_id": matched_id,
        "created_at": created_at,
    }


def list_chat_logs(db: sqlite3.Connection, limit: int = 30) -> list[sqlite3.Row]:
    """Сұрақтар журналын қайтарады."""
    return db.execute(
        """SELECT c.id, c.applicant_name, c.user_query, c.bot_response, c.created_at, f.category
           FROM chat_logs c
           LEFT JOIN faq f ON f.id = c.matched_faq_id
           ORDER BY c.id DESC LIMIT ?""",
        (limit,),
    ).fetchall()


def export_backup_json(db: sqlite3.Connection) -> str:
    """Дерекқордың сақтық көшірмесін JSON жолына айналдырады."""
    faqs = [dict(row) for row in db.execute("SELECT * FROM faq ORDER BY id").fetchall()]
    logs = [dict(row) for row in db.execute("SELECT * FROM chat_logs ORDER BY id").fetchall()]
    payload = {
        "exported_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "faq": faqs,
        "chat_logs": logs,
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def restore_backup_json(db: sqlite3.Connection, raw_json: str) -> dict:
    """JSON файлынан дерекқорды қалпына келтіреді."""
    try:
        data = json.loads(raw_json)
    except (TypeError, json.JSONDecodeError):
        raise ChatbotError("Файл жарамсыз JSON форматында.")

    if not isinstance(data, dict) or not isinstance(data.get("faq"), list) or not isinstance(data.get("chat_logs"), list):
        raise ChatbotError("Сақтық көшірме құрылымы дұрыс емес.")

    try:
        db.execute("BEGIN IMMEDIATE")
        db.execute("DELETE FROM chat_logs")
        db.execute("DELETE FROM faq")

        for item in data["faq"]:
            db.execute(
                "INSERT INTO faq (id, category, question, answer, keywords) VALUES (?, ?, ?, ?, ?)",
                (
                    item["id"],
                    item["category"],
                    item["question"],
                    item["answer"],
                    item.get("keywords", ""),
                ),
            )

        for log in data["chat_logs"]:
            db.execute(
                """INSERT INTO chat_logs (id, applicant_name, user_query, bot_response, matched_faq_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (
                    log["id"],
                    log["applicant_name"],
                    log["user_query"],
                    log["bot_response"],
                    log.get("matched_faq_id"),
                    log["created_at"],
                ),
            )
        db.commit()
    except (KeyError, TypeError, sqlite3.Error) as exc:
        db.rollback()
        raise ChatbotError(f"Қалпына келтіру қатесі: {exc}")

    return {"restored_faq": len(data["faq"]), "restored_logs": len(data["chat_logs"])}
import os
from google import genai
from google.genai import types

SYSTEM_PROMPT = (
    "Сен 11-сынып түлектері мен ЖОО-ға түсуші үміткерлерге көмектесетін ақылды көмекшісің. "
    "ҰБТ, грант, мамандық таңдау, құжат тапсыру және оқуға түсу туралы сұрақтарға "
    "қазақ тілінде нақты, сыпайы және құрылымды жауап бер."
)

def _get_gemini_client():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        return None
    return genai.Client(api_key=api_key)

def ask_gemini(question: str) -> str:
    clean_q = (question or "").strip()
    if not clean_q:
        return "Сұрағыңызды жазыңыз."

    client = _get_gemini_client()
    if client is None:
        return "AI кілті (GEMINI_API_KEY) бапталмаған. Баптауларды тексеріңіз."

    try:
        response = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=clean_q,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.4,
            ),
        )
        return (response.text or "").strip() or "Жауап табылмады."
    except Exception:
        return "Қазір жасанды интеллект сервисіне қосылу мүмкін болмай тұр. Кейінірек қайталап көріңіз."