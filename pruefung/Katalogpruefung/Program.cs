// Isolierte Prüfung des Zweigs "senderName fehlt für einen dritten Mandanten" im echten, kompilierten
// TemplateRepository aus teil2. Über HTTP ist ein dritter Mandant nicht erreichbar, weil die
// Autorisierungsrichtlinie nur nordlicht und uferwerk zulässt. Diese Prüfung ändert daran nichts.
//
// Aufruf (vom Projektstamm, nach "python3 serie.py build teil2"):
//   dotnet run --project pruefung/Katalogpruefung -c Release -- \
//       teil2/bin/Release/net10.0/Reporting.Teil2.dll teil2/vorlagen
// Exitcode 0 = alle Prüfungen bestanden, 1 = mindestens eine fehlgeschlagen, 2 = Aufruffehler.
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;

if (args.Length != 2)
{
    Console.Error.WriteLine("Aufruf: Katalogpruefung <Pfad zu Reporting.Teil2.dll> <Pfad zu teil2/vorlagen>");
    return 2;
}
var assemblyPath = Path.GetFullPath(args[0]);
var templates = Path.GetFullPath(args[1]);
// LoadFrom löst die Abhängigkeiten (combit, SkiaSharp) aus dem Verzeichnis der geladenen Assembly auf.
var service = Assembly.LoadFrom(assemblyPath);
var repositoryType = service.GetType("TemplateRepository", throwOnError: true)!;
var errorType = service.GetType("TemplateConfigurationError", throwOnError: true)!;
var brandMethod = repositoryType.GetMethod("Brand", BindingFlags.Public | BindingFlags.Instance)
    ?? throw new MissingMethodException("TemplateRepository.Brand");
Console.WriteLine($"Assembly: {Path.GetFileName(assemblyPath)} {service.GetName().Version}, " +
                  $"Laufzeit {Environment.Version}, SHA-256 {Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(assemblyPath)))}");

var results = new List<(string Name, bool Ok, string Detail)>();
void Record(string name, bool ok, string detail)
{
    results.Add((name, ok, detail));
    Console.WriteLine($"{(ok ? "OK    " : "FEHLER")} {name}: {detail}");
}

// Eindeutige, nicht leere GUID; gültiger relativer Pfad innerhalb des Vorlagenordners; passende Prüfsumme.
var thirdId = Guid.NewGuid();
const string third = "drittmandant";

string Fixture(string label, bool legacyWithoutField, string? thirdSenderName)
{
    var dir = Directory.CreateTempSubdirectory($"katalogpruefung-{label}-").FullName;
    foreach (var source in Directory.EnumerateFiles(templates, "*", SearchOption.AllDirectories))
    {
        var target = Path.Combine(dir, Path.GetRelativePath(templates, source));
        Directory.CreateDirectory(Path.GetDirectoryName(target)!);
        File.Copy(source, target);
    }
    var signetPath = Path.Combine(dir, "signets", $"{third}.png");
    File.Copy(Path.Combine(dir, "signets", "nordlicht.png"), signetPath);
    var catalogPath = Path.Combine(dir, "repository.json");
    var catalog = JsonNode.Parse(File.ReadAllText(catalogPath))!.AsObject();
    var brands = catalog["brands"]!.AsObject();
    if (legacyWithoutField)
        foreach (var tenant in new[] { "nordlicht", "uferwerk" })
            brands[tenant]!.AsObject().Remove("senderName");
    var entry = new JsonObject
    {
        ["id"] = thirdId.ToString("D"),
        ["path"] = $"signets/{third}.png",
        ["sha256"] = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(signetPath)))
    };
    if (thirdSenderName is not null) entry["senderName"] = thirdSenderName;
    brands[third] = entry;
    File.WriteAllText(catalogPath, catalog.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
    return dir;
}

object NewRepository(string dir) =>
    Activator.CreateInstance(repositoryType, BindingFlags.Public | BindingFlags.Instance, null, [dir], null)!;

// Ruft Brand wirklich auf und packt Reflection-Ausnahmen aus.
(object? Mark, Exception? Error) CallBrand(object repository, string tenant)
{
    try { return (brandMethod.Invoke(repository, [tenant]), null); }
    catch (TargetInvocationException error) { return (null, error.InnerException); }
}

string? SenderName(object? mark) => mark?.GetType().GetProperty("SenderName")?.GetValue(mark) as string;
string? SignetId(object? mark)
{
    var signet = mark?.GetType().GetProperty("Signet")?.GetValue(mark);
    return signet?.GetType().GetProperty("InternalID")?.GetValue(signet) as string;
}

