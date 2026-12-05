using System.Net;
using System.Reflection;
using System.Threading.RateLimiting;
using Candela.Accounts.Api;
using Candela.Accounts.Data;
using Candela.Accounts.Email;
using Candela.Accounts.Plans;
using Candela.Accounts.Security;
using Candela.Accounts.Site;
using Microsoft.AspNetCore.HttpOverrides;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace Candela.Accounts;

/// <summary>Builds the accounts server: services, the middleware pipeline and the endpoints.</summary>
public static class AccountsApplication
{
    /// <summary>The server version (the Candela version from Directory.Build.props).</summary>
    public static string Version { get; } =
        (typeof(AccountsApplication).Assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion ?? "0.0.0")
        .Split('+')[0];

    /// <summary>Creates the configured web application.</summary>
    public static WebApplication Build(string[] args)
    {
        var builder = WebApplication.CreateBuilder(args);
        AddServices(builder.Services, builder.Configuration);
        builder.WebHost.ConfigureKestrel((context, kestrel) =>
        {
            var max = context.Configuration.GetValue($"{AccountsOptions.Section}:{nameof(AccountsOptions.MaxRequestBodyBytes)}", 16 * 1024);
            kestrel.Limits.MaxRequestBodySize = Math.Max(64 * 1024, max);
            kestrel.Limits.MaxRequestHeadersTotalSize = 32 * 1024;
            kestrel.AddServerHeader = false;
        });
        var app = builder.Build();
        Configure(app);
        return app;
    }

    /// <summary>Registers the server's services.</summary>
    public static void AddServices(IServiceCollection services, IConfiguration configuration)
    {
        services.AddOptions<AccountsOptions>()
            .Bind(configuration.GetSection(AccountsOptions.Section))
            .Validate(o => Uri.TryCreate(o.PublicBaseUrl, UriKind.Absolute, out var u) && (u.Scheme == "http" || u.Scheme == "https"),
                "Accounts:PublicBaseUrl must be an absolute http(s) URL.")
            .Validate(o => o.DatabaseProvider.Equals("sqlite", StringComparison.OrdinalIgnoreCase),
                "Accounts:DatabaseProvider must be 'sqlite'.")
            .Validate(o => o.MaxRequestBodyBytes is >= 1024 and <= 1024 * 1024, "Accounts:MaxRequestBodyBytes must be 1 KiB … 1 MiB.")
            .ValidateOnStart();

        services.TryAddSingletonTimeProvider();
        services.AddDbContext<AccountsDbContext>((sp, db) =>
        {
            var o = sp.GetRequiredService<IOptions<AccountsOptions>>().Value;
            var env = sp.GetRequiredService<IHostEnvironment>();
            var connection = configuration.GetConnectionString("Accounts");
            if (string.IsNullOrWhiteSpace(connection))
            {
                var file = Path.Combine(o.ResolvePath(o.DataDirectory, env.ContentRootPath), "accounts.db");
                connection = $"Data Source={file};Pooling=True";
            }
            db.UseSqlite(connection);
        });

        services.AddSingleton(sp =>
        {
            var o = sp.GetRequiredService<IOptions<AccountsOptions>>().Value;
            var env = sp.GetRequiredService<IHostEnvironment>();
            return PlanCatalog.Load(o.ResolvePath(o.PlansFile, env.ContentRootPath));
        });
        services.AddSingleton<PasswordService>();
        services.AddSingleton<AccountThrottle>();
        services.AddSingleton<SiteContentSecurityPolicy>();
        services.AddSingleton<EmailTemplates>();
        services.AddSingleton<EmailQueue>();
        services.AddSingleton<IEmailSender>(sp =>
        {
            var o = sp.GetRequiredService<IOptions<AccountsOptions>>().Value.Email;
            var mode = string.IsNullOrWhiteSpace(o.Mode) ? (string.IsNullOrWhiteSpace(o.SmtpHost) ? "outbox" : "smtp") : o.Mode.Trim().ToLowerInvariant();
            if (mode == "smtp")
            {
                if (string.IsNullOrWhiteSpace(o.SmtpHost))
                    throw new InvalidOperationException("Accounts:Email:Mode is 'smtp' but Accounts:Email:SmtpHost is empty.");
                return ActivatorUtilities.CreateInstance<SmtpEmailSender>(sp);
            }
            if (mode != "outbox")
                throw new InvalidOperationException($"Accounts:Email:Mode must be 'smtp' or 'outbox', not '{o.Mode}'.");
            var env = sp.GetRequiredService<IHostEnvironment>();
            if (!env.IsDevelopment())
                sp.GetRequiredService<ILogger<OutboxEmailSender>>().LogWarning(
                    "No SMTP server is configured: emails go to the outbox folder and nobody receives them. Set Accounts:Email:SmtpHost.");
            return ActivatorUtilities.CreateInstance<OutboxEmailSender>(sp);
        });
        services.AddScoped<SessionManager>();
        services.AddScoped<TokenIssuer>();

        // Order matters: the database exists before anything else runs.
        services.AddHostedService<DatabaseInitializer>();
        services.AddHostedService<EmailDispatcher>();
        services.AddSingleton<CleanupService>();
        services.AddHostedService(sp => sp.GetRequiredService<CleanupService>());
        services.AddHostedService<PlanCatalogCheck>();

        services.ConfigureHttpJsonOptions(json => json.SerializerOptions.PropertyNamingPolicy = System.Text.Json.JsonNamingPolicy.CamelCase);
        services.AddRateLimiter(limiter =>
        {
            limiter.RejectionStatusCode = StatusCodes.Status429TooManyRequests;
            limiter.OnRejected = async (rejected, cancellationToken) =>
            {
                if (rejected.Lease.TryGetMetadata(MetadataName.RetryAfter, out var retry))
                    rejected.HttpContext.Response.Headers.RetryAfter = ((int)Math.Ceiling(retry.TotalSeconds)).ToString(System.Globalization.CultureInfo.InvariantCulture);
                await ApiKit.Error(StatusCodes.Status429TooManyRequests, "rate_limited", "Too many requests; try again later.")
                    .ExecuteAsync(rejected.HttpContext);
            };
            limiter.AddPolicy(AuthEndpoints.RateLimitPolicy, context =>
            {
                var permits = context.RequestServices.GetRequiredService<IOptions<AccountsOptions>>().Value.AuthRequestsPerMinutePerIp;
                var ip = RateLimitKey(context.Connection.RemoteIpAddress);
                return RateLimitPartition.GetFixedWindowLimiter(ip, _ => new FixedWindowRateLimiterOptions
                {
                    PermitLimit = Math.Max(1, permits),
                    Window = TimeSpan.FromMinutes(1),
                    QueueLimit = 0,
                    AutoReplenishment = true,
                });
            });
        });

        services.AddOptions<ForwardedHeadersOptions>().Configure<IOptions<AccountsOptions>>((forwarded, accounts) =>
        {
            forwarded.ForwardedHeaders = ForwardedHeaders.XForwardedFor | ForwardedHeaders.XForwardedProto;
            forwarded.ForwardLimit = 1;
            forwarded.KnownNetworks.Clear();
            forwarded.KnownProxies.Clear();
            foreach (var entry in accounts.Value.TrustedProxies)
            {
                if (TryParseNetwork(entry, out var network))
                    forwarded.KnownNetworks.Add(network);
                else
                    throw new InvalidOperationException($"Accounts:TrustedProxies: '{entry}' is not an IP address or a CIDR network.");
            }
        });
    }

