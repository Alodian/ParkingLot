
CREATE TABLE users (
    user_id        SERIAL PRIMARY KEY,
    email          VARCHAR(255) NOT NULL UNIQUE,
    password_hash  TEXT NOT NULL,              
    full_name      VARCHAR(100),
    created_at     TIMESTAMP NOT NULL DEFAULT NOW()
);

CREATE TABLE locations (
    location_id  SERIAL PRIMARY KEY,
    latitude     NUMERIC(9,6) NOT NULL CHECK (latitude   BETWEEN -90  AND 90),
    longitude    NUMERIC(9,6) NOT NULL CHECK (longitude  BETWEEN -180 AND 180),
    latitude_2   NUMERIC(9,6)          CHECK (latitude_2  BETWEEN -90  AND 90),
    longitude_2  NUMERIC(9,6)          CHECK (longitude_2 BETWEEN -180 AND 180),
    CHECK ((latitude_2 IS NULL) = (longitude_2 IS NULL)),

    center_lat   NUMERIC(9,6) GENERATED ALWAYS AS
                     (COALESCE((latitude  + latitude_2)  / 2, latitude))  STORED,
    center_lon   NUMERIC(9,6) GENERATED ALWAYS AS
                     (COALESCE((longitude + longitude_2) / 2, longitude)) STORED
);
 

CREATE TABLE buildings (
    building_id  SERIAL PRIMARY KEY,
    name         VARCHAR(100) NOT NULL UNIQUE,
    location_id  INT NOT NULL UNIQUE REFERENCES locations(location_id)
);
 

CREATE TABLE parking_lots (
    lot_id       SERIAL PRIMARY KEY,
    name         VARCHAR(100) NOT NULL UNIQUE,
    capacity     INT NOT NULL CHECK (capacity > 0),
    location_id  INT NOT NULL UNIQUE REFERENCES locations(location_id)
);
 
CREATE TABLE building_lot_distances (
    building_id   INT NOT NULL REFERENCES buildings(building_id)   ON DELETE CASCADE,
    lot_id        INT NOT NULL REFERENCES parking_lots(lot_id)     ON DELETE CASCADE,
    walk_minutes  INT NOT NULL CHECK (walk_minutes >= 0),
    PRIMARY KEY (building_id, lot_id)
);
 
CREATE TABLE lot_occupancy (
    lot_id          INT NOT NULL REFERENCES parking_lots(lot_id) ON DELETE CASCADE,
    day_of_week     SMALLINT NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    slot_start      TIME NOT NULL,
    occupied_spots  INT NOT NULL CHECK (occupied_spots >= 0),
    PRIMARY KEY (lot_id, day_of_week, slot_start)
);

CREATE TABLE saved_classes (
    class_id     SERIAL PRIMARY KEY,
    user_id      INT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    class_name   VARCHAR(100) NOT NULL,
    building_id  INT NOT NULL REFERENCES buildings(building_id),
    day_of_week  SMALLINT NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    start_time   TIME NOT NULL
);
 
CREATE INDEX idx_saved_classes_user ON saved_classes(user_id);
CREATE INDEX idx_occupancy_lookup   ON lot_occupancy(day_of_week, slot_start);
 
WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.71075892259593, -75.12023055570266)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Robinson Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.71183366665176, -75.1196053742255)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'James Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.71174533215607, -75.121130051635)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Pfleeger Concert', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.713045800833115, -75.12183178607916)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Engineering Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.71009394699566, -75.12286843913405)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Business Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.70970624609087, -75.12181264787348)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Westby Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.709728554995564, -75.1207166593694)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Science Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.70931385997456, -75.11970871354097)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Savitz Hall', location_id FROM loc;

WITH loc AS (
    INSERT INTO locations (latitude, longitude)
    VALUES (39.70931385997456, -75.11970871354097)
    RETURNING location_id
)
INSERT INTO buildings (name, location_id)
SELECT 'Campbell L', location_id FROM loc;



