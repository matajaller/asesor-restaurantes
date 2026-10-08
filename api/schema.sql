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

-- One row per batch execution, so runs with different models can be compared
CREATE TABLE IF NOT EXISTS batch_runs (
    id           INTEGER PRIMARY KEY,
    model_dir    TEXT NOT NULL,
    receipts_dir TEXT NOT NULL,
    started_at   TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at  TEXT
);

-- One row per receipt per run: what the pipeline produced for that file
CREATE TABLE IF NOT EXISTS receipt_results (
    id             INTEGER PRIMARY KEY,
    run_id         INTEGER NOT NULL REFERENCES batch_runs(id),
    file_name      TEXT NOT NULL,
    receipt_type   TEXT,
    status         TEXT NOT NULL,          -- 'ok', 'empty' or 'error'
    lines_total    INTEGER NOT NULL DEFAULT 0,
    lines_complete INTEGER NOT NULL DEFAULT 0,
    seconds        REAL,
    error_message  TEXT,
    UNIQUE (run_id, file_name)
);