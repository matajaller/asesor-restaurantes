from db import get_connection

# Cost of a dish = sum of (quantity used x current unit price) over its recipe rows
MARGINS_QUERY = """
SELECT
    d.name                                              AS dish,
    d.sale_price                                        AS sale_price,
    ROUND(SUM(ri.quantity * i.unit_price), 2)           AS cost,
    ROUND(d.sale_price - SUM(ri.quantity * i.unit_price), 2) AS profit,
    ROUND((d.sale_price - SUM(ri.quantity * i.unit_price)) / d.sale_price * 100, 1) AS margin_pct
FROM dishes d
JOIN recipe_items ri ON ri.dish_id = d.id
JOIN ingredients i   ON i.id = ri.ingredient_id
GROUP BY d.id
ORDER BY margin_pct ASC
"""


def get_margins():
    conn = get_connection()
    try:
        return [dict(row) for row in conn.execute(MARGINS_QUERY).fetchall()]
    finally:
        conn.close()


if __name__ == "__main__":
    print(f"{'Dish':<20}{'Price':>8}{'Cost':>8}{'Profit':>8}{'Margin %':>10}")
    for m in get_margins():
        print(f"{m['dish']:<20}{m['sale_price']:>8.2f}{m['cost']:>8.2f}{m['profit']:>8.2f}{m['margin_pct']:>10.1f}")