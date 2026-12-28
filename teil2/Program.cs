using System.Globalization;
using System.Security.Claims;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;
using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.IdentityModel.Tokens;

// LLCP formatiert gedruckte Dezimalwerte in der Kultur des Render-Threads.
CultureInfo.DefaultThreadCurrentCulture = CultureInfo.GetCultureInfo("de-DE");
CultureInfo.DefaultThreadCurrentUICulture = CultureInfo.GetCultureInfo("de-DE");
var builder = WebApplication.CreateBuilder(args);
var keyText = Environment.GetEnvironmentVariable("REPORT_JWT_KEY")
    ?? throw new InvalidOperationException("REPORT_JWT_KEY mit mindestens 32 zufälligen Bytes in Base64 setzen.");
var key = Convert.FromBase64String(keyText);
if (key.Length < 32) throw new InvalidOperationException("REPORT_JWT_KEY ist zu kurz.");
var dataDir = Path.GetFullPath(Environment.GetEnvironmentVariable("REPORT_DATA_DIR")
    ?? Path.Combine(AppContext.BaseDirectory, "daten"));
Directory.CreateDirectory(dataDir);
var dbConnection = new SqliteConnectionStringBuilder
{
    DataSource = Path.Combine(dataDir, "teil2.sqlite"),
    ForeignKeys = true, DefaultTimeout = 30
}.ToString();
Data.Initialize(dbConnection);
var templateRoot = Path.GetFullPath(Environment.GetEnvironmentVariable("REPORT_TEMPLATE_DIR")
    ?? Path.Combine(AppContext.BaseDirectory, "vorlagen"));
builder.Services.AddSingleton(new TemplateDirectory(templateRoot));
builder.Services.AddDbContext<ReportDb>(options => options.UseSqlite(dbConnection));
builder.Services.ConfigureHttpJsonOptions(options =>
    options.SerializerOptions.UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow);
builder.Services.AddAuthentication(JwtBearerDefaults.AuthenticationScheme).AddJwtBearer(options =>
{
    options.MapInboundClaims = false;
    options.TokenValidationParameters = new TokenValidationParameters
    {
        ValidateIssuer = true, ValidIssuer = "reports-demo",
        ValidateAudience = true, ValidAudience = "reporting-api",
        ValidateIssuerSigningKey = true, IssuerSigningKey = new SymmetricSecurityKey(key),
        ValidateLifetime = true, ClockSkew = TimeSpan.FromSeconds(15),
        RequireExpirationTime = true, RequireSignedTokens = true,
        ValidAlgorithms = [SecurityAlgorithms.HmacSha256]
    };
});
builder.Services.AddAuthorizationBuilder().AddPolicy("demo", policy => policy
    .RequireAuthenticatedUser().RequireClaim("sub").RequireClaim("tenant", "nordlicht", "uferwerk"));
var app = builder.Build();
app.UseAuthentication();
app.UseAuthorization();

app.MapGet("/healthz", () => Results.Ok(new { status = "bereit" }));
var api = app.MapGroup("/api").RequireAuthorization("demo");
api.MapGet("/reports", (ClaimsPrincipal identity, TemplateDirectory templates) =>
    Results.Ok(Catalog.Kinds.Where(kind => Catalog.Allowed(identity, kind))
        .Select(kind => Catalog.Describe(kind, templates.Path))));
api.MapGet("/reports/{kind}/parameters", (ClaimsPrincipal identity, string kind, TemplateDirectory templates) =>
    !Catalog.Kinds.Contains(kind) ? Results.NotFound() :
    !Catalog.Allowed(identity, kind) ? Results.Forbid() : Results.Ok(Catalog.Describe(kind, templates.Path)));
api.MapPost("/reports/{kind}/render", Render);
api.MapGet("/exports/{id}/metadata", (ClaimsPrincipal identity, ReportDb db, string id,
    CancellationToken token) => Previous(identity, db, id, true, token));
api.MapGet("/exports/{id}/file", (ClaimsPrincipal identity, ReportDb db, string id,
    CancellationToken token) => Previous(identity, db, id, false, token));
app.Run();

