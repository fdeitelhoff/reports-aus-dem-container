public sealed record ReportData(string Tenant, string Kind, string Month, string Subject,
    string Version, List<ReportLine> Lines);
public sealed record ReportLine(string Id, string Site, string Service, string Status,
    string Person, long Units, long UnitCents, long AmountCents);
public sealed record RenderRequest(string? Month, string? Format, string? TemplateVersion,
    string? CustomerId, string? PersonId);
public sealed record ReportMetadata(string Id, string Tenant, string Kind, string Month,
    string Subject, string TemplateVersion, string DataVersion, string Format,
    string ContentType, string Sha256, string CreatedUtc);
public sealed class BillingError(string message) : Exception(message);

public sealed record TemplateDirectory(string Path);
