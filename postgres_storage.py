import json
import math
from datetime import time as clock_time

from campus import solve_3x3
from campus_data import BUILDINGS, MAP_HEIGHT, MAP_WIDTH, find_building
from parking_logic import minutes_to_label, time_to_minutes
from seed import DAY_BUSYNESS, OVERALL_LOAD, PULL_DISTANCE, STEEPNESS, ZONE_EXPONENT, how_busy_is_campus
from settings import WEEKDAYS, get_setting


SCHEMA_CHANGES = """
ALTER TABLE users ADD COLUMN IF NOT EXISTS first_name VARCHAR(50) NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN IF NOT EXISTS last_name  VARCHAR(50) NOT NULL DEFAULT '';
ALTER TABLE users ADD COLUMN IF NOT EXISTS semester   VARCHAR(20) NOT NULL DEFAULT '';
ALTER TABLE saved_classes ADD COLUMN IF NOT EXISTS arrival_time    TIME;
ALTER TABLE saved_classes ADD COLUMN IF NOT EXISTS parking_lot_id  VARCHAR(20);
ALTER TABLE saved_classes ADD COLUMN IF NOT EXISTS site_building_id VARCHAR(20);
ALTER TABLE saved_classes ALTER COLUMN building_id DROP NOT NULL;
ALTER TABLE saved_classes ALTER COLUMN start_time DROP NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS saved_classes_one_per_day ON saved_classes (user_id, day_of_week);
"""

schema_checked = {"done": False}


def connect():
    import psycopg2
    import psycopg2.extras

    try:
        conn = psycopg2.connect(
            host=get_setting("POSTGRES_HOST", "localhost"),
            port=get_setting("POSTGRES_PORT", "5432"),
            dbname=get_setting("POSTGRES_DB", "RowanParkingLot"),
            user=get_setting("POSTGRES_USER", "postgres"),
            password=get_setting("POSTGRES_PASSWORD", ""),
            sslmode=get_setting("POSTGRES_SSLMODE", "prefer"),
            connect_timeout=10,
            cursor_factory=psycopg2.extras.RealDictCursor,
        )
    except psycopg2.OperationalError as error:
        raise RuntimeError("Could not connect to PostgreSQL: " + str(error).strip().splitlines()[0]) from None

    if not schema_checked["done"]:
        try:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_CHANGES)
            conn.commit()
        except Exception as error:
            conn.rollback()
            conn.close()
            if getattr(error, "pgcode", None) == "42P01":      # table does not exist
                raise RuntimeError("Your tables were not found. Run DatabaseParkingLotFINAL.sql "
                                   "in the RowanParkingLot database first.") from None
            raise
        schema_checked["done"] = True
    return conn


