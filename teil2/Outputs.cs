using System.Security.Cryptography;
using System.Text.Json;
using combit.Reporting;
using combit.Reporting.DataProviders;
using combit.Reporting.Repository;

public static class Outputs
{
    public static string[] Versions(string kind, string templateRoot) =>
        new TemplateRepository(templateRoot).Versions(kind);

    public static byte[] Render(ReportData report, string format, string templateRoot)
    {
        var target = format switch
        {
            "pdf" => LlExportTarget.Pdf,
            "xlsx" => LlExportTarget.Xlsx,
            _ => throw new ArgumentOutOfRangeException(nameof(format))
        };
        var store = new TemplateRepository(templateRoot);
        var project = store.Project(report.Kind, report.Version);
        // Prüfe die ausgewählte Revision auch dann, wenn die Engine sie noch im Cache hat.
        store.VerifiedContent(project.InternalID);
        // Signet und Absendername stammen aus demselben Katalogeintrag des authentifizierten Mandanten.
        var brand = store.Brand(report.Tenant);
        var rows = report.Lines.Select(row => new Ausgabezeile(row.Id, row.Site,
            row.Service, row.Status, row.Units, row.UnitCents / 100m, row.AmountCents / 100m)).ToList();
        using var engine = new ListLabel
        {
            FileRepository = store,
            LicensingInfo = Environment.GetEnvironmentVariable("LL_LICENSE") ?? string.Empty,
            DataSource = new ObjectDataProvider(rows)
        };
        using var signet = new MemoryStream();
        store.LoadItem(brand.Signet.InternalID, signet, CancellationToken.None);
        engine.Variables.Add("Signet", signet.ToArray(), LlFieldType.Drawing);
        engine.Variables.Add("Briefkopf", brand.SenderName);
        engine.Variables.Add("Bezug", report.Subject);
        engine.Variables.Add("Monat", report.Month);
        engine.Variables.Add("Gesamtbetrag", rows.Sum(row => row.AmountEur));
        engine.Variables.Add("GenutzteMenge", rows.Where(row => row.Status == "gebucht").Sum(row => row.Units));
        using var output = new MemoryStream();
        var export = new ExportConfiguration(target, output, project.InternalID) { ShowResult = false };
        if (target == LlExportTarget.Xlsx)
        {
            export.ExportOptions.Add(LlExportOption.ExportOnlyTableData, "1");
            export.ExportOptions.Add(LlExportOption.XlsIgnoreHeaderFooterLines, "0");
            export.ExportOptions.Add(LlExportOption.XlsConvertNumeric, "3");
        }
        engine.Export(export);
        return output.ToArray();
    }
}

public sealed record Ausgabezeile(string Id, string Site, string Service, string Status,
    long Units, decimal UnitEur, decimal AmountEur);

// Signet und Absendername eines Mandanten aus genau einem Eintrag unter brands.
internal sealed record Mandantenmarke(RepositoryItem Signet, string SenderName);

// Ein Katalogeintrag ist fehlerhaft konfiguriert. Der Dienst antwortet ohne Export.
public sealed class TemplateConfigurationError(string message) : Exception(message);

// Der Dienst registriert ausschließlich mitgelieferte Dateien. Jede Vorlagenrevision hat ihre eigene ID.
internal sealed class TemplateRepository : IRepository
{
    private sealed record Resource(Guid Id, string Path, string Sha256);
    // brands bleibt ein JsonElement, damit ein fehlendes senderName von einem leeren oder null-Wert unterscheidbar ist.
    private sealed record Catalog(Dictionary<string, Dictionary<string, Resource>> Projects,
        Dictionary<string, JsonElement> Brands);
    private sealed record Entry(RepositoryItem Metadata, string File, string Sha256);
    // Entweder ein gültiger Name oder die Begründung, warum der Eintrag dieses Mandanten unbrauchbar ist.
    private sealed record BrandEntry(RepositoryItem Signet, string? SenderName, string? Problem);

    // Kataloge aus V5 kennen senderName noch nicht. Nur für diese beiden IDs gilt der frühere Anzeigename.
    private static readonly string[] LegacyTenants = ["nordlicht", "uferwerk"];
    private const int MaxSenderNameLength = 80;

    private readonly Dictionary<string, Entry> entries = new();
    private readonly Dictionary<string, byte[]> verified = new();
    private readonly Dictionary<(string Kind, string Version), RepositoryItem> projects = new();
    private readonly Dictionary<string, BrandEntry> brands = new();

