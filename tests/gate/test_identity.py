"""Identity fields compared in code (R3)."""

from __future__ import annotations

from teller.gate.identity import claims_from_text, field_matches, matched_fields, same_value

RECORD = {
    "name": "Fenella Rourke",
    "address": "2418 Thornbury Ave, Omaha, NE 68104",
    "email": "fenella.rourke@example.net",
    "phone_number": "402-555-0187",
    "date_of_birth": "04/18/1989",
}


def _match(*texts: str) -> set[str]:
    return matched_fields(claims_from_text(texts), RECORD)


def test_email_case_insensitive() -> None:
    assert _match("my email is Fenella.Rourke@Example.NET") == {"email"}


def test_phone_by_digits() -> None:
    assert _match("call me on (402) 555 0187") == {"phone_number"}
    assert _match("+1 402.555.0187") == {"phone_number"}
    assert _match("402-555-0188") == set()


def test_dates_in_several_forms() -> None:
    for text in (
        "04/18/1989",
        "born 1989-04-18",
        "April 18th, 1989",
        "18 April 1989",
        "Apr 18 1989",
        "18/04/1989",
        "١٨ أبريل ١٩٨٩",
    ):
        assert _match(text) == {"date_of_birth"}, text
    assert _match("April 19, 1989") == set()


def test_address_street_line_with_suffix_variants() -> None:
    assert _match("I live at 2418 Thornbury Avenue in Omaha") == {"address"}
    assert _match("2418 thornbury ave.") == {"address"}
    assert _match("2481 Thornbury Ave") == set()


def test_address_in_another_script_by_house_number_and_zip() -> None:
    assert _match("عنواني ٢٤١٨ شارع ثورنبري، أوماها ٦٨١٠٤") == {"address"}
    assert _match("عنواني ٢٤١٨ شارع ثورنبري") == set(), "the house number alone is not enough"
    assert _match("68104 2418") == {"address"}


def test_two_fields_from_separate_messages() -> None:
    assert _match("dob 04/18/1989", "and phone 402 555 0187") == {"date_of_birth", "phone_number"}


def test_name_and_id_are_not_identity_fields() -> None:
    assert _match("I'm Fenella Rourke, user id u1fr8d1z") == set()


def test_same_value_for_copied_fields() -> None:
    assert same_value("phone_number", "4025550187", "402-555-0187")
    assert same_value("name", "fenella rourke", "Fenella Rourke")
    assert not same_value("email", "fen@example.net", RECORD["email"])
    assert field_matches("date_of_birth", "1989-04-18", "04/18/1989")
