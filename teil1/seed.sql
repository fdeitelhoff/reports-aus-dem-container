PRAGMA foreign_keys = ON;
CREATE TABLE Contract (Id TEXT PRIMARY KEY, Customer TEXT NOT NULL UNIQUE);
CREATE TABLE Price (Id TEXT PRIMARY KEY, Cents INTEGER NOT NULL CHECK (Cents >= 0));
CREATE TABLE Booking (
    Id TEXT PRIMARY KEY, ContractId TEXT NOT NULL REFERENCES Contract(Id),
    Site TEXT NOT NULL, Day TEXT NOT NULL, Service TEXT NOT NULL,
    Units INTEGER NOT NULL CHECK (Units > 0), PriceId TEXT REFERENCES Price(Id),
    Status TEXT NOT NULL CHECK (Status IN ('gebucht', 'storniert'))
);
INSERT INTO Contract VALUES ('V-7', 'K-17'), ('V-8', 'K-99'), ('V-9', 'K-23');
INSERT INTO Price VALUES ('W1', 4900), ('B1', 3200);
INSERT INTO Booking VALUES
  ('B-101','V-7','Nord','2026-11-03','Werkstatt',2,'W1','gebucht'),
  ('B-102','V-7','Süd', '2026-11-10','Beratung', 1,'B1','gebucht'),
  ('B-103','V-7','Nord','2026-11-20','Werkstatt',1,'W1','storniert'),
  ('B-104','V-7','Nord','2026-12-01','Werkstatt',1,'W1','gebucht'),
  ('B-105','V-8','West','2026-11-15','Beratung', 1,'B1','gebucht'),
  ('B-201','V-9','Ost', '2026-11-09','Beratung', 1,NULL,'gebucht');