    public TemplateRepository(string root)
    {
        var directory = Path.GetFullPath(root);
        using var input = File.OpenRead(Path.Combine(directory, "repository.json"));
        var catalog = JsonSerializer.Deserialize<Catalog>(input, JsonSerializerOptions.Web)
            ?? throw new InvalidDataException("Leerer Vorlagenkatalog.");
        foreach (var (kind, revisions) in catalog.Projects)
        {
            foreach (var (revision, resource) in revisions)
            {
                if (!Version.TryParse(revision, out var version) || version.ToString() != revision)
                    throw new InvalidDataException($"Ungültige Vorlagenversion {revision}.");
                var project = Register(resource, $"{kind}/{revision}", RepositoryItemType.ProjectList);
                projects.Add((kind, revision), project);
            }
        }
        foreach (var (tenant, element) in catalog.Brands)
        {
            if (element.ValueKind != JsonValueKind.Object)
                throw new InvalidDataException($"Ungültiger Markeneintrag für {tenant}.");
            var resource = element.Deserialize<Resource>(JsonSerializerOptions.Web)
                ?? throw new InvalidDataException($"Ungültiger Markeneintrag für {tenant}.");
            var signet = Register(resource, tenant, RepositoryItemType.Image);
            var (name, problem) = SenderName(tenant, element);
            brands.Add(tenant, new BrandEntry(signet, name, problem));
        }

        RepositoryItem Register(Resource resource, string name, RepositoryItemType type)
        {
            var id = $"repository://{{{resource.Id:D}}}";
            var file = Path.GetFullPath(resource.Path, directory);
            var relative = Path.GetRelativePath(directory, file);
            if (Path.IsPathRooted(resource.Path) || relative == ".." ||
                relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.Ordinal))
                throw new InvalidDataException($"Datei für {name} liegt außerhalb des Vorlagenverzeichnisses.");
            if (resource.Id == Guid.Empty || resource.Sha256.Length != 64 || !resource.Sha256.All(Uri.IsHexDigit))
                throw new InvalidDataException($"Ungültige ID oder Prüfsumme für {name}.");
            var changed = File.GetLastWriteTimeUtc(file);
            var descriptor = new RepositoryItemDescriptorCrossPlatformObject(type.Value, "", "", changed);
            descriptor.SetUIName(0, name);
            var item = new RepositoryItem(id, descriptor.SerializeToJson(), type.Value, changed);
            entries.Add(id, new Entry(item, file, resource.Sha256));
            return item;
        }
    }

    public string[] Versions(string kind) => projects.Keys.Where(key => key.Kind == kind)
        .Select(key => key.Version).OrderBy(Version.Parse).ToArray();
    public RepositoryItem Project(string kind, string version) => projects[(kind, version)];

    // Liefert Signet und Absender ausschließlich aus dem Eintrag des angefragten Mandanten. Kein Ersatzeintrag.
    public Mandantenmarke Brand(string tenant)
    {
        if (!brands.TryGetValue(tenant, out var brand))
            throw new TemplateConfigurationError($"Vorlagenkatalog: Kein Markeneintrag für Mandant {tenant}.");
        if (brand.Problem is not null)
            throw new TemplateConfigurationError($"Vorlagenkatalog: {brand.Problem}");
        return new Mandantenmarke(brand.Signet, brand.SenderName!);
    }

    private static (string? Name, string? Problem) SenderName(string tenant, JsonElement brand)
    {
        var matches = brand.EnumerateObject()
            .Where(property => property.Name.Equals("senderName", StringComparison.OrdinalIgnoreCase)).ToList();
        if (matches.Count > 1)
            return (null, $"senderName für Mandant {tenant} ist mehrfach angegeben.");
        if (matches.Count == 0)
        {
            // Nur das Fehlen des Feldes aktiviert die Kompatibilität mit V5-Katalogen.
            return LegacyTenants.Contains(tenant)
                ? (char.ToUpperInvariant(tenant[0]) + tenant[1..], null)
                : (null, $"senderName fehlt für Mandant {tenant}.");
        }
        var value = matches[0].Value;
        if (value.ValueKind != JsonValueKind.String)
            return (null, $"senderName für Mandant {tenant} muss eine Zeichenkette sein, nicht {value.ValueKind}.");
        var name = value.GetString()!;
        if (string.IsNullOrWhiteSpace(name))
            return (null, $"senderName für Mandant {tenant} ist leer.");
        if (name != name.Trim())
            return (null, $"senderName für Mandant {tenant} beginnt oder endet mit Leerraum.");
        if (name.Length > MaxSenderNameLength)
            return (null, $"senderName für Mandant {tenant} ist länger als {MaxSenderNameLength} Zeichen.");
        if (name.Any(c => char.IsControl(c) || char.GetUnicodeCategory(c) is
                System.Globalization.UnicodeCategory.Format or System.Globalization.UnicodeCategory.LineSeparator
                or System.Globalization.UnicodeCategory.ParagraphSeparator or System.Globalization.UnicodeCategory.Surrogate
                or System.Globalization.UnicodeCategory.PrivateUse or System.Globalization.UnicodeCategory.OtherNotAssigned))
            return (null, $"senderName für Mandant {tenant} enthält Steuer- oder Formatzeichen.");
        return (name, null);
    }
    public bool ContainsItem(string id) => entries.ContainsKey(id);
    public IEnumerable<RepositoryItem> GetAllItems() => entries.Values.Select(row => row.Metadata);
    public RepositoryItem? GetItem(string id) => entries.TryGetValue(id, out var item) ? item.Metadata : null;

    public void LoadItem(string id, Stream destinationStream, CancellationToken cancelToken)
    {
        cancelToken.ThrowIfCancellationRequested();
        destinationStream.Write(VerifiedContent(id));
    }

    internal byte[] VerifiedContent(string id)
    {
        if (verified.TryGetValue(id, out var cached)) return cached;
        var entry = entries[id];
        var bytes = File.ReadAllBytes(entry.File);
        var actual = Convert.ToHexString(SHA256.HashData(bytes));
        if (!actual.Equals(entry.Sha256, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException($"Inhalt weicht von der freigegebenen Prüfsumme ab: {id}");
        verified.Add(id, bytes);
        return bytes;
    }

    public bool LockItem(string id) => false;
    public void UnlockItem(string id) { }
    public void DeleteItem(string id) => throw new NotSupportedException("Repository ist schreibgeschützt.");
    public void CreateOrUpdateItem(RepositoryItem item, string? importData, Stream? sourceStream) =>
        throw new NotSupportedException("Repository ist schreibgeschützt.");
}
