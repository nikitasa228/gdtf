using System.Collections.Concurrent;
using System.Net;
using System.Text.RegularExpressions;
using Candela.Accounts.Data;
using Candela.Accounts.Email;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Data.Sqlite;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Time.Testing;

namespace Candela.Accounts.Tests.Support;

/// <summary>
/// Starts the accounts server in memory with its own data folder, a small test site, the repository's
/// website/plans.json, a fake clock and a capturing mail sender. Settings can be overridden per factory.
/// </summary>
public sealed class AccountsFactory : WebApplicationFactory<Program>
{
    /// <summary>The inline script of the test site's index page (its hash must be in the page's CSP).</summary>
    public const string InlineScript = "document.documentElement.dataset.ready='1';";

    private readonly Dictionary<string, string?> _settings;
    private readonly Action<IServiceCollection>? _services;

    public AccountsFactory()
        : this(null, null)
    {
    }

    internal AccountsFactory(Dictionary<string, string?>? settings, Action<IServiceCollection>? services = null)
    {
        Root = Path.Combine(Path.GetTempPath(), "candela-accounts-tests", Guid.NewGuid().ToString("N"));
        DataDirectory = Path.Combine(Root, "data");
        SiteRoot = Path.Combine(Root, "site");
        WriteSite(SiteRoot);
        _settings = new Dictionary<string, string?>
        {
            ["Accounts:DataDirectory"] = DataDirectory,
            ["Accounts:SiteRoot"] = SiteRoot,
            ["Accounts:PlansFile"] = PlansFile,
            ["Accounts:PublicBaseUrl"] = "https://candela.test",
            ["Accounts:PasswordHashIterations"] = "10000",
            ["Accounts:AuthRequestsPerMinutePerIp"] = "100000",
            ["Accounts:AuthRequestsPer15MinutesPerAccount"] = "100000",
        };
        foreach (var (k, v) in settings ?? [])
            _settings[k] = v;
        _services = services;
    }

    /// <summary>Temporary folder of this factory.</summary>
    public string Root { get; }

    /// <summary>The server's data folder.</summary>
    public string DataDirectory { get; }

    /// <summary>The served site folder.</summary>
    public string SiteRoot { get; }

    /// <summary>Emails the server sent.</summary>
    public CapturingEmailSender Mail { get; } = new();

    /// <summary>The server's clock.</summary>
    public FakeTimeProvider Time { get; } = new(DateTimeOffset.UtcNow);

    /// <summary>The settings the server runs with (for the admin CLI tests).</summary>
    public IReadOnlyDictionary<string, string?> Settings => _settings;

    /// <summary>website/plans.json of the repository.</summary>
    public static string PlansFile => Path.Combine(RepositoryRoot, "website", "plans.json");

    /// <summary>The repository root (the folder with Candela.sln).</summary>
    public static string RepositoryRoot
    {
        get
        {
            var dir = new DirectoryInfo(AppContext.BaseDirectory);
            while (dir is not null && !File.Exists(Path.Combine(dir.FullName, "Candela.sln")))
                dir = dir.Parent;
            return dir?.FullName ?? throw new InvalidOperationException("Candela.sln not found above the test binaries.");
        }
    }

    /// <summary>A client with its own cookie jar and IP address.</summary>
    public ApiClient Client(string ip = "203.0.113.10", bool https = false)
    {
        var http = CreateClient(new WebApplicationFactoryClientOptions
        {
            AllowAutoRedirect = false,
            HandleCookies = false,
            BaseAddress = new Uri(https ? "https://localhost" : "http://localhost"),
        });
        return new ApiClient(http, ip);
    }

    /// <summary>Runs code against the database.</summary>
    public async Task<T> DbAsync<T>(Func<AccountsDbContext, Task<T>> action)
    {
        await using var scope = Services.CreateAsyncScope();
        return await action(scope.ServiceProvider.GetRequiredService<AccountsDbContext>());
    }

    protected override void ConfigureWebHost(IWebHostBuilder builder)
    {
        builder.UseEnvironment("Development");
        builder.ConfigureAppConfiguration(c => c.AddInMemoryCollection(_settings));
        builder.ConfigureTestServices(services =>
        {
            services.AddSingleton<IEmailSender>(Mail);
            services.AddSingleton<TimeProvider>(Time);
            services.AddSingleton<IStartupFilter, TestClientIpFilter>();
            _services?.Invoke(services);
        });
    }

