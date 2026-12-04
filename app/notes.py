import sqlite3
from dataclasses import dataclass
from datetime import datetime

from app.db import bump_version, now
from app.tasks import TIMEZONE, day_label, today

MAX_LENGTH = 20_000
TOO_LONG = "Une note fait au plus 20\xa0000 caractères."


@dataclass(frozen=True)
class Note:
    id: int
    body: str
    added_by: str
    created: datetime
    updated: datetime

    @property
    def lines(self) -> list[str]:
        return [line.strip() for line in self.body.splitlines() if line.strip()]

    @property
    def title(self) -> str:
        return self.lines[0]

    @property
    def preview(self) -> str:
        """La première ligne après le titre, vide s'il n'y en a pas."""
        return self.lines[1] if len(self.lines) > 1 else ""

    @property
    def updated_today(self) -> bool:
        return self.updated.date() == today()

    @property
    def updated_label(self) -> str:
        return when(self.updated)


def when(moment: datetime) -> str:
    """« 14 h 05 » pour aujourd'hui, sinon le jour comme dans les tâches (« hier »…)."""
    if moment.date() == today():
        return f"{moment.hour} h {moment.minute:02}"
    return day_label(moment.date())


def check(body: str) -> str:
    # Un champ texte envoie ses retours à la ligne en \r\n.
    body = body.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not body:
        raise ValueError("Une note ne peut pas être vide.")
    if len(body) > MAX_LENGTH:
        raise ValueError(TOO_LONG)
    return body


def _note(row: sqlite3.Row) -> Note:
    return Note(
        id=row["id"],
        body=row["body"],
        added_by=row["added_by"],
        created=datetime.fromisoformat(row["created_at"]).astimezone(TIMEZONE),
        updated=datetime.fromisoformat(row["updated_at"]).astimezone(TIMEZONE),
    )


def add(con: sqlite3.Connection, body: str, added_by: str) -> Note:
    body = check(body)
    stamp = now()
    with con:
        note_id = con.execute(
            "INSERT INTO notes (body, added_by, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (body, added_by, stamp, stamp),
        ).lastrowid
        bump_version(con)
    return get(con, note_id)


def update(con: sqlite3.Connection, note_id: int, body: str) -> Note:
    """Remplace tout le texte de la note."""
    body = check(body)
    with con:
        changed = con.execute(
            "UPDATE notes SET body = ?, updated_at = ? WHERE id = ?", (body, now(), note_id)
        ).rowcount
        if not changed:
            raise LookupError(f"Aucune note {note_id}.")
        bump_version(con)
    return get(con, note_id)


def append(con: sqlite3.Connection, note_id: int, text: str) -> Note:
    """Ajoute `text` à la fin de la note, sur une nouvelle ligne."""
    if not text.strip():
        raise ValueError("Rien à ajouter à la note.")
    text = check(text)
    with con:
        # Dans une seule requête, pour ne pas perdre un ajout fait en même temps.
        changed = con.execute(
            "UPDATE notes SET body = body || char(10) || ?, updated_at = ? WHERE id = ?",
            (text, now(), note_id),
        ).rowcount
        if not changed:
            raise LookupError(f"Aucune note {note_id}.")
        length = con.execute("SELECT length(body) FROM notes WHERE id = ?", (note_id,))
        if length.fetchone()[0] > MAX_LENGTH:
            raise ValueError(TOO_LONG)
        bump_version(con)
    return get(con, note_id)


def remove(con: sqlite3.Connection, note_id: int) -> bool:
    with con:
        deleted = con.execute("DELETE FROM notes WHERE id = ?", (note_id,)).rowcount
        if deleted:
            bump_version(con)
    return bool(deleted)


def get(con: sqlite3.Connection, note_id: int) -> Note | None:
    row = con.execute("SELECT * FROM notes WHERE id = ?", (note_id,)).fetchone()
    return _note(row) if row else None


def list_notes(con: sqlite3.Connection) -> list[Note]:
    """Les notes, la dernière modifiée d'abord."""
    rows = con.execute("SELECT * FROM notes ORDER BY updated_at DESC, id DESC").fetchall()
    return [_note(row) for row in rows]
