-- One row per ingredient (sheet: Productos para comprar)
CREATE TABLE IF NOT EXISTS ingredients (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    unit       TEXT,
    unit_price REAL NOT NULL
);

-- One row per dish (sheet: Comidas)
CREATE TABLE IF NOT EXISTS dishes (
    id         INTEGER PRIMARY KEY,
    name       TEXT NOT NULL UNIQUE,
    sale_price REAL NOT NULL
);

-- Links a dish to its ingredients and how much of each it uses (sheet: Recetas)
CREATE TABLE IF NOT EXISTS recipe_items (
    dish_id       INTEGER NOT NULL REFERENCES dishes(id),
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    quantity      REAL NOT NULL,
    PRIMARY KEY (dish_id, ingredient_id)
);

-- Every price an ingredient has had, with where it came from (manual, receipt scan)
CREATE TABLE IF NOT EXISTS price_history (
    id            INTEGER PRIMARY KEY,
    ingredient_id INTEGER NOT NULL REFERENCES ingredients(id),
    unit_price    REAL NOT NULL,
    source        TEXT,
    recorded_at   TEXT NOT NULL DEFAULT (datetime('now'))
);