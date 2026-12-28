CREATE TABLE Dataset (Version TEXT PRIMARY KEY);
INSERT INTO Dataset VALUES ('demo-2026-12-01-r1');

CREATE TABLE Contract (
    Tenant TEXT NOT NULL, Customer TEXT NOT NULL, ContractId TEXT NOT NULL,
    PRIMARY KEY (Tenant, Customer), UNIQUE (Tenant, ContractId)
);
CREATE TABLE Price (
    Tenant TEXT NOT NULL, Id TEXT NOT NULL, Cents INTEGER NOT NULL CHECK(Cents >= 0),
    PRIMARY KEY (Tenant, Id)
);
CREATE TABLE Booking (
    Tenant TEXT NOT NULL, Id TEXT NOT NULL, ContractId TEXT NOT NULL, Person TEXT NOT NULL,
    Day TEXT NOT NULL, Site TEXT NOT NULL, Service TEXT NOT NULL, Units INTEGER NOT NULL CHECK(Units > 0),
    PriceId TEXT, Status TEXT NOT NULL CHECK(Status IN ('gebucht','storniert')),
    PRIMARY KEY(Tenant, Id), FOREIGN KEY(Tenant, ContractId) REFERENCES Contract(Tenant, ContractId),
    FOREIGN KEY(Tenant, PriceId) REFERENCES Price(Tenant, Id)
);
CREATE INDEX BookingPerson ON Booking(Tenant, Person, Day);
CREATE INDEX BookingContract ON Booking(Tenant, ContractId, Day);

INSERT INTO Contract VALUES
 ('nordlicht','K-17','V-7'), ('nordlicht','K-23','V-9'),
 ('uferwerk','K-17','V-7'), ('uferwerk','K-23','V-9');
INSERT INTO Price VALUES
 ('nordlicht','W1',4900), ('nordlicht','B1',3200),
 ('uferwerk','W1',1750), ('uferwerk','B1',1250);
INSERT INTO Booking VALUES
 ('nordlicht','B-101','V-7','P-1','2026-11-03','Nord','Werkstatt',2,'W1','gebucht'),
 ('nordlicht','B-102','V-7','P-2','2026-11-10','Süd','Beratung',1,'B1','gebucht'),
 ('nordlicht','B-103','V-7','P-1','2026-11-20','Nord','Werkstatt',1,'W1','storniert'),
 ('nordlicht','B-104','V-7','P-1','2026-12-01','Nord','Werkstatt',1,'W1','gebucht'),
 ('nordlicht','B-201','V-9','P-9','2026-11-09','Ost','Beratung',1,NULL,'gebucht'),
 ('uferwerk','U-101','V-7','P-1','2026-11-03','Hafen','Werkstatt',2,'W1','gebucht'),
 ('uferwerk','U-102','V-7','P-2','2026-11-10','Kai','Beratung',1,'B1','gebucht'),
 ('uferwerk','U-103','V-7','P-1','2026-11-20','Hafen','Werkstatt',1,'W1','storniert'),
 ('uferwerk','U-201','V-9','P-9','2026-11-09','Kai','Beratung',1,NULL,'gebucht');

-- 498 weitere Kunden je Mandant. Zusammen mit K-17 und K-23 sind es genau 1000.
WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i < 498),
 tenants(t) AS (VALUES('nordlicht'),('uferwerk'))
INSERT INTO Contract SELECT t, printf('K-S%04d',i), printf('V-S%04d',i) FROM n CROSS JOIN tenants;
INSERT INTO Booking
 SELECT Tenant, 'S-' || Customer, ContractId, 'P-' || Customer, '2026-11-12',
        'Zentrale', 'Werkstatt', 1, 'W1', 'gebucht'
 FROM Contract WHERE Customer LIKE 'K-S%';

CREATE TABLE Export (
    Id TEXT PRIMARY KEY, Tenant TEXT NOT NULL, Owner TEXT NOT NULL,
    Metadata TEXT NOT NULL, Payload BLOB NOT NULL
);
