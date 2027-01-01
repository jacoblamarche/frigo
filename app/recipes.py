import json
import sqlite3
from dataclasses import asdict, dataclass, field
from urllib.parse import urlsplit

from app.db import bump_version, now
from app.groceries import display, normalize


@dataclass
class Ingredient:
    quantity: str
    name: str


@dataclass
class Fields:
    """Ce qu'on peut changer d'une recette."""

    name: str
    url: str = ""
    servings: str = ""
    time: str = ""
    ingredients: list[Ingredient] = field(default_factory=list)
    steps: list[str] = field(default_factory=list)
    notes: str = ""


@dataclass(kw_only=True)
class Recipe(Fields):
    id: int
    added_by: str

    @property
    def site(self) -> str:
        return urlsplit(self.url).hostname.removeprefix("www.") if self.url else ""


def check_url(url: str) -> str:
    # Affiché comme lien : un « javascript: » s'exécuterait au clic.
    url = url.strip()
    if url and (urlsplit(url).scheme not in ("http", "https") or not urlsplit(url).hostname):
        raise ValueError(f"Lien invalide : « {url} ». Il doit commencer par http:// ou https://.")
    return url


def check(fields: Fields) -> Fields:
    name = display(fields.name)
    if not name:
        raise ValueError("Une recette doit avoir un nom.")
    ingredients = [Ingredient(i.quantity.strip(), i.name.strip()) for i in fields.ingredients]
    for i in ingredients:
        if i.quantity and not i.name:
            raise ValueError(f"Il manque le nom de l'ingrédient pour « {i.quantity} ».")
    return Fields(
        name=name,
        url=check_url(fields.url),
        servings=fields.servings.strip(),
        time=fields.time.strip(),
        ingredients=[i for i in ingredients if i.name],
        # Une étape tient sur une ligne : le formulaire en met une par ligne.
        steps=[" ".join(s.split()) for s in fields.steps if s.strip()],
        # Un champ texte envoie ses retours à la ligne en \r\n.
        notes=fields.notes.replace("\r\n", "\n").strip(),
    )


def _columns(fields: Fields) -> dict[str, str]:
    return {
        "name": fields.name,
        "name_key": normalize(fields.name),
        "url": fields.url,
        "servings": fields.servings,
        "time": fields.time,
        "ingredients": json.dumps([asdict(i) for i in fields.ingredients], ensure_ascii=False),
        "steps": json.dumps(fields.steps, ensure_ascii=False),
        "notes": fields.notes,
    }


def _name_taken(name: str) -> ValueError:
    return ValueError(f"Une recette s'appelle déjà « {name} ».")


def _recipe(row: sqlite3.Row) -> Recipe:
    return Recipe(
        id=row["id"],
        name=row["name"],
        url=row["url"],
        servings=row["servings"],
        time=row["time"],
        ingredients=[Ingredient(**i) for i in json.loads(row["ingredients"])],
        steps=json.loads(row["steps"]),
        notes=row["notes"],
        added_by=row["added_by"],
    )


def add(con: sqlite3.Connection, fields: Fields, added_by: str) -> Recipe:
    fields = check(fields)
    stamp = now()
    values = {**_columns(fields), "added_by": added_by, "created_at": stamp, "updated_at": stamp}
    try:
        with con:
            recipe_id = con.execute(
                f"INSERT INTO recipes ({', '.join(values)})"
                f" VALUES ({', '.join('?' * len(values))})",
                tuple(values.values()),
            ).lastrowid
            bump_version(con)
    except sqlite3.IntegrityError as error:
        raise _name_taken(fields.name) from error
    return get(con, recipe_id)


def update(con: sqlite3.Connection, recipe_id: int, fields: Fields) -> Recipe:
    """Remplace tous les champs de la fiche."""
    fields = check(fields)
    values = {**_columns(fields), "updated_at": now()}
    try:
        with con:
            changed = con.execute(
                f"UPDATE recipes SET {', '.join(f'{c} = ?' for c in values)} WHERE id = ?",
                (*values.values(), recipe_id),
            ).rowcount
            if not changed:
                raise LookupError(f"Aucune recette {recipe_id}.")
            bump_version(con)
    except sqlite3.IntegrityError as error:
        raise _name_taken(fields.name) from error
    return get(con, recipe_id)


def list_recipes(con: sqlite3.Connection) -> list[Recipe]:
    """Les recettes, la dernière modifiée d'abord."""
    rows = con.execute("SELECT * FROM recipes ORDER BY updated_at DESC, id DESC")
    return [_recipe(row) for row in rows]


def get(con: sqlite3.Connection, recipe_id: int) -> Recipe | None:
    row = con.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
    return _recipe(row) if row else None


def by_name(con: sqlite3.Connection, name: str) -> Recipe | None:
    row = con.execute("SELECT * FROM recipes WHERE name_key = ?", (normalize(name),)).fetchone()
    return _recipe(row) if row else None


def for_tags(con: sqlite3.Connection, tags: list[str]) -> list[Recipe]:
    return [recipe for tag in tags if (recipe := by_name(con, tag))]


def delete(con: sqlite3.Connection, recipe_id: int) -> bool:
    with con:
        deleted = con.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,)).rowcount
        if deleted:
            bump_version(con)
    return bool(deleted)
