-- Synthetic inventory for a demo database. Safe to rerun: existing rows are not overwritten.
PRAGMA foreign_keys = ON;
BEGIN;

INSERT INTO parts (sku, part_name) VALUES
    ('BRG-6204', 'Ball bearing'),
    ('BLT-M8', 'M8 hex bolt'),
    ('FLTR-01', 'Air filter'),
    ('SEAL-25', 'Shaft seal')
ON CONFLICT (sku) DO NOTHING;

INSERT INTO locations (location_code, location_name) VALUES
    ('ASSEMBLY', 'Assembly stockroom'),
    ('CENTRAL', 'Central warehouse'),
    ('MAINT', 'Maintenance crib')
ON CONFLICT (location_code) DO NOTHING;

-- Include zero stock, below threshold, exactly at threshold, and healthy stock.
WITH demo(sku, location_code, on_hand, reorder_point) AS (
    VALUES
        ('BRG-6204', 'ASSEMBLY', 12, 20),
        ('BRG-6204', 'CENTRAL', 60, 30),
        ('BLT-M8', 'ASSEMBLY', 25, 25),
        ('BLT-M8', 'CENTRAL', 120, 50),
        ('FLTR-01', 'MAINT', 0, 8),
        ('SEAL-25', 'ASSEMBLY', 9, 5),
        ('SEAL-25', 'MAINT', 2, 6)
)
INSERT INTO inventory_levels (part_id, location_id, on_hand, reorder_point)
SELECT p.part_id, l.location_id, d.on_hand, d.reorder_point
FROM demo AS d
JOIN parts AS p ON p.sku = d.sku
JOIN locations AS l ON l.location_code = d.location_code
WHERE 1
ON CONFLICT (part_id, location_id) DO NOTHING;

COMMIT;
