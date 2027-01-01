import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

from app import recipes
from app.db import MIGRATIONS, connect, data_version, migrate
from app.recipes import Fields, Ingredient


def lasagne(**fields):
    return Fields(
        **{
            "name": "lasagne",
            "url": "https://www.ricardocuisine.com/recettes/lasagne",
            "ingredients": [Ingredient("2", "oignons émincés"), Ingredient("", " ")],
            "steps": ["Dorer le bœuf.", "  "],
            **fields,
        }
    )


def test_a_recipe_is_cleaned_up_and_found_by_name(con):
    recipe = recipes.add(
        con,
        lasagne(servings=" 6 portions", time="1 h 30", notes=" Trop salé.\r\nMoins. "),
        "Claude",
    )
    assert recipe.name == "Lasagne"
    assert recipe.site == "ricardocuisine.com"
    assert recipe.servings == "6 portions"
    assert recipe.ingredients == [Ingredient("2", "oignons émincés")]
    assert recipe.steps == ["Dorer le bœuf."]
    assert recipe.notes == "Trop salé.\nMoins."
    assert recipe.added_by == "Claude"
    assert recipes.by_name(con, "LASAGNE") == recipe


def test_a_step_stays_on_one_line(con):
    recipe = recipes.add(con, lasagne(steps=["Pétrir\n10 min."]), "Claude")
    assert recipe.steps == ["Pétrir 10 min."]


def test_updating_a_recipe_moves_it_first(con):
    bread = recipes.add(
        con, Fields("Pain", ingredients=[Ingredient("500 g", "farine")], steps=["Cuire."]), "Jacob"
    )
    recipes.add(con, Fields("Soupe"), "Claude")
    con.execute("UPDATE recipes SET updated_at = '2026-01-01T00:00:00+00:00'")
    version = data_version(con)
    changed = recipes.update(
        con,
        bread.id,
        replace(bread, ingredients=[Ingredient("530 g", "farine")], notes="Pâte collante."),
    )
    assert changed.id == bread.id
    assert changed.ingredients == [Ingredient("530 g", "farine")]
    assert (changed.steps, changed.notes, changed.added_by) == (
        ["Cuire."],
        "Pâte collante.",
        "Jacob",
    )
    assert [r.name for r in recipes.list_recipes(con)] == ["Pain", "Soupe"]
    assert data_version(con) == version + 1


def test_updating_a_missing_recipe_fails(con):
    with pytest.raises(LookupError, match="Aucune recette 99"):
        recipes.update(con, 99, Fields("Pain"))


def test_a_taken_name_is_refused_and_changes_nothing(con):
    bread = recipes.add(con, Fields("Pain de ménage", notes="Parfait."), "Jacob")
    soup = recipes.add(con, Fields("Soupe"), "Jacob")
    with pytest.raises(ValueError, match="Une recette s'appelle déjà « Pain de menage »"):
        recipes.add(con, Fields("pain de menage"), "Claude")
    with pytest.raises(ValueError, match="s'appelle déjà"):
        recipes.update(con, soup.id, Fields("PAIN DE MÉNAGE"))
    assert recipes.list_recipes(con) == [soup, bread]


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"name": " "}, "doit avoir un nom"),
        ({"url": "javascript:alert(1)"}, "Lien invalide"),
        ({"url": "ftp://example.com/x"}, "Lien invalide"),
        ({"url": "https://"}, "Lien invalide"),
        ({"ingredients": [Ingredient("500 g", " ")]}, "Il manque le nom .* « 500 g »"),
    ],
)
def test_an_invalid_recipe_is_refused(con, fields, message):
    with pytest.raises(ValueError, match=message):
        recipes.add(con, lasagne(**fields), "Jacob")
    assert recipes.list_recipes(con) == []


def test_recipes_for_tags_and_delete(con):
    recipe = recipes.add(con, lasagne(), "Claude")
    assert [r.name for r in recipes.for_tags(con, ["Souper", "Lasagne"])] == ["Lasagne"]
    assert recipes.delete(con, recipe.id)
    assert not recipes.delete(con, recipe.id)
    assert recipes.get(con, recipe.id) is None


def test_cards_saved_before_the_notes_column_are_kept(tmp_path):
    path = tmp_path / "old.sqlite3"
    with closing(sqlite3.connect(path)) as old:
        for script in MIGRATIONS[:7]:
            old.executescript(script)
        old.execute("PRAGMA user_version = 7")
        old.execute(
            "INSERT INTO recipes (name, name_key, ingredients, steps, added_by, created_at,"
            " updated_at) VALUES ('Pain', 'pain', '[]', '[\"Cuire.\"]', 'Claude', '', '')"
        )
        old.commit()
    with closing(connect(path)) as con:
        migrate(con)
        [card] = recipes.list_recipes(con)
    assert (card.name, card.steps, card.notes) == ("Pain", ["Cuire."], "")