    /// <summary>Builds the middleware pipeline and maps the endpoints.</summary>
    public static void Configure(WebApplication app)
    {
        app.UseForwardedHeaders();
        app.UseMiddleware<SecurityHeadersMiddleware>();
        app.UseStaticSite();
        app.UseRouting();
        app.UseMiddleware<CsrfMiddleware>();
        app.UseRateLimiter();

        app.MapGet("/api/csrf", CsrfMiddleware.Issue);
        app.MapGet("/api/health", async (AccountsDbContext db, CancellationToken ct) =>
            await db.Database.CanConnectAsync(ct)
                ? Results.Ok(new { status = "ok", version = Version })
                : Results.Json(new { status = "unavailable", version = Version }, statusCode: StatusCodes.Status503ServiceUnavailable));
        app.MapGet("/api/plans", (PlanCatalog plans) => Results.Text(plans.Json, "application/json; charset=utf-8"));
        app.MapAuthEndpoints();
        app.MapMeEndpoints();
        app.Map("/api/{**rest}", () => ApiKit.Error(StatusCodes.Status404NotFound, "not_found", "No such API endpoint."));
    }

    /// <summary>
    /// The per-IP rate-limit partition of a client: an IPv4 address as it is, an IPv6 address by its /64 network
    /// (one subscriber usually holds a whole /64, so single addresses would give an attacker endless fresh limits).
    /// </summary>
    public static string RateLimitKey(IPAddress? address)
    {
        if (address is null)
            return "unknown";
        if (address.IsIPv4MappedToIPv6)
            address = address.MapToIPv4();
        if (address.AddressFamily != System.Net.Sockets.AddressFamily.InterNetworkV6)
            return address.ToString();
        var bytes = address.GetAddressBytes();
        Array.Clear(bytes, 8, 8);
        return new IPAddress(bytes) + "/64";
    }

    /// <summary>Parses <c>10.0.0.2</c> or <c>172.16.0.0/12</c> (IPv4 or IPv6).</summary>
    public static bool TryParseNetwork(string text, out Microsoft.AspNetCore.HttpOverrides.IPNetwork network)
    {
        network = default!;
        var parts = text.Trim().Split('/');
        if (parts.Length > 2 || !IPAddress.TryParse(parts[0], out var address))
            return false;
        var maxPrefix = address.AddressFamily == System.Net.Sockets.AddressFamily.InterNetworkV6 ? 128 : 32;
        var prefix = maxPrefix;
        if (parts.Length == 2 && (!int.TryParse(parts[1], System.Globalization.NumberStyles.None, System.Globalization.CultureInfo.InvariantCulture, out prefix)
            || prefix < 0 || prefix > maxPrefix))
            return false;
        network = new Microsoft.AspNetCore.HttpOverrides.IPNetwork(address, prefix);
        return true;
    }

    private static void TryAddSingletonTimeProvider(this IServiceCollection services)
    {
        if (!services.Any(d => d.ServiceType == typeof(TimeProvider)))
            services.AddSingleton(TimeProvider.System);
    }
}

/// <summary>Loads plans.json when the server starts, so that a broken file stops the start with a clear message.</summary>
internal sealed class PlanCatalogCheck(PlanCatalog plans, ILogger<PlanCatalogCheck> logger) : IHostedService
{
    public Task StartAsync(CancellationToken cancellationToken)
    {
        logger.LogInformation("Plans: {Plans} ({Currency}); payments {Payments}.",
            string.Join(", ", plans.Plans.Select(p => p.Id)), plans.Currency, plans.PaymentsEnabled ? "enabled" : "not open yet (waiting list)");
        return Task.CompletedTask;
    }

    public Task StopAsync(CancellationToken cancellationToken) => Task.CompletedTask;
}
