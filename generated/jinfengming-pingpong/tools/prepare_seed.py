from pathlib import Path

HASH = "$2a$10$.H6O3rM9enLpHtJes6m82.WpP0udBt0KU911u6sGrlCuNdzmxQMcq"
PLACEHOLDER = "$2a$10$DEMO_HASH_PLACEHOLDER_000000000000000000000000000000"
base = Path(__file__).resolve().parents[3]
ddl_src = base / "docs/acceptance/jinfengming/realrun/extracted/a05-ddl.sql"
seed_src = base / "docs/acceptance/jinfengming/realrun/extracted/a05-seed.sql"
out_dir = Path(__file__).resolve().parent
ddl = ddl_src.read_text(encoding="utf-8")
seed = seed_src.read_text(encoding="utf-8")
assert PLACEHOLDER in seed
prefix = "SET NAMES utf8mb4;\n"
ddl = ddl if "SET NAMES" in ddl else prefix + ddl
seed = seed if "SET NAMES" in seed else prefix + seed
(out_dir / "ddl.local.sql").write_text(ddl, encoding="utf-8")
(out_dir / "seed.local.sql").write_text(seed.replace(PLACEHOLDER, HASH), encoding="utf-8")
print("prepared ddl.local.sql and seed.local.sql; placeholders replaced:", seed.count(PLACEHOLDER))