static async Task<IResult> Render(HttpContext context, string kind, RenderRequest request,
    ReportDb db, TemplateDirectory templates, CancellationToken token)
{
    var user = context.User;
    if (!Catalog.Kinds.Contains(kind)) return Results.NotFound();
    if (!Catalog.Allowed(user, kind)) return Results.Forbid();
    if (!DateOnly.TryParseExact(request.Month + "-01", "yyyy-MM-dd", CultureInfo.InvariantCulture,
        DateTimeStyles.None, out var start) || (start.Year == 9999 && start.Month == 12))
        return Results.BadRequest("month erwartet JJJJ-MM.");
    if (request.Format is not ("pdf" or "xlsx"))
        return Results.BadRequest("format erwartet pdf oder xlsx.");
    if (request.TemplateVersion is null || !Outputs.Versions(kind, templates.Path).Contains(request.TemplateVersion))
        return Results.BadRequest("Unbekannte Vorlagenversion.");
    var subject = kind == "abrechnung" ? request.CustomerId : request.PersonId;
    var other = kind == "abrechnung" ? request.PersonId : request.CustomerId;
    if (string.IsNullOrWhiteSpace(subject) || subject.Length > 40 || other is not null)
        return Results.BadRequest("Der Dokumenttyp benötigt genau den zugehörigen Empfängerparameter.");
    if (!Catalog.Allowed(user, kind, subject)) return Results.Forbid();
    var tenant = user.FindFirstValue("tenant")!;
    var owner = user.FindFirstValue("sub")!;
    try
    {
        var report = await Data.Read(db, tenant, kind, subject, start, request.TemplateVersion, token);
        if (report is null) return Results.NotFound();
        byte[] file = Outputs.Render(report, request.Format, templates.Path);
        string contentType = request.Format == "pdf" ? "application/pdf" :
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        var metadata = new ReportMetadata(Guid.NewGuid().ToString("N"), tenant, kind, report.Month,
            subject, report.Version, Data.Snapshot, request.Format, contentType,
            Convert.ToHexStringLower(SHA256.HashData(file)), DateTimeOffset.UtcNow.ToString("O"));
        await Data.Save(db, metadata, owner, file, token);
        context.Response.Headers["X-Report-Id"] = metadata.Id;
        context.Response.Headers["X-Report-Tenant"] = tenant;
        context.Response.Headers["X-Report-Kind"] = kind;
        context.Response.Headers["X-Report-Subject"] = subject;
        context.Response.Headers["X-Report-Month"] = report.Month;
        context.Response.Headers["X-Report-Template-Version"] = metadata.TemplateVersion;
        context.Response.Headers["X-Report-Data-Version"] = metadata.DataVersion;
        context.Response.Headers["X-Report-Sha256"] = metadata.Sha256;
        context.Response.Headers.CacheControl = "private, no-store";
        return Results.File(file, contentType, $"{kind}-{subject}-{report.Month}.{request.Format}");
    }
    catch (BillingError error)
    {
        return Results.Problem(detail: error.Message, statusCode: 422, title: "Abrechnung unvollständig");
    }
    catch (TemplateConfigurationError error)
    {
        // Fehlerhafter Katalogeintrag des eigenen Mandanten: kein Export, kein gespeichertes Ergebnis.
        return Results.Problem(detail: error.Message, statusCode: 500, title: "Vorlagenkatalog fehlerhaft");
    }
}

static async Task<IResult> Previous(ClaimsPrincipal user, ReportDb db, string id,
    bool metadataOnly, CancellationToken token)
{
    if (!Guid.TryParseExact(id, "N", out _)) return Results.NotFound();
    var file = await Data.Find(db, user.FindFirstValue("tenant")!, user.FindFirstValue("sub")!, id, token);
    if (file is null) return Results.NotFound();
    var metadata = JsonSerializer.Deserialize<ReportMetadata>(file.Metadata, JsonSerializerOptions.Web)!;
    if (!Catalog.Allowed(user, metadata.Kind, metadata.Subject)) return Results.Forbid();
    return metadataOnly ? Results.Ok(metadata) : Results.File(file.Payload, metadata.ContentType);
}

static class Catalog
{
    public static readonly string[] Kinds = ["abrechnung", "nutzung"];

    public static object Describe(string kind, string templateRoot) => new
    {
        kind, name = kind == "abrechnung" ? "Leistungsabrechnung" : "Persönliche Nutzungsübersicht",
        required = new[] { "month", kind == "abrechnung" ? "customerId" : "personId", "format", "templateVersion" },
        formats = new[] { "pdf", "xlsx" }, versions = Outputs.Versions(kind, templateRoot), dataVersion = Data.Snapshot
    };

    public static bool Allowed(ClaimsPrincipal user, string kind, string? subject = null)
    {
        var scopes = (user.FindFirstValue("scope") ?? "").Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (kind == "abrechnung") return scopes.Contains("reports.billing");
        return scopes.Contains("reports.usage.all") || (scopes.Contains("reports.usage.self")
            && (subject is null || user.FindFirstValue("sub") == subject));
    }
}
