-- Enable foreign keys on every connection that writes to the database.
PRAGMA foreign_keys = ON;
BEGIN;

CREATE TABLE IF NOT EXISTS parts (
    part_id INTEGER PRIMARY KEY,
    sku TEXT NOT NULL UNIQUE CHECK (length(trim(sku)) > 0 AND sku = trim(sku)),
    part_name TEXT NOT NULL CHECK (length(trim(part_name)) > 0)
);

CREATE TABLE IF NOT EXISTS locations (
    location_id INTEGER PRIMARY KEY,
    location_code TEXT NOT NULL UNIQUE
        CHECK (length(trim(location_code)) > 0 AND location_code = trim(location_code)),
    location_name TEXT NOT NULL CHECK (length(trim(location_name)) > 0)
);

-- A missing row means the part is not tracked at this location.
-- A tracked part with no stock has an explicit row with on_hand = 0.
CREATE TABLE IF NOT EXISTS inventory_levels (
    part_id INTEGER NOT NULL REFERENCES parts(part_id) ON DELETE RESTRICT,
    location_id INTEGER NOT NULL REFERENCES locations(location_id) ON DELETE RESTRICT,
    on_hand INTEGER NOT NULL CHECK (typeof(on_hand) = 'integer' AND on_hand >= 0),
    reorder_point INTEGER NOT NULL
        CHECK (typeof(reorder_point) = 'integer' AND reorder_point >= 0),
    PRIMARY KEY (part_id, location_id)
) WITHOUT ROWID;

CREATE INDEX IF NOT EXISTS inventory_levels_by_location
    ON inventory_levels (location_id, part_id);

COMMIT;
