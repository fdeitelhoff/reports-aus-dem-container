using System.Globalization;
using System.Text.Json;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;

public sealed class ReportDb(DbContextOptions<ReportDb> options) : DbContext(options);
public sealed record BookingRow(string Id, string Site, string Service, string Status,
    string Person, long Units, long? Cents);
public sealed record SavedExport(string Metadata, byte[] Payload);

public static class Data
{
    public const string Snapshot = "demo-2026-12-01-r1";

    public static void Initialize(string connectionString)
    {
        using var db = new SqliteConnection(connectionString);
        db.Open();
        using var journal = db.CreateCommand();
        journal.CommandText = "PRAGMA journal_mode=WAL";
        journal.ExecuteScalar();
        using var transaction = db.BeginTransaction(deferred: false);
        using var cmd = db.CreateCommand();
        cmd.Transaction = transaction;
        cmd.CommandText = "SELECT COUNT(*) FROM sqlite_schema WHERE name = 'Dataset' AND type = 'table'";
        if ((long)cmd.ExecuteScalar()! == 0)
        {
            cmd.CommandText = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "seed.sql"));
            cmd.ExecuteNonQuery();
        }
        cmd.CommandText = "SELECT Version FROM Dataset";
        if (!Equals(cmd.ExecuteScalar(), Snapshot))
            throw new InvalidOperationException("Die Datenbank gehört zu einem anderen Datenstand.");
        transaction.Commit();
    }

    public static async Task<ReportData?> Read(ReportDb db, string tenant, string kind,
        string subject, DateOnly start, string version, CancellationToken token)
    {
        string from = start.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        string until = start.AddMonths(1).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        var rows = await db.Database.SqlQuery<BookingRow>($"""
            SELECT b.Id, b.Site, b.Service, b.Status, b.Person, b.Units, p.Cents
            FROM Booking b JOIN Contract c ON b.Tenant=c.Tenant AND b.ContractId=c.ContractId
            LEFT JOIN Price p ON b.Tenant=p.Tenant AND b.PriceId=p.Id
            WHERE b.Tenant={tenant} AND b.Day >= {from} AND b.Day < {until}
              AND (({kind}='abrechnung' AND c.Customer={subject})
                OR ({kind}='nutzung' AND b.Person={subject}))
            ORDER BY b.Site,b.Day,b.Id
            """).ToListAsync(token);
        if (rows.Count == 0) return null;
        var lines = new List<ReportLine>(rows.Count);
        foreach (var row in rows)
        {
            if (kind == "abrechnung" && row.Cents is null)
                throw new BillingError($"Buchung {row.Id}: Preis fehlt.");
            long price = row.Cents.GetValueOrDefault();
            long amount = row.Status == "storniert" ? 0 : checked(row.Units * price);
            lines.Add(new(row.Id, row.Site, row.Service, row.Status, row.Person,
                row.Units, price, amount));
        }
        return new(tenant, kind, from[..7], subject, version, lines);
    }

    public static Task<int> Save(ReportDb db, ReportMetadata metadata, string owner,
        byte[] file, CancellationToken token)
    {
        string json = JsonSerializer.Serialize(metadata, JsonSerializerOptions.Web);
        return db.Database.ExecuteSqlInterpolatedAsync($"""
            INSERT INTO Export (Id,Tenant,Owner,Metadata,Payload)
            VALUES ({metadata.Id},{metadata.Tenant},{owner},{json},{file})
            """, token);
    }

    public static Task<SavedExport?> Find(ReportDb db, string tenant, string owner,
        string id, CancellationToken token) =>
        db.Database.SqlQuery<SavedExport>($"""
            SELECT Metadata,Payload FROM Export WHERE Id={id} AND Tenant={tenant} AND Owner={owner}
            """).SingleOrDefaultAsync(token);
}