    protected override void Dispose(bool disposing)
    {
        base.Dispose(disposing);
        if (!disposing)
            return;
        SqliteConnection.ClearAllPools();
        try
        {
            Directory.Delete(Root, recursive: true);
        }
        catch (IOException)
        {
            // A file still open on some platforms; the temp folder is cleaned by the system.
        }
    }

    private static void WriteSite(string root)
    {
        Directory.CreateDirectory(Path.Combine(root, "pricing"));
        Directory.CreateDirectory(Path.Combine(root, "img"));
        Directory.CreateDirectory(Path.Combine(root, "assets"));
        File.WriteAllText(Path.Combine(root, "index.html"),
            $"<!doctype html><html><head><title>Candela</title><script>{InlineScript}</script>"
            + "<script type=\"module\" src=\"assets/app.0123abcd.js\"></script></head><body>home</body></html>");
        File.WriteAllText(Path.Combine(root, "pricing", "index.html"), "<!doctype html><title>Pricing</title><body>pricing page</body>");
        File.WriteAllText(Path.Combine(root, "about.html"), "<!doctype html><title>About</title><body>about page</body>");
        File.WriteAllText(Path.Combine(root, "404.html"), "<!doctype html><title>Not found</title><body>custom not found</body>");
        File.WriteAllText(Path.Combine(root, "assets", "app.0123abcd.js"), "console.log('hashed');");
        File.WriteAllBytes(Path.Combine(root, "img", "hero.webp"), [0x52, 0x49, 0x46, 0x46]);
        File.WriteAllText(Path.Combine(root, ".secret"), "do not serve");
    }

    // Gives each test client its own address (TestServer has none), set by the X-Test-Client-Ip header.
    private sealed class TestClientIpFilter : IStartupFilter
    {
        public Action<IApplicationBuilder> Configure(Action<IApplicationBuilder> next) => app =>
        {
            app.Use((context, nextMiddleware) =>
            {
                if (IPAddress.TryParse(context.Request.Headers["X-Test-Client-Ip"].ToString(), out var ip))
                    context.Connection.RemoteIpAddress = ip;
                return nextMiddleware(context);
            });
            next(app);
        };
    }
}

/// <summary>Collects emails instead of sending them.</summary>
public sealed partial class CapturingEmailSender : IEmailSender
{
    private readonly ConcurrentQueue<EmailMessage> _messages = new();

    /// <summary>Everything sent so far.</summary>
    public IReadOnlyList<EmailMessage> Messages => [.. _messages];

    public Task SendAsync(EmailMessage message, CancellationToken cancellationToken)
    {
        _messages.Enqueue(message);
        return Task.CompletedTask;
    }

    /// <summary>Waits until <paramref name="count"/> emails of a kind reached an address and returns the last one.</summary>
    public async Task<EmailMessage> WaitForAsync(string to, string kind, int count = 1)
    {
        var deadline = DateTime.UtcNow + TimeSpan.FromSeconds(10);
        while (DateTime.UtcNow < deadline)
        {
            var matching = _messages.Where(m => m.To.Equals(to, StringComparison.OrdinalIgnoreCase) && m.Kind == kind).ToList();
            if (matching.Count >= count)
                return matching[^1];
            await Task.Delay(10);
        }
        throw new TimeoutException($"No '{kind}' email #{count} to {to}; got: {string.Join(", ", _messages.Select(m => $"{m.Kind}→{m.To}"))}");
    }

    /// <summary>Count of emails of a kind to an address.</summary>
    public int Count(string to, string kind) =>
        _messages.Count(m => m.To.Equals(to, StringComparison.OrdinalIgnoreCase) && m.Kind == kind);

    /// <summary>The token in the link of a message.</summary>
    public static string TokenOf(EmailMessage message)
    {
        var m = TokenLink().Match(message.Body);
        return m.Success ? Uri.UnescapeDataString(m.Groups[1].Value) : throw new InvalidOperationException("No token link in the email.");
    }

    [GeneratedRegex(@"#token=([A-Za-z0-9_%\-]+)")]
    private static partial Regex TokenLink();
}
