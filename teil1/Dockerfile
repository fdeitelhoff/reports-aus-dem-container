FROM mcr.microsoft.com/dotnet/sdk:10.0.404-noble@sha256:8c6edfb26c85153f236d26efebd9ad349aec403583f343f201ee67838b23658d AS build
WORKDIR /src
COPY listlabel/ReportService.ListLabel.csproj listlabel/packages.lock.json ./listlabel/
RUN dotnet restore --locked-mode listlabel/ReportService.ListLabel.csproj
COPY Program.cs Billing.cs seed.sql ./
COPY listlabel/ReportPdf.cs ./listlabel/
RUN dotnet publish listlabel/ReportService.ListLabel.csproj -c Release --no-restore -o /publish

FROM mcr.microsoft.com/dotnet/aspnet:10.0.15-noble@sha256:aac50ceef10391e78a899e3d2ccd00bbafa2dcb56ccf4586cbccf00edb84fc21
RUN apt-get update \
    && apt-get install -y --no-install-recommends libfontconfig1 libfreetype6 fonts-dejavu-core fonts-croscore \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY --from=build /publish/ ./
COPY listlabel/Abrechnung.json ./
ENV ASPNETCORE_HTTP_PORTS=8080 LL_LAYOUT=/app/Abrechnung.json
USER $APP_UID
EXPOSE 8080
ENTRYPOINT ["dotnet", "ReportService.ListLabel.dll"]
