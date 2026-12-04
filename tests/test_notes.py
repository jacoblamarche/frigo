from datetime import UTC, datetime, timedelta

import pytest

from app import notes, tasks
from app.db import data_version


def updated_days_ago(con, note, days):
    stamp = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    con.execute("UPDATE notes SET updated_at = ? WHERE id = ?", (stamp, note.id))


def test_the_first_line_is_the_title(con):
    note = notes.add(con, "\r\n  Chambre principale  \r\n\r\n12 pi 4 po × 14 pi 2 po\r\n", "Jacob")
    assert note.body == "Chambre principale  \n\n12 pi 4 po × 14 pi 2 po"
    assert note.title == "Chambre principale"
    assert note.preview == "12 pi 4 po × 14 pi 2 po"
    assert note.added_by == "Jacob"
    assert notes.add(con, "Une ligne", "Jacob").preview == ""


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("", "vide"),
        (" \r\n\n ", "vide"),
        ("x" * (notes.MAX_LENGTH + 1), "20\xa0000 caractères"),
    ],
)
def test_a_bad_note_is_refused(con, body, message):
    with pytest.raises(ValueError, match=message):
        notes.add(con, body, "Jacob")
    assert notes.list_notes(con) == []


def test_the_last_modified_note_comes_first(con):
    old = notes.add(con, "Chambre", "Jacob")
    new = notes.add(con, "Salon", "Jacob")
    updated_days_ago(con, old, 2)
    updated_days_ago(con, new, 1)
    assert [n.title for n in notes.list_notes(con)] == ["Salon", "Chambre"]

    notes.update(con, old.id, "Chambre principale")
    assert [n.title for n in notes.list_notes(con)] == ["Chambre principale", "Salon"]


def test_append_adds_a_line_at_the_end(con):
    note = notes.add(con, "Chambre principale\nLargeur : 12 pi", "Jacob")
    note = notes.append(con, note.id, "  Garde-robe : 6 pi\r\n")
    assert note.body == "Chambre principale\nLargeur : 12 pi\nGarde-robe : 6 pi"


def test_append_keeps_the_note_under_the_limit(con):
    note = notes.add(con, "x" * (notes.MAX_LENGTH - 5), "Jacob")
    with pytest.raises(ValueError, match="20\xa0000"):
        notes.append(con, note.id, "123456")
    assert notes.get(con, note.id).body == note.body
    with pytest.raises(ValueError, match="Rien à ajouter"):
        notes.append(con, note.id, "  ")


def test_changing_a_missing_note_fails(con):
    with pytest.raises(LookupError):
        notes.update(con, 99, "Salon")
    with pytest.raises(LookupError):
        notes.append(con, 99, "Salon")
    assert not notes.remove(con, 99)


def test_every_change_is_seen_by_the_other_person(con):
    version = data_version(con)
    note = notes.add(con, "Chambre", "Jacob")
    notes.update(con, note.id, "Chambre principale")
    notes.append(con, note.id, "12 pi")
    assert notes.remove(con, note.id)
    assert data_version(con) == version + 4
    assert notes.get(con, note.id) is None


def test_today_shows_the_time_and_other_days_the_date(con):
    note = notes.add(con, "Chambre", "Jacob")
    assert note.updated_today
    assert note.updated_label == f"{note.updated.hour} h {note.updated.minute:02}"

    # Deux jours : un seul ne suffit pas le jour du passage à l'heure normale (25 heures).
    updated_days_ago(con, note, 2)
    note = notes.get(con, note.id)
    assert not note.updated_today
    assert note.updated_label == tasks.day_label(note.updated.date())
