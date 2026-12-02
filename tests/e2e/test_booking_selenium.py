"""Selenium end-to-end test: a receptionist books through a real browser.

Runs headless Chrome against a live server on a random port. Skipped
automatically when Selenium or Chrome is not available (``pytest -m e2e``).
"""
import threading
from datetime import date, timedelta

import pytest

from clinic.container import build_container
from clinic.services.doctors import uniform_hours
from clinic.web import create_app

webdriver = pytest.importorskip("selenium.webdriver")
from selenium.webdriver.common.by import By  # noqa: E402
from selenium.webdriver.support import expected_conditions as EC  # noqa: E402
from selenium.webdriver.support.ui import Select, WebDriverWait  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

pytestmark = pytest.mark.e2e


def flash_text(driver):
    """Wait for the page that follows a form submit and return its flash message."""
    return WebDriverWait(driver, 10).until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, ".flash"))).text


@pytest.fixture(scope="module")
def live_server():
    container = build_container(":memory:")
    container.doctors.add_doctor("Ayesha Rahman", "General Practice", 500,
                                 uniform_hours(range(7), "09:00", "17:00"))
    app = create_app(container=container, testing=True)
    server = make_server("127.0.0.1", 0, app)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    container.db.close()


@pytest.fixture(scope="module")
def browser():
    options = webdriver.ChromeOptions()
    for arg in ("--headless=new", "--no-sandbox", "--disable-dev-shm-usage",
                "--window-size=1280,900"):
        options.add_argument(arg)
    try:
        driver = webdriver.Chrome(options=options)
    except Exception as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"Chrome not available: {exc}")
    driver.implicitly_wait(3)
    yield driver
    driver.quit()


def test_receptionist_registers_patient_and_books_slot(live_server, browser):
    # US1: register a walk-in patient
    browser.get(f"{live_server}/patients")
    browser.find_element(By.ID, "name").send_keys("Selenium Patient")
    browser.execute_script("document.getElementById('dob').value = '1990-05-01'")
    browser.find_element(By.ID, "phone").send_keys("01711222333")
    browser.find_element(By.ID, "register").click()
    assert "Registered Selenium Patient" in flash_text(browser)

    # US2: see only free slots, then book (5 clicks)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    browser.find_element(By.ID, "nav-book").click()                              # 1
    Select(browser.find_element(By.ID, "patient_id")).select_by_index(1)         # 2
    Select(browser.find_element(By.ID, "doctor_id")).select_by_index(1)          # 3
    browser.execute_script(f"document.getElementById('day').value = '{tomorrow}'")
    browser.find_element(By.ID, "show-slots").click()                            # 4
    WebDriverWait(browser, 10).until(EC.url_contains("doctor_id="))
    slots = browser.find_elements(By.CSS_SELECTOR, "#slots button.slot")
    assert slots and slots[0].text == "09:00"
    slots[0].click()                                                              # 5
    assert "Booked appointment #1" in flash_text(browser)

    # the booked slot is no longer offered
    browser.get(f"{live_server}/book?patient_id=1&doctor_id=1&day={tomorrow}")
    first = browser.find_elements(By.CSS_SELECTOR, "#slots button.slot")[0].text
    assert first == "09:30"

    # US5: confirmation message reached the outbox
    browser.find_element(By.ID, "nav-outbox").click()
    body = browser.find_element(By.CSS_SELECTOR, "#outbox td.body").text
    assert "Selenium Patient" in body and "confirmed" in body