def to_clock(label):
    """"9:30 AM" -> a TIME value (None stays None)."""
    minutes = time_to_minutes(label) if label else None
    return None if minutes is None else clock_time(minutes // 60, minutes % 60)


def from_clock(value):
    return None if value is None else minutes_to_label(value.hour * 60 + value.minute)


class PostgresStorage:
    def __init__(self):
        self.loaded = {}

    def load(self):
        conn = connect()
        try:
            with conn.cursor() as cur:
                lots = self.read_lots(cur)
                users = self.read_users(cur)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        db = {"users": users, "parkingLots": lots}
        self.loaded = {u["userId"]: json.dumps(u, sort_keys=True) for u in users}
        return db

    def read_lots(self, cur):
        to_map = self.map_formula(cur)

        cur.execute("SELECT p.lot_id, p.name, p.capacity, l.center_lat AS lat, l.center_lon AS lon "
                    "FROM parking_lots p JOIN locations l ON l.location_id = p.location_id ORDER BY p.lot_id")
        rows = []
        for r in cur.fetchall():
            x, y = to_map(float(r["lat"]), float(r["lon"]))          # percent of the picture
            rows.append({"id": r["lot_id"], "name": r["name"], "capacity": r["capacity"],
                         "lat": float(r["lat"]), "lon": float(r["lon"]), "x": x, "y": y})

        cur.execute("SELECT DISTINCT lot_id FROM lot_occupancy")
        have = {r["lot_id"] for r in cur.fetchall()}
        missing = [r for r in rows if r["id"] not in have]
        if missing:
            ratios = self.sample_ratios(rows)
            sample = []
            for r in missing:
                for number, day in enumerate(WEEKDAYS, start=1):
                    for hour in range(7, 19):
                        pressure = OVERALL_LOAD * DAY_BUSYNESS[day] * how_busy_is_campus(hour * 60) * ratios[r["id"]]
                        sample.append((r["id"], number, clock_time(hour, 0), max(0, round(pressure * r["capacity"]))))
            cur.executemany("INSERT INTO lot_occupancy (lot_id, day_of_week, slot_start, occupied_spots) "
                            "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING", sample)

        cur.execute("SELECT lot_id, day_of_week, slot_start, occupied_spots FROM lot_occupancy "
                    "WHERE day_of_week BETWEEN 1 AND 5 ORDER BY lot_id, day_of_week, slot_start")
        capacity = {r["id"]: r["capacity"] for r in rows}
        availability = {}
        for o in cur.fetchall():
            if o["lot_id"] in capacity:
                chance = 1 / (1 + math.exp(STEEPNESS * (o["occupied_spots"] / capacity[o["lot_id"]] - 0.95)))
                availability.setdefault(o["lot_id"], []).append({
                    "day": WEEKDAYS[o["day_of_week"] - 1], "time": from_clock(o["slot_start"]),
                    "probability": max(3, min(98, round(chance * 100)))})

        return [{
            "parkingLotId": "LOT-%02d" % r["id"], "lotName": r["name"],
            "shortName": r["name"][4:] if r["name"].startswith("Lot ") else r["name"],
            "mapX": r["x"], "mapY": r["y"], "latitude": round(r["lat"], 6), "longitude": round(r["lon"], 6),
            "availability": availability.get(r["id"], []),
        } for r in rows]

    def map_formula(self, cur):

        cur.execute("SELECT b.name, l.center_lat AS lat, l.center_lon AS lon "
                    "FROM buildings b JOIN locations l ON l.location_id = b.location_id")
        site = {b["name"]: b for b in BUILDINGS}
        pairs = [(float(r["lat"]), float(r["lon"]), site[r["name"]]["x"] / MAP_WIDTH * 100,
                  site[r["name"]]["y"] / MAP_HEIGHT * 100) for r in cur.fetchall() if r["name"] in site]
        if len(pairs) < 3:
            raise RuntimeError("Need at least 3 buildings with the same name in your buildings table and campus_data.py.")
        mean_lat = sum(p[0] for p in pairs) / len(pairs)
        mean_lon = sum(p[1] for p in pairs) / len(pairs)
        rows = [((lon - mean_lon) * 1000, (lat - mean_lat) * 1000, x, y) for lat, lon, x, y in pairs]
        n = len(rows)
        matrix = [[sum(u * u for u, v, x, y in rows), sum(u * v for u, v, x, y in rows), sum(u for u, v, x, y in rows)],
                  [sum(u * v for u, v, x, y in rows), sum(v * v for u, v, x, y in rows), sum(v for u, v, x, y in rows)],
                  [sum(u for u, v, x, y in rows), sum(v for u, v, x, y in rows), n]]
        fit_x = solve_3x3(matrix, [sum(u * x for u, v, x, y in rows), sum(v * x for u, v, x, y in rows), sum(x for u, v, x, y in rows)])
        fit_y = solve_3x3(matrix, [sum(u * y for u, v, x, y in rows), sum(v * y for u, v, x, y in rows), sum(y for u, v, x, y in rows)])
        if fit_x is None or fit_y is None:
            raise RuntimeError("The matching buildings are in a straight line, so the map can't be worked out.")

        def to_map(lat, lon):
            u, v = (lon - mean_lon) * 1000, (lat - mean_lat) * 1000
            return (round(min(100.0, max(0.0, fit_x[0] * u + fit_x[1] * v + fit_x[2])), 2),
                    round(min(100.0, max(0.0, fit_y[0] * u + fit_y[1] * v + fit_y[2])), 2))
        return to_map

    def sample_ratios(self, lots):
        pulls = {}
        for lot in lots:
            lx, ly = lot["x"] / 100 * MAP_WIDTH, lot["y"] / 100 * MAP_HEIGHT
            pulls[lot["id"]] = sum(math.exp(-math.hypot(lx - b["x"], ly - b["y"]) / PULL_DISTANCE) for b in BUILDINGS)
        all_pull, all_size = sum(pulls.values()), sum(l["capacity"] for l in lots)
        return {l["id"]: ((pulls[l["id"]] / all_pull) / (l["capacity"] / all_size)) ** ZONE_EXPONENT for l in lots}

    def read_users(self, cur):
        cur.execute("SELECT user_id, first_name, last_name, email, password_hash, semester "
                    "FROM users ORDER BY user_id")
        users = {}
        for r in cur.fetchall():
            users[r["user_id"]] = {
                "userId": r["user_id"], "firstName": r["first_name"], "lastName": r["last_name"],
                "email": r["email"], "password": r["password_hash"], "semester": r["semester"],
                "parkingSchedule": [],
            }
        cur.execute("SELECT user_id, class_name, day_of_week, start_time, arrival_time, parking_lot_id, "
                    "site_building_id FROM saved_classes "
                    "WHERE parking_lot_id IS NOT NULL AND day_of_week BETWEEN 1 AND 5 "
                    "ORDER BY user_id, day_of_week")
        for r in cur.fetchall():
            if r["user_id"] not in users:
                continue
            entry = {"day": WEEKDAYS[r["day_of_week"] - 1], "className": r["class_name"],
                     "arrivalTime": from_clock(r["arrival_time"]), "parkingLotId": r["parking_lot_id"]}
            if r["site_building_id"]:
                entry["buildingId"] = r["site_building_id"]
            if r["start_time"] is not None:
                entry["classStart"] = from_clock(r["start_time"])
            users[r["user_id"]]["parkingSchedule"].append(entry)
        return list(users.values())

    def save(self, db):
        changed = [u for u in db["users"] if json.dumps(u, sort_keys=True) != self.loaded.get(u["userId"])]
        if not changed:
            return
        conn = connect()
        try:
            with conn.cursor() as cur:
                for user in changed:
                    self.write_user(cur, user)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
        for user in changed:
            self.loaded[user["userId"]] = json.dumps(user, sort_keys=True)

    def write_user(self, cur, user):
        full_name = (user["firstName"] + " " + user["lastName"]).strip()
        cur.execute("SELECT 1 FROM users WHERE user_id = %s", (user["userId"],))
        if cur.fetchone():
            cur.execute("UPDATE users SET first_name=%s, last_name=%s, full_name=%s, email=%s, "
                        "password_hash=%s, semester=%s WHERE user_id=%s",
                        (user["firstName"], user["lastName"], full_name, user["email"],
                         user["password"], user["semester"], user["userId"]))
        else:
            cur.execute("INSERT INTO users (user_id, first_name, last_name, full_name, email, password_hash, semester) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                        (user["userId"], user["firstName"], user["lastName"], full_name,
                         user["email"], user["password"], user["semester"]))
            cur.execute("SELECT setval(pg_get_serial_sequence('users', 'user_id'), (SELECT MAX(user_id) FROM users))")

      
        cur.execute("DELETE FROM saved_classes WHERE user_id = %s", (user["userId"],))
        for entry in user["parkingSchedule"]:
            site_building = find_building(entry.get("buildingId"))
            building_id = None
            if site_building:
                cur.execute("SELECT building_id FROM buildings WHERE name = %s", (site_building["name"],))
                found = cur.fetchone()
                building_id = found["building_id"] if found else None
            cur.execute("INSERT INTO saved_classes (user_id, class_name, building_id, day_of_week, start_time, "
                        "arrival_time, parking_lot_id, site_building_id) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                        (user["userId"], entry.get("className") or "", building_id,
                         WEEKDAYS.index(entry["day"]) + 1, to_clock(entry.get("classStart")),
                         to_clock(entry["arrivalTime"]), entry["parkingLotId"], entry.get("buildingId")))


class FallbackStorage:


    def __init__(self, main, backup):
        self.main = main
        self.backup = backup
        self.using = main

    def load(self):
        try:
            self.using = self.main
            return self.main.load()
        except Exception as error:
            print("WARNING: PostgreSQL is not available, using the backup storage instead:", error)
            self.using = self.backup
            return self.backup.load()

    def save(self, db):
        # Saved to whichever one this request loaded from, so one request never splits across both
        self.using.save(db)


def make_postgres_storage():
    """What get_storage() in storage.py returns when STORAGE is "postgres"."""
    backup_name = get_setting("STORAGE_FALLBACK", "")
    if backup_name not in ("local", "jsonbin"):
        return PostgresStorage()

    import storage
    if backup_name == "jsonbin":
        backup = storage.JsonBinStorage(get_setting("JSONBIN_USERS_BIN_ID", ""), get_setting("JSONBIN_LOTS_BIN_ID", ""),
                                        get_setting("JSONBIN_API_KEY", ""),
                                        get_setting("JSONBIN_BASE_URL", "https://api.jsonbin.io/v3"))
    else:
        backup = storage.LocalStorage(storage.DATA_FOLDER)
    return FallbackStorage(PostgresStorage(), backup)