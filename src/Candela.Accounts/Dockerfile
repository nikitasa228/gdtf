# Candela website + accounts server. Build from the repository root:
#   docker build -f src/Candela.Accounts/Dockerfile --build-arg SITE_URL=https://candela.example -t candela-accounts .
# (deploy/accounts/docker-compose.yml does this.) Only the files listed in Dockerfile.dockerignore are sent.

# 1. The static site: website/build.py → /site
FROM python:3.12-slim AS site
ARG SITE_URL=""
WORKDIR /repo
RUN pip install --no-cache-dir "Pillow==11.0.0"
COPY Directory.Build.props ./
COPY _specs/fixtures_index.json _specs/
COPY docs/images docs/images
COPY website website
RUN if [ -n "$SITE_URL" ]; then BASE="--base-url $SITE_URL/"; else BASE=""; fi \
 && python3 website/build.py --api --out /site $BASE \
 && python3 website/check.py --dist /site

# 2. The server: dotnet publish → /out
FROM mcr.microsoft.com/dotnet/sdk:8.0 AS build
WORKDIR /src
COPY Directory.Build.props Directory.Packages.props ./
COPY src/Candela.Accounts/Candela.Accounts.csproj src/Candela.Accounts/
RUN dotnet restore src/Candela.Accounts/Candela.Accounts.csproj
COPY src/Candela.Accounts src/Candela.Accounts
RUN dotnet publish src/Candela.Accounts/Candela.Accounts.csproj -c Release -o /out --no-restore /p:UseAppHost=true

# 3. Runtime: ASP.NET Core only, non-root, data on a volume.
FROM mcr.microsoft.com/dotnet/aspnet:8.0 AS runtime
WORKDIR /app
COPY --from=build /out ./
COPY --from=site /site ./site
COPY website/plans.json ./plans.json
RUN ln -s /app/candela-accounts /usr/local/bin/candela-accounts \
 && mkdir -p /data && chown "$APP_UID" /data
ENV ASPNETCORE_ENVIRONMENT=Production \
    ASPNETCORE_HTTP_PORTS=8080 \
    Accounts__BaseDirectory=/app \
    Accounts__SiteRoot=/app/site \
    Accounts__PlansFile=/app/plans.json \
    Accounts__DataDirectory=/data \
    DOTNET_NOLOGO=1
USER $APP_UID
VOLUME /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 CMD ["candela-accounts", "healthcheck"]
ENTRYPOINT ["candela-accounts"]
