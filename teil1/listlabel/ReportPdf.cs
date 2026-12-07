using System.Globalization;
using combit.Reporting;
using combit.Reporting.DataProviders;
using combit.Reporting.Dom;

public static class ReportPdf
{
    private static byte[] layout = [];

    public static void Initialize()
    {
        var inputFile = Environment.GetEnvironmentVariable("LL_LAYOUT");
        layout = string.IsNullOrWhiteSpace(inputFile) ? BuildLayout() : File.ReadAllBytes(inputFile);

        // Die optionale Ausgabe legt eine neue Datei für Versionskontrolle und Wiederverwendung an.
        var outputFile = Environment.GetEnvironmentVariable("LL_LAYOUT_EXPORT");
        if (!string.IsNullOrWhiteSpace(outputFile))
        {
            using var output = new FileStream(outputFile, FileMode.CreateNew, FileAccess.Write);
            output.Write(layout);
        }
    }

    private static byte[] BuildLayout()
    {
        using var engine = new ListLabel();
        using var stream = new MemoryStream();
        using var project = engine.OpenProject(stream, LlProject.List)
            ?? throw new InvalidOperationException("Die Layoutvorlage konnte nicht angelegt werden.");

        project.Settings.DefaultFont.FaceName = "DejaVu Sans";
        var title = project.Objects.AddNewText();
        title.Position.Set(15_000, 12_000, 180_000, 12_000);
        var paragraph = title.Paragraphs.AddNew();
        paragraph.Font.Default = "False";
        paragraph.Font.FaceName = "\"DejaVu Sans\"";
        paragraph.Font.Size = "18";
        paragraph.Font.Bold = "True";
        paragraph.Contents = "\"Monatsabrechnung\"";

        var container = project.Objects.AddNewReportContainer();
        container.Position.Set(15_000, 28_000, 180_000, 245_000);
        var table = container.SubItems.AddNewTable();
        table.TableId = nameof(Abrechnungszeile);

        var groupHeader = new TableLineGroupHeader(table.Lines.GroupHeader);
        groupHeader.GroupBy = "Abrechnungszeile.Standort";
        groupHeader.PageBreakOptions.BreakBefore = "Abrechnungszeile.Seitenwechsel";
        Cell(groupHeader, 180_000, "Abrechnungszeile.Kopf");

        var header = new TableLineHeader(table.Lines.Header);
        var detail = new TableLineData(table.Lines.Data);
        Column(header, detail, 23_000, "Buchung", "Kennung");
        Column(header, detail, 38_000, "Leistung", "Leistung");
        Column(header, detail, 29_000, "Status", "Status");
        Column(header, detail, 20_000, "Menge", "Menge");
        Column(header, detail, 35_000, "Einzelpreis", "Einzelpreis");
        Column(header, detail, 35_000, "Betrag", "Betrag");

        var groupFooter = new TableLineGroupFooter(table.Lines.GroupFooter);
        groupFooter.GroupBy = "Abrechnungszeile.Standort";
        Cell(groupFooter, 180_000, "Abrechnungszeile.Zwischensumme");

        var footer = new TableLineFooter(table.Lines.Footer);
        footer.Condition = "LastFooterThisTable()";
        Cell(footer, 180_000, "Abrechnungszeile.Gesamt");
        project.Save();
        return stream.ToArray();
    }

    private static void Column(TableLineHeader header, TableLineData data, int width,
        string caption, string property)
    {
        Cell(header, width, $"\"{caption}\"");
        Cell(data, width, $"Abrechnungszeile.{property}");
    }

    private static void Cell(TableLineBase line, int width, string expression)
    {
        var field = new TableFieldText(line.Fields);
        field.Width = width.ToString(CultureInfo.InvariantCulture);
        field.Contents = expression;
    }

    public static byte[] Render(Report report)
    {
        var rows = new List<Abrechnungszeile>();
        var newPage = false;
        foreach (var group in report.Sites)
        {
            foreach (var line in group.Lines)
            {
                rows.Add(new Abrechnungszeile(
                    group.Site, newPage,
                    $"{report.Customer} / {report.Contract} / {report.Month}  |  Standort {group.Site}",
                    line.Id, line.Service, line.Status,
                    line.Units.ToString(CultureInfo.InvariantCulture), Euro(line.UnitCents),
                    Euro(line.AmountCents), $"Zwischensumme {group.Site}: {Euro(group.SubtotalCents)}",
                    $"Gesamt: {Euro(report.TotalCents)}"));
            }
            newPage = true;
        }

        using var engine = new ListLabel
        {
            DataSource = new ObjectDataProvider(rows),
            LicensingInfo = Environment.GetEnvironmentVariable("LL_LICENSE")
                ?? string.Empty
        };
        using var pdf = new MemoryStream();
        using var project = new MemoryStream(layout, writable: false);
        var export = new ExportConfiguration(LlExportTarget.Pdf, pdf, project);
        export.ShowResult = false;
        engine.Export(export);
        return pdf.ToArray();
    }

    private static string Euro(long cents) =>
        (cents / 100m).ToString("F2", CultureInfo.GetCultureInfo("de-DE")) + " EUR";
}

public sealed record Abrechnungszeile(
    string Standort, bool Seitenwechsel, string Kopf, string Kennung, string Leistung,
    string Status, string Menge, string Einzelpreis, string Betrag,
    string Zwischensumme, string Gesamt);
