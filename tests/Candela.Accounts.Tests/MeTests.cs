using System.Net;
using Candela.Accounts.Email;
using Candela.Accounts.Plans;
using Candela.Accounts.Security;
using Candela.Accounts.Tests.Support;
using Microsoft.AspNetCore.Http;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;

namespace Candela.Accounts.Tests;

/// <summary>The signed-in user's endpoints: profile, password, plan, export and deletion.</summary>
public sealed class MeTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Theory]
    [InlineData("GET", "/api/me")]
    [InlineData("PATCH", "/api/me")]
    [InlineData("POST", "/api/me/password")]
    [InlineData("POST", "/api/me/plan")]
    [InlineData("DELETE", "/api/me")]
    [InlineData("GET", "/api/me/export")]
    public async Task Every_me_endpoint_needs_a_session(string method, string path)
    {
        using var client = factory.Client();
        var r = await client.SendAsync(new HttpMethod(method), path, method == "GET" ? null : new { });
        Assert.Equal(HttpStatusCode.Unauthorized, r.Status);
        Assert.Equal("unauthenticated", r.Error);
    }

    [Fact]
    public async Task Patch_updates_name_and_language()
    {
        using var client = await Flows.SignedInAsync(factory, Flows.NewEmail());
        var r = await client.PatchAsync("/api/me", new { name = "  Новое  Имя ", lang = "ru" });
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Equal("Новое Имя", r.Json!["user"]!["name"]!.GetValue<string>());
        Assert.Equal("ru", r.Json["user"]!["lang"]!.GetValue<string>());

        var onlyLang = await client.PatchAsync("/api/me", new { lang = "en" });
        Assert.Equal("Новое Имя", onlyLang.Json!["user"]!["name"]!.GetValue<string>());
        Assert.Equal("en", onlyLang.Json["user"]!["lang"]!.GetValue<string>());

        Assert.Equal("name_required", (await client.PatchAsync("/api/me", new { name = " " })).Error);
        Assert.Equal("invalid_request", (await client.PatchAsync("/api/me", new { lang = "fr" })).Error);
        Assert.Equal("invalid_request", (await client.PatchAsync("/api/me", new { name = "bad\u0000name" })).Error);
    }

    [Fact]
    public async Task Change_password_checks_the_current_one_and_signs_out_other_browsers()
    {
        var email = Flows.NewEmail();
        using var client = await Flows.SignedInAsync(factory, email);
        using var other = await Flows.LoginAsync(factory, email);
        var before = client.Cookie(SessionManager.CookieName);

        var weak = await client.PostAsync("/api/me/password", new { current = Flows.Password, password = "123456" });
        Assert.Equal(HttpStatusCode.BadRequest, weak.Status);
        Assert.Equal("weak_password", weak.Error);

        var wrong = await client.PostAsync("/api/me/password", new { current = "not-my-password", password = "brand-new-pass-77" });
        Assert.Equal(HttpStatusCode.Unauthorized, wrong.Status);
        Assert.Equal("invalid_credentials", wrong.Error);

        var ok = await client.PostAsync("/api/me/password", new { current = Flows.Password, password = "brand-new-pass-77" });
        Assert.Equal(HttpStatusCode.NoContent, ok.Status);
        Assert.NotEqual(before, client.Cookie(SessionManager.CookieName));
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/api/me")).Status);
        Assert.Equal(HttpStatusCode.Unauthorized, (await other.GetAsync("/api/me")).Status);

        using var stale = factory.Client();
        stale.SetCookie(SessionManager.CookieName, before);
        Assert.Equal(HttpStatusCode.Unauthorized, (await stale.GetAsync("/api/me")).Status);

        await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.PasswordChanged);
        Assert.Equal(HttpStatusCode.OK, (await factory.Client().PostAsync("/api/auth/login", new { email, password = "brand-new-pass-77" })).Status);
    }

    [Fact]
    public async Task Choosing_free_switches_and_choosing_a_paid_plan_joins_the_waiting_list()
    {
        using var client = await Flows.SignedInAsync(factory, Flows.NewEmail());
        var pro = await client.PostAsync("/api/me/plan", new { plan = "pro", billing = "monthly" });
        Assert.Equal(HttpStatusCode.OK, pro.Status);
        var user = pro.Json!["user"]!;
        Assert.Equal("free", user["plan"]!["id"]!.GetValue<string>());
        var entry = Assert.Single(user["waitlist"]!.AsArray())!;
        Assert.Equal("pro", entry["plan"]!.GetValue<string>());
        Assert.Equal("monthly", entry["billing"]!.GetValue<string>());
        Assert.Matches(@"Z$", entry["createdAt"]!.GetValue<string>());

        // Choosing it again with another period updates the entry instead of adding one.
        var yearly = await client.PostAsync("/api/me/plan", new { plan = "pro", billing = "yearly" });
        entry = Assert.Single(yearly.Json!["user"]!["waitlist"]!.AsArray())!;
        Assert.Equal("yearly", entry["billing"]!.GetValue<string>());

        var studio = await client.PostAsync("/api/me/plan", new { plan = "studio" });
        Assert.Equal(2, studio.Json!["user"]!["waitlist"]!.AsArray().Count);
        Assert.Equal("monthly", studio.Json["user"]!["waitlist"]![1]!["billing"]!.GetValue<string>());

        var free = await client.PostAsync("/api/me/plan", new { plan = "free", billing = "yearly" });
        Assert.Equal("free", free.Json!["user"]!["plan"]!["id"]!.GetValue<string>());
        Assert.Null(free.Json["user"]!["plan"]!["billing"]);

        Assert.Equal("invalid_plan", (await client.PostAsync("/api/me/plan", new { plan = "gold", billing = "monthly" })).Error);
        Assert.Equal("invalid_plan", (await client.PostAsync("/api/me/plan", new { billing = "monthly" })).Error);
        Assert.Equal("invalid_request", (await client.PostAsync("/api/me/plan", new { plan = "pro", billing = "daily" })).Error);

        var me = await client.GetAsync("/api/me");
        Assert.Equal(2, me.Json!["user"]!["waitlist"]!.AsArray().Count);
    }

    [Fact]
    public async Task With_payments_enabled_and_a_provider_a_paid_plan_starts_a_checkout()
    {
        var plans = Path.Combine(Path.GetTempPath(), $"plans-{Guid.NewGuid():N}.json");
        File.WriteAllText(plans, File.ReadAllText(AccountsFactory.PlansFile).Replace("\"paymentsEnabled\": false", "\"paymentsEnabled\": true", StringComparison.Ordinal));
        try
        {
            using var own = new AccountsFactory(new() { ["Accounts:PlansFile"] = plans },
                services => services.AddSingleton<IPaymentProvider, FakeProvider>());
            using var client = await Flows.SignedInAsync(own, Flows.NewEmail());
            var r = await client.PostAsync("/api/me/plan", new { plan = "studio", billing = "yearly" });
            Assert.Equal(HttpStatusCode.OK, r.Status);
            Assert.Equal("https://pay.example/checkout/studio/yearly", r.Json!["checkoutUrl"]!.GetValue<string>());
            Assert.Empty(r.Json["user"]!["waitlist"]!.AsArray());
            Assert.Equal("free", r.Json["user"]!["plan"]!["id"]!.GetValue<string>());
        }
        finally
        {
            File.Delete(plans);
        }
    }

    [Fact]
    public async Task Export_holds_everything_about_the_user_and_no_secrets()
    {
        var email = Flows.NewEmail();
        using var client = await Flows.SignedInAsync(factory, email);
        await client.PostAsync("/api/me/plan", new { plan = "studio", billing = "yearly" });
        var r = await client.GetAsync("/api/me/export");
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Equal("application/json", r.Http.Content.Headers.ContentType?.MediaType);
        Assert.Contains("attachment", r.Header("Content-Disposition"), StringComparison.Ordinal);

        var json = r.Json!;
        Assert.Equal(email, json["user"]!["email"]!.GetValue<string>());
        Assert.Equal("studio", json["waitlist"]![0]!["plan"]!.GetValue<string>());
        Assert.True(json["sessions"]!.AsArray().Count >= 1);
        Assert.Contains(json["sessions"]!.AsArray(), s => s!["current"]!.GetValue<bool>());
        Assert.Contains(json["emailLinks"]!.AsArray(), t => t!["purpose"]!.GetValue<string>() == "verify");
        Assert.Contains(json["securityLog"]!.AsArray(), a => a!["event"]!.GetValue<string>() == "login");

        var (hash, sessionHashes) = await factory.DbAsync(async db =>
        {
            var u = await db.Users.Include(x => x.Sessions).SingleAsync(x => x.NormalizedEmail == email);
            return (u.PasswordHash, u.Sessions.Select(s => s.IdHash).ToList());
        });
        Assert.DoesNotContain(hash, r.Text, StringComparison.Ordinal);
        Assert.DoesNotContain(client.Cookie(SessionManager.CookieName)!, r.Text, StringComparison.Ordinal);
        Assert.All(sessionHashes, h => Assert.DoesNotContain(h, r.Text, StringComparison.Ordinal));
    }

    [Fact]
    public async Task Delete_needs_the_password_and_removes_everything()
    {
        var email = Flows.NewEmail();
        using var client = await Flows.SignedInAsync(factory, email);
        using var other = await Flows.LoginAsync(factory, email);
        await client.PostAsync("/api/me/plan", new { plan = "pro", billing = "monthly" });
        var id = (await client.GetAsync("/api/me")).Json!["user"]!["id"]!.GetValue<string>();

        Assert.Equal(HttpStatusCode.Unauthorized, (await client.DeleteAsync("/api/me", new { password = "wrong-password" })).Status);
        Assert.Equal("invalid_request", (await client.DeleteAsync("/api/me", null)).Error);

        var r = await client.DeleteAsync("/api/me", new { password = Flows.Password });
        Assert.Equal(HttpStatusCode.NoContent, r.Status);
        Assert.Null(client.Cookie(SessionManager.CookieName));
        Assert.Equal(HttpStatusCode.Unauthorized, (await other.GetAsync("/api/me")).Status);
        Assert.Equal(HttpStatusCode.Unauthorized, (await factory.Client().PostAsync("/api/auth/login", new { email, password = Flows.Password })).Status);

        var left = await factory.DbAsync(async db => new[]
        {
            await db.Users.CountAsync(u => u.Id == id),
            await db.Sessions.CountAsync(s => s.UserId == id),
            await db.EmailTokens.CountAsync(t => t.UserId == id),
            await db.Waitlist.CountAsync(w => w.UserId == id),
            await db.AuditLog.CountAsync(a => a.UserId == id),
        });
        Assert.All(left, n => Assert.Equal(0, n));
        await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.AccountDeleted);

        // The address can register again.
        using var again = factory.Client();
        await Flows.RegisterAsync(factory, again, email);
    }

    private sealed class FakeProvider : IPaymentProvider
    {
        public string Name => "fake";

        public Task<Uri> BeginCheckoutAsync(string userId, string email, string planId, string billing, CancellationToken cancellationToken) =>
            Task.FromResult(new Uri($"https://pay.example/checkout/{planId}/{billing}"));

        public Task<PlanChange?> HandleWebhookAsync(HttpRequest request, CancellationToken cancellationToken) =>
            Task.FromResult<PlanChange?>(null);
    }
}
