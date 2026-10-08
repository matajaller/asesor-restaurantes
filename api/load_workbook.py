import sys
import pandas as pd
from db import get_connection, init_db

# Sheet and column names as they appear in costos_restaurante.xlsx
SHEET_INGREDIENTS = "Productos para comprar"
SHEET_DISHES = "Comidas"
SHEET_RECIPES = "Recetas"


def load_workbook(path):
    ing = pd.read_excel(path, sheet_name=SHEET_INGREDIENTS).dropna(subset=["Ingrediente", "Precio"])
    dsh = pd.read_excel(path, sheet_name=SHEET_DISHES).dropna(subset=["Platillo", "Precio de venta"])
    rec = pd.read_excel(path, sheet_name=SHEET_RECIPES).dropna(subset=["Platillo", "Ingrediente", "Cantidad"])

    init_db()
    conn = get_connection()
    try:
        # Ingredients: insert new ones, update the ones that already exist (upsert)
        for r in ing.to_dict("records"):
            name = str(r["Ingrediente"]).strip()
            unit = None if pd.isna(r["Unidad"]) else str(r["Unidad"]).strip()
            price = float(r["Precio"])

            old = conn.execute(
                "SELECT unit_price FROM ingredients WHERE name = ?", (name,)
            ).fetchone()

            conn.execute(
                """
                INSERT INTO ingredients (name, unit, unit_price)
                VALUES (?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    unit = excluded.unit,
                    unit_price = excluded.unit_price
                """,
                (name, unit, price),
            )

            # History only grows when the price is new or actually changed
            if old is None or old["unit_price"] != price:
                conn.execute(
                    """
                    INSERT INTO price_history (ingredient_id, unit_price, source)
                    SELECT id, ?, 'workbook' FROM ingredients WHERE name = ?
                    """,
                    (price, name),
                )

        # Dishes: same upsert pattern
        for r in dsh.to_dict("records"):
            conn.execute(
                """
                INSERT INTO dishes (name, sale_price)
                VALUES (?, ?)
                ON CONFLICT(name) DO UPDATE SET sale_price = excluded.sale_price
                """,
                (str(r["Platillo"]).strip(), float(r["Precio de venta"])),
            )

        # Recipes: names get translated into ids by joining against both tables
        unmatched = []
        for r in rec.to_dict("records"):
            dish = str(r["Platillo"]).strip()
            ingredient = str(r["Ingrediente"]).strip()
            cur = conn.execute(
                """
                INSERT INTO recipe_items (dish_id, ingredient_id, quantity)
                SELECT d.id, i.id, ?
                FROM dishes d, ingredients i
                WHERE d.name = ? AND i.name = ?
                ON CONFLICT(dish_id, ingredient_id) DO UPDATE SET
                    quantity = excluded.quantity
                """,
                (float(r["Cantidad"]), dish, ingredient),
            )
            # Zero rows inserted means the dish or ingredient name has no match
            if cur.rowcount == 0:
                unmatched.append((dish, ingredient))

        conn.commit()

        for table in ("ingredients", "dishes", "recipe_items", "price_history"):
            n = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            print(f"{table}: {n} rows")

        if unmatched:
            print("\nRecipe rows skipped (name not found in Comidas or Productos para comprar):")
            for dish, ingredient in unmatched:
                print(f"  {dish} -> {ingredient}")
    finally:
        conn.close()


if __name__ == "__main__":
    load_workbook(sys.argv[1])