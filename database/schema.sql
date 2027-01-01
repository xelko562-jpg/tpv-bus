PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS stops(id INTEGER PRIMARY KEY, name TEXT NOT NULL, position INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS fares(id INTEGER PRIMARY KEY, origin INTEGER NOT NULL REFERENCES stops(id), destination INTEGER NOT NULL REFERENCES stops(id), cents INTEGER NOT NULL CHECK(cents>=0), effective TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sales(id TEXT PRIMARY KEY, number INTEGER NOT NULL, day TEXT NOT NULL, timestamp TEXT NOT NULL, origin INTEGER NOT NULL REFERENCES stops(id), destination INTEGER NOT NULL REFERENCES stops(id), origin_name TEXT NOT NULL, destination_name TEXT NOT NULL, cents INTEGER NOT NULL, bus TEXT NOT NULL, driver TEXT NOT NULL, void_reason TEXT, synced TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0, terminal_id TEXT REFERENCES terminals(id), ticket_ref TEXT);
CREATE TABLE IF NOT EXISTS closings(id INTEGER PRIMARY KEY, bus TEXT NOT NULL, driver TEXT NOT NULL, day TEXT NOT NULL, count INTEGER NOT NULL, expected INTEGER NOT NULL, declared INTEGER NOT NULL, created TEXT NOT NULL, demo INTEGER NOT NULL DEFAULT 0, UNIQUE(bus,driver,day));
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, action TEXT NOT NULL, detail TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS devices(bus TEXT PRIMARY KEY, seen TEXT NOT NULL, pending INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS terminals(
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    bus TEXT NOT NULL,
    secret_hash TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created TEXT NOT NULL,
    revoked TEXT,
    seen TEXT,
    pending INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ticket_counters(
    terminal_id TEXT NOT NULL REFERENCES terminals(id),
    day TEXT NOT NULL,
    next_number INTEGER NOT NULL CHECK(next_number>0),
    PRIMARY KEY(terminal_id,day)
);

CREATE TABLE IF NOT EXISTS routes(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    created TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS route_stops(
    id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES routes(id) ON DELETE CASCADE,
    stop_id INTEGER NOT NULL REFERENCES stops(id),
    position INTEGER NOT NULL,
    UNIQUE(route_id, position),
    UNIQUE(route_id, stop_id)
);

CREATE TABLE IF NOT EXISTS route_segments(
    id INTEGER PRIMARY KEY,
    route_id INTEGER NOT NULL REFERENCES routes(id) ON DELETE CASCADE,
    origin_stop_id INTEGER NOT NULL REFERENCES stops(id),
    destination_stop_id INTEGER NOT NULL REFERENCES stops(id),
    cents INTEGER NOT NULL CHECK(cents>=0),
    UNIQUE(route_id, origin_stop_id, destination_stop_id)
);

CREATE TABLE IF NOT EXISTS weekly_turns(
    id INTEGER PRIMARY KEY,
    bus TEXT NOT NULL,
    weekday INTEGER NOT NULL CHECK(weekday>=0 AND weekday<=6),
    route_id INTEGER NOT NULL REFERENCES routes(id),
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE(bus, weekday)
);
