using System.Net;
using Candela.Accounts.Security;
using Candela.Accounts.Site;
using Candela.Accounts.Tests.Support;
using Microsoft.AspNetCore.Hosting;

namespace Candela.Accounts.Tests;

/// <summary>CSRF, security headers, secure cookies, forwarded headers and rate limits.</summary>
public sealed class SecurityTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Fact]
    public async Task Csrf_endpoint_sets_a_readable_strict_cookie_and_keeps_it()
    {
        using var client = factory.Client();
        var r = await client.GetAsync("/api/csrf");
        Assert.Equal(HttpStatusCode.NoContent, r.Status);
        var cookie = r.SetCookie(CsrfMiddleware.CookieName)!;
        Assert.DoesNotContain("httponly", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("samesite=strict", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("path=/", cookie, StringComparison.OrdinalIgnoreCase);
        var token = client.Cookie(CsrfMiddleware.CookieName);
        Assert.Equal(43, token!.Length);
        await client.GetAsync("/api/csrf");
        Assert.Equal(token, client.Cookie(CsrfMiddleware.CookieName));
    }

    [Theory]
    [InlineData("POST", "/api/auth/register")]
    [InlineData("POST", "/api/auth/login")]
    [InlineData("POST", "/api/auth/logout")]
    [InlineData("POST", "/api/auth/forgot")]
    [InlineData("PATCH", "/api/me")]
    [InlineData("DELETE", "/api/me")]
    [InlineData("POST", "/api/me/plan")]
    [InlineData("POST", "/api/nothing-here")]
    public async Task State_changing_requests_without_the_csrf_header_are_403(string method, string path)
    {
        using var client = factory.Client();
        await client.GetAsync("/api/csrf");
        client.SendCsrf = false;
        var r = await client.SendAsync(new HttpMethod(method), path, new { email = "a@example.com" });
        Assert.Equal(HttpStatusCode.Forbidden, r.Status);
        Assert.Equal("csrf", r.Error);
    }

    [Fact]
    public async Task Csrf_header_must_match_the_cookie()
    {
        using var client = factory.Client();
        await client.GetAsync("/api/csrf");
        client.SendCsrf = false;
        client.Headers["X-CSRF-Token"] = Secrets.NewToken();
        Assert.Equal("csrf", (await client.PostAsync("/api/auth/forgot", new { email = "a@example.com" })).Error);

        // A header without any cookie fails too, even when it is well-formed.
        using var noCookie = factory.Client();
        noCookie.SendCsrf = false;
        noCookie.Headers["X-CSRF-Token"] = Secrets.NewToken();
        Assert.Equal("csrf", (await noCookie.PostAsync("/api/auth/forgot", new { email = "a@example.com" })).Error);

        // Matching header and cookie pass.
        using var good = factory.Client();
        Assert.Equal(HttpStatusCode.Accepted, (await good.PostAsync("/api/auth/forgot", new { email = "a@example.com" })).Status);
    }

    [Fact]
    public async Task Api_responses_carry_strict_headers_and_are_not_cached()
    {
        using var client = factory.Client();
        var r = await client.GetAsync("/api/plans");
        Assert.Equal(SecurityHeadersMiddleware.ApiPolicy, r.Header("Content-Security-Policy"));
        Assert.Equal("nosniff", r.Header("X-Content-Type-Options"));
        Assert.Equal("strict-origin-when-cross-origin", r.Header("Referrer-Policy"));
        Assert.Equal("DENY", r.Header("X-Frame-Options"));
        Assert.Equal("no-store", r.Header("Cache-Control"));
        Assert.Null(r.Header("Strict-Transport-Security")); // plain http
        Assert.Null(r.Header("Server"));
    }

    [Fact]
    public async Task Site_pages_get_a_csp_limited_to_self()
    {
        using var client = factory.Client();
        var r = await client.GetAsync("/");
        var csp = r.Header("Content-Security-Policy")!;
        Assert.Contains("default-src 'self'", csp, StringComparison.Ordinal);
        Assert.Contains("frame-ancestors 'none'", csp, StringComparison.Ordinal);
        Assert.Contains("style-src 'self';", csp, StringComparison.Ordinal);
        Assert.Contains("font-src 'self';", csp, StringComparison.Ordinal);
        Assert.DoesNotContain("unsafe-inline", csp, StringComparison.Ordinal);
        Assert.DoesNotContain("https:", csp, StringComparison.Ordinal);
        Assert.Contains(SiteContentSecurityPolicy.ForHtml($"<script>{AccountsFactory.InlineScript}</script>").Split("script-src ")[1].Split(';')[0], csp, StringComparison.Ordinal);
        Assert.DoesNotContain("unsafe-eval", csp, StringComparison.Ordinal);
        Assert.Equal(1, csp.Split("'sha256-").Length - 1);
        Assert.Equal("nosniff", r.Header("X-Content-Type-Options"));

        var asset = await client.GetAsync("/img/hero.webp");
        Assert.Equal(new SiteContentSecurityPolicy().Base, asset.Header("Content-Security-Policy"));
    }

    [Fact]
    public void Script_hashes_cover_only_inline_scripts()
    {
        var policy = SiteContentSecurityPolicy.ForHtml("""
            <script src="a.js"></script>
            <script>alert(1)</script>
            <SCRIPT type="module">import x from './x.js'</SCRIPT>
            """);
        // SHA-256 of "alert(1)", base64.
        Assert.Contains("'sha256-bhHHL3z2vDgxUt0W3dWQOrprscmda2Y5pLsLg4GF+pI='", policy, StringComparison.Ordinal);
        Assert.Equal(2, policy.Split("'sha256-").Length - 1);
    }

    [Fact]
    public async Task Https_requests_get_hsts_and_secure_cookies()
    {
        using var client = factory.Client(https: true);
        var r = await client.GetAsync("/api/csrf");
        Assert.Equal("max-age=31536000; includeSubDomains", r.Header("Strict-Transport-Security"));
        Assert.Contains("secure", r.SetCookie(CsrfMiddleware.CookieName)!, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task Production_marks_cookies_secure_even_over_http()
    {
        using var prod = new ProductionFactory();
        using var client = prod.Client();
        var r = await client.GetAsync("/api/csrf");
        Assert.Contains("secure", r.SetCookie(CsrfMiddleware.CookieName)!, StringComparison.OrdinalIgnoreCase);
    }

    [Fact]
    public async Task Forwarded_headers_are_used_only_from_trusted_proxies()
    {
        using var own = new AccountsFactory(new()
        {
            ["Accounts:TrustedProxies:0"] = "10.0.0.0/8",
            ["Accounts:AuthRequestsPerMinutePerIp"] = "2",
        });
        // Behind the trusted proxy: the scheme and the client address come from the headers.
        using var proxied = own.Client("10.1.2.3");
        proxied.Headers["X-Forwarded-Proto"] = "https";
        proxied.Headers["X-Forwarded-For"] = "198.51.100.1";
        var r = await proxied.GetAsync("/api/health");
        Assert.NotNull(r.Header("Strict-Transport-Security"));

        // Rate limits apply to the forwarded client address, not to the proxy.
        for (var i = 0; i < 2; i++)
            Assert.Equal(HttpStatusCode.Accepted, (await proxied.PostAsync("/api/auth/forgot", new { email = "x@example.com" })).Status);
        Assert.Equal(HttpStatusCode.TooManyRequests, (await proxied.PostAsync("/api/auth/forgot", new { email = "x@example.com" })).Status);
        proxied.Headers["X-Forwarded-For"] = "198.51.100.2";
        Assert.Equal(HttpStatusCode.Accepted, (await proxied.PostAsync("/api/auth/forgot", new { email = "x@example.com" })).Status);

        // From anywhere else the headers are ignored.
        using var direct = own.Client("203.0.113.99");
        direct.Headers["X-Forwarded-Proto"] = "https";
        Assert.Null((await direct.GetAsync("/api/health")).Header("Strict-Transport-Security"));
    }

    [Fact]
    public void Trusted_proxy_entries_are_parsed()
    {
        Assert.True(AccountsApplication.TryParseNetwork("172.16.0.0/12", out var n));
        Assert.Equal(12, n.PrefixLength);
        Assert.True(AccountsApplication.TryParseNetwork("10.0.0.2", out n));
        Assert.Equal(32, n.PrefixLength);
        Assert.True(AccountsApplication.TryParseNetwork("fd00::/8", out n));
        Assert.False(AccountsApplication.TryParseNetwork("10.0.0.0/33", out _));
        Assert.False(AccountsApplication.TryParseNetwork("proxy.local", out _));
        Assert.False(AccountsApplication.TryParseNetwork("10.0.0.0/8/1", out _));
    }

    [Fact]
    public async Task Auth_endpoints_are_rate_limited_per_ip()
    {
        using var own = new AccountsFactory(new() { ["Accounts:AuthRequestsPerMinutePerIp"] = "3" });
        using var client = own.Client("192.0.2.1");
        for (var i = 0; i < 3; i++)
            Assert.Equal(HttpStatusCode.Unauthorized, (await client.PostAsync("/api/auth/login", new { email = Flows.NewEmail(), password = "x-password-0" })).Status);
        var limited = await client.PostAsync("/api/auth/login", new { email = Flows.NewEmail(), password = "x-password-0" });
        Assert.Equal(HttpStatusCode.TooManyRequests, limited.Status);
        Assert.Equal("rate_limited", limited.Error);
        Assert.Equal(HttpStatusCode.TooManyRequests, (await client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail()))).Status);

        // Another address is not affected, nor are non-auth endpoints.
        using var other = own.Client("192.0.2.2");
        Assert.Equal(HttpStatusCode.Unauthorized, (await other.PostAsync("/api/auth/login", new { email = Flows.NewEmail(), password = "x-password-0" })).Status);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/api/plans")).Status);
    }

    [Fact]
    public async Task Auth_endpoints_are_rate_limited_per_account()
    {
        using var own = new AccountsFactory(new() { ["Accounts:AuthRequestsPer15MinutesPerAccount"] = "2" });
        var email = Flows.NewEmail();
        for (var i = 0; i < 2; i++)
        {
            using var c = own.Client($"192.0.2.{10 + i}");
            Assert.Equal(HttpStatusCode.Unauthorized, (await c.PostAsync("/api/auth/login", new { email, password = "x-password-0" })).Status);
        }
        using var fromElsewhere = own.Client("192.0.2.50");
        var limited = await fromElsewhere.PostAsync("/api/auth/login", new { email, password = "x-password-0" });
        Assert.Equal(HttpStatusCode.TooManyRequests, limited.Status);
        Assert.Equal("rate_limited", limited.Error);

        // Forgot keeps answering 202 but stops sending mail for that address.
        Assert.Equal(HttpStatusCode.Accepted, (await fromElsewhere.PostAsync("/api/auth/forgot", new { email })).Status);
        // A different address is unaffected.
        Assert.Equal(HttpStatusCode.Unauthorized,
            (await fromElsewhere.PostAsync("/api/auth/login", new { email = Flows.NewEmail(), password = "x-password-0" })).Status);
    }

    private sealed class ProductionFactory : IDisposable
    {
        private readonly AccountsFactory _inner = new(new() { ["Accounts:SecureCookies"] = null });

        public ProductionFactory()
        {
            Factory = _inner.WithWebHostBuilder(b => b.UseEnvironment("Production"));
        }

        private Microsoft.AspNetCore.Mvc.Testing.WebApplicationFactory<Program> Factory { get; }

        public ApiClient Client() => new(Factory.CreateClient(new() { HandleCookies = false }), "203.0.113.5");

        public void Dispose()
        {
            Factory.Dispose();
            _inner.Dispose();
        }
    }
}
