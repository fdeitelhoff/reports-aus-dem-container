using System.Globalization;
using Microsoft.EntityFrameworkCore;

public sealed class BillingDb(DbContextOptions<BillingDb> options) : DbContext(options);

public sealed record BookingRow(string Id, string Contract, string Site,
    string Service, long Units, long? PriceCents, string Status);

public sealed record Line(string Id, string Service, string Status, long Units,
    long UnitCents, long AmountCents, string Site);

public sealed record SiteGroup(string Site, List<Line> Lines, long SubtotalCents);

public sealed record Report(string Customer, string Month, List<Line> Lines,
    long TotalCents, string Contract)
{
    public IEnumerable<SiteGroup> Sites => Lines.GroupBy(line => line.Site)
        .Select(group => new SiteGroup(group.Key, group.ToList(),
            group.Sum(line => line.AmountCents)));
}

public sealed class BillingError(string message) : Exception(message);

public static class Billing
{
    public static async Task<Report?> Read(BillingDb db, string customer,
        DateOnly start, CancellationToken cancellation)
    {
        var from = start.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        var until = start.AddMonths(1).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
        var rows = await db.Database.SqlQuery<BookingRow>($"""
            SELECT b.Id, b.ContractId AS Contract, b.Site, b.Service, b.Units,
                   p.Cents AS PriceCents, b.Status
            FROM Booking AS b JOIN Contract AS c ON c.Id = b.ContractId
            LEFT JOIN Price AS p ON p.Id = b.PriceId
            WHERE c.Customer = {customer} AND b.Day >= {from} AND b.Day < {until}
            ORDER BY b.Site, b.Day, b.Id
            """).ToListAsync(cancellation);
        if (rows.Count == 0) return null;
        var lines = rows.Select(ToLine).ToList();
        return new Report(customer, from[..7], lines,
            lines.Sum(line => line.AmountCents), rows[0].Contract);
    }

    public static Line ToLine(BookingRow row)
    {
        long price = row.PriceCents
            ?? throw new BillingError($"Buchung {row.Id}: Preis fehlt.");
        long amount = row.Status == "storniert"
            ? 0 : checked(row.Units * price);
        return new Line(row.Id, row.Service, row.Status, row.Units,
            price, amount, row.Site);
    }
}
