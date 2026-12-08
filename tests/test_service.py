import pytest
from app import service
from app.web import create_app


@pytest.fixture()
def db():
    conn = service.connect(":memory:")
    service.init_default_data(conn)
    return conn


def test_default_data_and_admin_auth(db):
    assert len(service.list_faqs(db)) >= 8
    assert service.verify_admin(db, "admin", "admin123") is True
    assert service.verify_admin(db, "admin", "wrong_pass") is False
    assert service.verify_admin(db, "unknown_user", "admin123") is False
    assert service.verify_admin(db, "", "") is False


def test_add_and_list_faq(db):
    new_id = service.add_faq(
        db,
        "Сынақ",
        "Жаңа тест сұрағы?",
        "Жаңа тест жауабы.",
        "сынақ, тест, жаңа",
    )
    assert new_id > 0

    found = service.list_faqs(db, "тест сұрағы")
    assert len(found) == 1
    assert found[0]["answer"] == "Жаңа тест жауабы."


def test_add_faq_validation_and_duplicate(db):
    with pytest.raises(service.ChatbotError):
        service.add_faq(db, "", "Сұрақ", "Жауап", "кілт")

    with pytest.raises(service.ChatbotError):
        service.add_faq(
            db,
            "ҰБТ / ЕНТ",
            "11-сыныптан кейін ҰБТ-ны қашан және қанша рет тапсыруға болады?",
            "Қайталанатын сұрақ",
            "ұбт",
        )


def test_delete_faq(db):
    faq_id = service.add_faq(db, "Уақытша", "Өшірілетін сұрақ?", "Жауап", "уақытша")
    service.delete_faq(db, faq_id)
    assert len(service.list_faqs(db, "Өшірілетін сұрақ")) == 0

    with pytest.raises(service.ChatbotError):
        service.delete_faq(db, 999999)


def test_ask_bot_matched_with_suffix_and_logged(db):
    res = service.ask_bot(db, "Аружан", "Грантқа түсу үшін қандай балл керек?")
    assert "балл" in res["bot_response"].lower()
    assert res["matched_faq_id"] is not None

    logs = service.list_chat_logs(db)
    assert len(logs) == 1
    assert logs[0]["applicant_name"] == "Аружан"
    assert logs[0]["user_query"] == "Грантқа түсу үшін қандай балл керек?"


def test_ask_bot_fallback_and_empty_query(db):
    fallback = service.ask_bot(db, "", "Мүлде сәйкес келмейтін мәтін")
    assert "табылмады" in fallback["bot_response"].lower()

    with pytest.raises(service.ChatbotError):
        service.ask_bot(db, "Аружан", "   ")


def test_backup_and_restore_success(db):
    service.ask_bot(db, "Данияр", "Жатақхана беріле ме?")
    backup_json = service.export_backup_json(db)

    initial_count = len(service.list_faqs(db))
    service.delete_faq(db, 1)
    assert len(service.list_faqs(db)) == initial_count - 1

    stats = service.restore_backup_json(db, backup_json)
    assert stats["restored_faq"] == initial_count
    assert stats["restored_logs"] == 1


def test_restore_invalid_data(db):
    with pytest.raises(service.ChatbotError):
        service.restore_backup_json(db, "{жарамсыз json")

    with pytest.raises(service.ChatbotError):
        service.restore_backup_json(db, '{"faq": []}')


def test_web_navigation_and_chatbot_flow(tmp_path):
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "DATABASE": str(tmp_path / "test_web.sqlite"),
        }
    )
    client = app.test_client()

    # 1. Кіру беті
    res_index = client.get("/")
    assert res_index.status_code == 200
    assert "Жүйеге кіру" in res_index.get_data(as_text=True)

    # Қорғалған беттерге кірмей өту әрекеті / бетіне қайтарады
    res_menu_guard = client.get("/menu", follow_redirects=True)
    assert "Жүйеге кіру" in res_menu_guard.get_data(as_text=True)

    # 2. Үміткер ретінде кіру -> 2 бөлек окно бар мәзір
    res_login = client.post(
        "/login",
        data={"role": "applicant", "applicant_name": "Мәдина"},
        follow_redirects=True,
    )
    menu_html = res_login.get_data(as_text=True)
    assert "Көмекші чатбот" in menu_html
    assert "Жиі қойылатын сұрақтар" in menu_html

    # 3. Бөлек чатбот беті және сұрақ жіберу
    res_chat_page = client.get("/chat")
    assert res_chat_page.status_code == 200

    res_ask = client.post("/ask", data={"user_query": "құжат"}, follow_redirects=True)
    assert res_ask.status_code == 200
    assert "аттестат" in res_ask.get_data(as_text=True).lower()

    # 4. Бөлек жиі қойылатын сұрақтар беті
    res_faq = client.get("/faq?q=грант")
    assert res_faq.status_code == 200
    assert "грант" in res_faq.get_data(as_text=True).lower()