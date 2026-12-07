using System.Globalization;
using MigraDoc.DocumentObjectModel;
using MigraDoc.DocumentObjectModel.IO;
using MigraDoc.DocumentObjectModel.Tables;
using MigraDoc.Rendering;
using PdfSharp.Fonts;

public sealed class DejaVuFonts : IFontResolver
{
    public FontResolverInfo ResolveTypeface(string familyName, bool bold, bool italic)
        => new(bold ? "DejaVuSans-Bold" : "DejaVuSans");

    public byte[] GetFont(string faceName) => File.ReadAllBytes(
        $"/usr/share/fonts/truetype/dejavu/{faceName}.ttf");
}

public static class ReportPdf
{
    public static void Initialize() => GlobalFontSettings.FontResolver = new DejaVuFonts();

    static readonly CultureInfo German = CultureInfo.GetCultureInfo("de-DE");
    static string Money(long cents) => (cents / 100m).ToString("F2", German);

    public static byte[] Render(Report report)
    {
        var layout = Path.Combine(AppContext.BaseDirectory, "Abrechnung.mdddl");
        var document = DdlReader.DocumentFromFile(layout);
        document.Info.Title = $"Leistungsabrechnung {report.Customer} {report.Month}";
        var section = document.LastSection;
        var sites = report.Sites.ToList();
        for (var index = 0; index < sites.Count; index++)
        {
            var site = sites[index];
            if (index > 0) section.AddPageBreak();
            section.AddParagraph("Leistungsabrechnung", StyleNames.Heading1);
            section.AddParagraph($"Kunde {report.Customer}  |  Vertrag {report.Contract}  |  Monat {report.Month}");
            section.AddParagraph($"Standort {site.Site}", StyleNames.Heading2);
            var table = section.AddTable();
            foreach (var width in new[] { 2.1, 3.1, 2.6, 1.5, 3.5, 3.6 })
                table.AddColumn(Unit.FromCentimeter(width));
            var heading = AddRow(table, "Buchung", "Leistung", "Status", "Menge",
                "Einzelpreis EUR", "Betrag EUR");
            heading.HeadingFormat = true;
            heading.Format.Font.Bold = true;
            heading.Shading.Color = Colors.LightGray;
            foreach (var line in site.Lines)
                AddRow(table, line.Id, line.Service, line.Status,
                    line.Units.ToString(German), Money(line.UnitCents), Money(line.AmountCents));
            section.AddParagraph($"Zwischensumme {site.Site}: {Money(site.SubtotalCents)} EUR",
                StyleNames.Heading2);
        }
        section.AddParagraph($"Gesamtbetrag: {Money(report.TotalCents)} EUR",
            StyleNames.Heading2);
        var renderer = new PdfDocumentRenderer { Document = document };
        renderer.RenderDocument();
        using var output = new MemoryStream();
        renderer.PdfDocument.Save(output);
        return output.ToArray();
    }

    static Row AddRow(Table table, params string[] values)
    {
        var row = table.AddRow();
        row.TopPadding = Unit.FromPoint(4);
        row.BottomPadding = Unit.FromPoint(4);
        for (var index = 0; index < values.Length; index++)
        {
            var paragraph = row.Cells[index].AddParagraph(values[index]);
            if (index >= 3) paragraph.Format.Alignment = ParagraphAlignment.Right;
        }
        return row;
    }
}
