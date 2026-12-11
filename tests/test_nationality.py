"""A student's nationality is a link to the country table: manual add, CSV import, display."""
import pytest

from app import services
from app.extensions import db
from app.models import Country, Student
from conftest import country_id
from test_web import client_for


# ---------- country list ----------
def test_country_list_is_filled_and_unlisted_comes_last(world):
    countries = services.list_countries()
    assert len(countries) == Country.query.count() >= 190
    assert countries[-1].code == "ZZ" and countries[-1].name == "Unlisted"


@pytest.mark.parametrize("text", ["IE", "ie", "Ireland", " ireland "])
def test_find_country_by_code_or_name(world, text):
    assert services.find_country(text).code == "IE"


def test_find_country_unknown_is_none(world):
    assert services.find_country("Atlantis") is None and services.find_country("") is None


# ---------- service ----------
def test_create_student_stores_the_country_id(world):
    st, _ = services.create_student(world["a"].id, "Zed One", "zed@x.test", "+353875550111", country_id("PL"))
    services.commit()
    got = db.session.get(Student, st.id)
    assert got.nationality == country_id("PL") and got.country.name == "Poland"


@pytest.mark.parametrize("bad", [None, "", "abc", 999999])
def test_create_student_needs_a_real_country(world, bad):
    with pytest.raises(services.ServiceError, match="nationality"):
        services.create_student(world["a"].id, "Zed One", "zed@x.test", "+353875550111", bad)


def test_database_rejects_a_student_with_an_unknown_country(world):
    db.session.add(Student(organisation_id=world["a"].id, name="Z", email="z@x.test", mobile="+353875550112",
                           nationality=999999, active=True))
    with pytest.raises(services.ServiceError):
        services.commit()


# ---------- CSV ----------
def test_csv_fourth_column_is_nationality(world):
    rows = services.preview_import(world["a"].id, services.parse_csv(
        "Zed One,zed@x.test,+353875550121, Poland \nNo Nat,nonat@x.test,+353875550122\n"))
    assert [(r["nationality"], r["status"]) for r in rows] == [("Poland", "new"), ("", "invalid")]
    assert rows[0]["country_id"] == country_id("PL")


@pytest.mark.parametrize("header", ["name,email,mobile,nationality",
                                    "student_name,student_email,mobile,nationality",
                                    "Full Name,Email Address,Mobile,Country"])
def test_csv_header_row_is_skipped(world, header):
    rows = services.parse_csv(header + "\nZed One,zed@x.test,+353875550131,PL\n")
    assert [r["email"] for r in rows] == ["zed@x.test"]


def test_import_saves_nationality_for_new_students_only(world):
    rows = services.parse_csv("Zed One,zed@x.test,+353875550141,PL\nAoife Murphy,aoife@x.test,+353875550142,FR\n")
    services.apply_import(world["a"].id, rows, None, world["ta"])
    services.commit()
    org = world["a"].id
    assert Student.query.filter_by(organisation_id=org, email="zed@x.test").one().country.code == "PL"
    # Existing students are linked, not overwritten.
    assert Student.query.filter_by(organisation_id=org, email="aoife@x.test").one().country.code == "IE"


# ---------- web ----------
def test_add_student_form_offers_countries_and_shows_nationality(app, world):
    c = client_for(app, "t1@a.test")
    page = c.get("/students").data
    assert b'name="nationality"' in page and b">Unlisted<" in page
    r = c.post("/students", data={"name": "Zed One", "email": "zed@x.test", "mobile": "+353875550151",
                                  "nationality": str(country_id("BR"))}, follow_redirects=True)
    assert r.status_code == 200 and b"Brazil" in r.data  # shown in the selected student's panel


def test_add_student_without_nationality_stays_on_form(app, world):
    c = client_for(app, "t1@a.test")
    r = c.post("/students", data={"name": "Zed One", "email": "zed@x.test", "mobile": "+353875550161"})
    assert r.status_code == 200 and b"Choose a nationality" in r.data


def test_import_preview_shows_nationality(app, world):
    c = client_for(app, "t1@a.test")
    r = c.post(f"/classes/{world['ca'].id}/import", data={"csv": "Zed One,zed@x.test,+353875550171,Canada\n"})
    assert b"Nationality" in r.data and b"Canada" in r.data
