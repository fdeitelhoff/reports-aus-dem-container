using System.Globalization;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;

const string connectionString = "Data Source=abrechnung;Mode=Memory;Cache=Shared";
var builder = WebApplication.CreateBuilder(args);
builder.Services.AddDbContext<BillingDb>(options => options.UseSqlite(connectionString));
var app = builder.Build();

// Solange diese Verbindung lebt, bleibt die synthetische SQLite-Datenbank erhalten.
using var keeper = new SqliteConnection(connectionString);
keeper.Open();
using (var seed = keeper.CreateCommand())
{
    seed.CommandText = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "seed.sql"));
    seed.ExecuteNonQuery();
}
ReportPdf.Initialize();

app.MapGet("/abrechnungen/{customer}/{month}.pdf", async Task<IResult>
    (string customer, string month, BillingDb db, CancellationToken cancellation) =>
{
    if (!DateOnly.TryParseExact(month + "-01", "yyyy-MM-dd",
            CultureInfo.InvariantCulture, DateTimeStyles.None, out var start)
        || start.Year == 9999 && start.Month == 12)
        return Results.BadRequest("Monat im Format JJJJ-MM angeben.");

    try
    {
        var report = await Billing.Read(db, customer, start, cancellation);
        if (report is null) return Results.NotFound();
        return Results.File(ReportPdf.Render(report), "application/pdf");
    }
    catch (BillingError error)
    {
        return Results.Problem(detail: error.Message, statusCode: 422,
            title: "Abrechnung unvollständig");
    }
});
app.Run();