var created = new List<string>();
try
{
    // Fall A: V5-Katalog ohne senderName bei nordlicht/uferwerk plus dritter Mandant ohne senderName.
    var legacyDir = Fixture("ohne-feld", legacyWithoutField: true, thirdSenderName: null);
    created.Add(legacyDir);
    var legacyCatalog = JsonNode.Parse(File.ReadAllText(Path.Combine(legacyDir, "repository.json")))!["brands"]!.AsObject();
    Record("Fixture A: senderName fehlt bei allen drei Marken",
        legacyCatalog.All(b => b.Value!.AsObject().ContainsKey("senderName") == false) && legacyCatalog.Count == 3,
        string.Join(", ", legacyCatalog.Select(b => b.Key)));
    object legacy;
    try
    {
        legacy = NewRepository(legacyDir);
        Record("Fixture A: Konstruktor akzeptiert den Katalog (Prüfung erst bei Brand)", true, "kein Fehler beim Laden");
    }
    catch (TargetInvocationException error)
    {
        Record("Fixture A: Konstruktor akzeptiert den Katalog (Prüfung erst bei Brand)", false, error.InnerException?.Message ?? error.Message);
        throw;
    }

    var (missingMark, missingError) = CallBrand(legacy, third);
    Record("Dritter Mandant ohne senderName: Brand wirft TemplateConfigurationError",
        missingMark is null && missingError is not null && missingError.GetType() == errorType,
        missingError is null ? "keine Ausnahme" : $"{missingError.GetType().Name}: {missingError.Message}");
    Record("Fehlermeldung nennt fehlendes senderName und den Mandanten",
        missingError?.Message.Contains("senderName fehlt", StringComparison.Ordinal) == true
        && missingError.Message.Contains(third, StringComparison.Ordinal),
        missingError?.Message ?? "-");

    foreach (var (tenant, expected) in new[] { ("nordlicht", "Nordlicht"), ("uferwerk", "Uferwerk") })
    {
        var (mark, error) = CallBrand(legacy, tenant);
        Record($"V5-Kompatibilität {tenant} ohne senderName", error is null && SenderName(mark) == expected,
            error?.Message ?? $"SenderName={SenderName(mark)}, Signet={SignetId(mark)}");
    }

    // Fall B: dritter Mandant mit ausdrücklichem, gültigem Namen.
    var explicitDir = Fixture("mit-name", legacyWithoutField: false, thirdSenderName: "Drittwerk");
    created.Add(explicitDir);
    var explicitRepository = NewRepository(explicitDir);
    var (thirdMark, thirdError) = CallBrand(explicitRepository, third);
    Record("Dritter Mandant mit senderName \"Drittwerk\"",
        thirdError is null && SenderName(thirdMark) == "Drittwerk",
        thirdError?.Message ?? $"SenderName={SenderName(thirdMark)}");
    Record("Signet des dritten Mandanten aus demselben Eintrag",
        SignetId(thirdMark) == $"repository://{{{thirdId:D}}}", SignetId(thirdMark) ?? "-");
    foreach (var (tenant, expected) in new[] { ("nordlicht", "Nordlicht"), ("uferwerk", "Uferwerk") })
    {
        var (mark, error) = CallBrand(explicitRepository, tenant);
        Record($"Standardkatalog {tenant} mit senderName", error is null && SenderName(mark) == expected,
            error?.Message ?? $"SenderName={SenderName(mark)}");
    }

    // Kein Ersatzeintrag für unbekannte Mandanten.
    var (unknownMark, unknownError) = CallBrand(explicitRepository, "unbekannt");
    Record("Unbekannter Mandant: TemplateConfigurationError ohne Rückgriff",
        unknownMark is null && unknownError?.GetType() == errorType
        && unknownError.Message.Contains("unbekannt", StringComparison.Ordinal),
        unknownError?.Message ?? "keine Ausnahme");
}
catch (Exception error) when (error is not OutOfMemoryException)
{
    Record("Unerwarteter Abbruch", false, $"{error.GetType().Name}: {error.Message}");
}
finally
{
    foreach (var dir in created) Directory.Delete(dir, recursive: true);
}

var failed = results.Count(r => !r.Ok);
Console.WriteLine($"{results.Count - failed}/{results.Count} Prüfungen OK");
return failed == 0 ? 0 : 1;
