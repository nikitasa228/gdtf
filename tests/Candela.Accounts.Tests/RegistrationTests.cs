using System.Diagnostics;
using System.Net;
using Candela.Accounts.Email;
using Candela.Accounts.Tests.Support;
using Microsoft.EntityFrameworkCore;

namespace Candela.Accounts.Tests;

/// <summary>Registration, verification and resending.</summary>
public sealed class RegistrationTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Fact]
    public async Task Register_sends_a_verification_link_in_the_users_language()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        var r = await client.PostAsync("/api/auth/register", Flows.Registration(email, lang: "ru"));
        Assert.Equal(HttpStatusCode.Accepted, r.Status);
        Assert.Equal("verification_sent", r.Json!["status"]!.GetValue<string>());

        var mail = await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Verify);
        Assert.Contains("подтвердите", mail.Subject, StringComparison.Ordinal);
        Assert.Contains("https://candela.test/account/verify/#token=", mail.Body, StringComparison.Ordinal);
        var token = CapturingEmailSender.TokenOf(mail);
        Assert.Equal(43, token.Length);

        // Only the hash of the token is stored, and the account is not verified yet.
        var (stored, verified) = await factory.DbAsync(async db =>
        {
            var u = await db.Users.Include(x => x.Tokens).SingleAsync(x => x.NormalizedEmail == email);
            return (u.Tokens.Single().TokenHash, u.EmailVerifiedAt is not null);
        });
        Assert.NotEqual(token, stored);
        Assert.Equal(Security.Secrets.Hash(token), stored);
        Assert.False(verified);
    }

    [Fact]
    public async Task Email_is_normalised_and_english_is_the_default_language()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail("Mixed.Case");
        var r = await client.PostAsync("/api/auth/register",
            new { email = "  " + email.ToUpperInvariant() + " ", password = Flows.Password, name = "  Ada   Lovelace ", acceptTerms = true });
        Assert.Equal(HttpStatusCode.Accepted, r.Status);
        var mail = await factory.Mail.WaitForAsync(email.ToUpperInvariant(), EmailTemplates.Kinds.Verify);
        Assert.StartsWith("Candela: confirm", mail.Subject, StringComparison.Ordinal);
        Assert.DoesNotContain("Ada", mail.Body, StringComparison.Ordinal); // unconfirmed address: no name in the email
        var name = await factory.DbAsync(db => db.Users.Where(u => u.NormalizedEmail == email.ToLowerInvariant()).Select(u => u.Name).SingleAsync());
        Assert.Equal("Ada Lovelace", name);
    }

    [Theory]
    [InlineData("not-an-email", "invalid_email")]
    [InlineData("a@b", "invalid_email")]
    [InlineData("two@@example.com", "invalid_email")]
    [InlineData("with space@example.com", "invalid_email")]
    [InlineData("<script>@example.com", "invalid_email")]
    public async Task Register_rejects_bad_addresses(string email, string code)
    {
        using var client = factory.Client();
        var r = await client.PostAsync("/api/auth/register", Flows.Registration(email));
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal(code, r.Error);
    }

    [Theory]
    [InlineData("short")]
    [InlineData("123456789")]
    [InlineData("1234567890")]
    [InlineData("qwertyuiop")]
    [InlineData("Password123")]
    public async Task Register_rejects_weak_passwords(string password)
    {
        using var client = factory.Client();
        var r = await client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail(), password));
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal("weak_password", r.Error);
        Assert.False(string.IsNullOrEmpty(r.Json!["message"]!.GetValue<string>()));
    }

    [Fact]
    public async Task Register_rejects_the_email_as_password()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        var r = await client.PostAsync("/api/auth/register", Flows.Registration(email, email.ToUpperInvariant()));
        Assert.Equal("weak_password", r.Error);
    }

    [Fact]
    public async Task Register_requires_name_and_terms_and_a_known_plan()
    {
        using var client = factory.Client();
        var noName = await client.PostAsync("/api/auth/register",
            new { email = Flows.NewEmail(), password = Flows.Password, name = "   ", lang = "en", acceptTerms = true });
        Assert.Equal(HttpStatusCode.BadRequest, noName.Status);
        Assert.Equal("name_required", noName.Error);

        var noTerms = await client.PostAsync("/api/auth/register",
            new { email = Flows.NewEmail(), password = Flows.Password, name = "A", lang = "en", acceptTerms = false });
        Assert.Equal("terms_required", noTerms.Error);

        var missingTerms = await client.PostAsync("/api/auth/register",
            new { email = Flows.NewEmail(), password = Flows.Password, name = "A", lang = "en" });
        Assert.Equal("terms_required", missingTerms.Error);

        var plan = await client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail(), plan: "enterprise"));
        Assert.Equal("invalid_plan", plan.Error);

        var billing = await client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail(), plan: "pro", billing: "weekly"));
        Assert.Equal("invalid_request", billing.Error);

        var lang = await client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail(), lang: "de"));
        Assert.Equal("invalid_request", lang.Error);

        var longName = await client.PostAsync("/api/auth/register",
            new { email = Flows.NewEmail(), password = Flows.Password, name = new string('x', 101), acceptTerms = true });
        Assert.Equal("invalid_request", longName.Error);
    }

    [Theory]
    [InlineData("")]
    [InlineData("{")]
    [InlineData("[1,2]")]
    [InlineData("null")]
    [InlineData("""{"email": 5}""")]
    [InlineData("""{"acceptTerms": "yes"}""")]
    public async Task Malformed_bodies_are_400_invalid_request(string body)
    {
        using var client = factory.Client();
        var r = await client.SendRawAsync(HttpMethod.Post, "/api/auth/register", body);
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal("invalid_request", r.Error);
    }

    [Fact]
    public async Task Oversized_bodies_are_413()
    {
        using var client = factory.Client();
        var r = await client.PostAsync("/api/auth/register",
            new { email = Flows.NewEmail(), password = Flows.Password, name = new string('x', 20_000), acceptTerms = true });
        Assert.Equal(HttpStatusCode.RequestEntityTooLarge, r.Status);
        Assert.Equal("payload_too_large", r.Error);
    }

    [Fact]
    public async Task Registering_an_existing_address_answers_the_same_and_emails_the_owner()
    {
        var email = Flows.NewEmail();
        using var owner = await Flows.SignedInAsync(factory, email);

        using var other = factory.Client("198.51.100.7");
        var fresh = await other.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail()));
        var again = await other.PostAsync("/api/auth/register", Flows.Registration(email, "another-password-77"));
        Assert.Equal(fresh.Status, again.Status);
        Assert.Equal(fresh.Text, again.Text);
        Assert.Equal(HttpStatusCode.Accepted, again.Status);

        var notice = await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.AlreadyRegistered);
        Assert.Contains("/account/signin/", notice.Body, StringComparison.Ordinal);
        Assert.Contains("/account/forgot/", notice.Body, StringComparison.Ordinal);
        Assert.DoesNotContain("#token=", notice.Body, StringComparison.Ordinal);

        // The password did not change.
        var login = await factory.Client().PostAsync("/api/auth/login", new { email, password = "another-password-77" });
        Assert.Equal(HttpStatusCode.Unauthorized, login.Status);
    }

    [Fact]
    public async Task Registering_an_unverified_address_again_sends_a_new_link_and_retires_the_old_one()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        var first = await Flows.RegisterAsync(factory, client, email);
        var second = await Flows.RegisterAsync(factory, client, email);
        Assert.NotEqual(first, second);
        Assert.Equal("invalid_token", (await client.PostAsync("/api/auth/verify", new { token = first })).Error);
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/verify", new { token = second })).Status);
    }

    [Fact]
    public async Task Existing_and_new_addresses_take_similar_time()
    {
        // Real hashing cost, so that a missing hash on one path would show.
        using var timed = new AccountsFactory(new() { ["Accounts:PasswordHashIterations"] = "210000" });
        var existing = Flows.NewEmail();
        using (var c = timed.Client())
            await Flows.RegisterAsync(timed, c, existing);

        using var client = timed.Client("198.51.100.20");
        await client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail())); // warm-up
        var known = new List<double>();
        var unknown = new List<double>();
        for (var i = 0; i < 6; i++)
        {
            known.Add(await TimeAsync(() => client.PostAsync("/api/auth/register", Flows.Registration(existing))));
            unknown.Add(await TimeAsync(() => client.PostAsync("/api/auth/register", Flows.Registration(Flows.NewEmail()))));
        }
        AssertSimilar(known, unknown);

        var forgotKnown = new List<double>();
        var forgotUnknown = new List<double>();
        for (var i = 0; i < 6; i++)
        {
            forgotKnown.Add(await TimeAsync(() => client.PostAsync("/api/auth/forgot", new { email = existing })));
            forgotUnknown.Add(await TimeAsync(() => client.PostAsync("/api/auth/forgot", new { email = Flows.NewEmail() })));
        }
        AssertSimilar(forgotKnown, forgotUnknown);

        var loginKnown = new List<double>();
        var loginUnknown = new List<double>();
        for (var i = 0; i < 4; i++)
        {
            loginKnown.Add(await TimeAsync(() => client.PostAsync("/api/auth/login", new { email = existing, password = "wrong-password-" + i })));
            loginUnknown.Add(await TimeAsync(() => client.PostAsync("/api/auth/login", new { email = Flows.NewEmail(), password = "wrong-password-x" })));
        }
        AssertSimilar(loginKnown, loginUnknown);

        static async Task<double> TimeAsync(Func<Task<ApiResponse>> call)
        {
            var sw = Stopwatch.StartNew();
            var r = await call();
            Assert.True(r.Status is HttpStatusCode.Accepted or HttpStatusCode.Unauthorized, r.Text);
            return sw.Elapsed.TotalMilliseconds;
        }

        static void AssertSimilar(List<double> a, List<double> b)
        {
            var ma = a.Order().ElementAt(a.Count / 2);
            var mb = b.Order().ElementAt(b.Count / 2);
            // Generous bounds for a busy machine; a skipped password hash makes one side several times faster.
            Assert.True(Math.Abs(ma - mb) < Math.Max(ma, mb) * 0.5 + 25, $"medians {ma:0.0} ms vs {mb:0.0} ms");
        }
    }

    [Fact]
    public async Task Verify_works_once()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        var token = await Flows.RegisterAsync(factory, client, email);
        var ok = await client.PostAsync("/api/auth/verify", new { token });
        Assert.Equal(HttpStatusCode.OK, ok.Status);
        Assert.Equal("verified", ok.Json!["status"]!.GetValue<string>());
        var again = await client.PostAsync("/api/auth/verify", new { token });
        Assert.Equal(HttpStatusCode.BadRequest, again.Status);
        Assert.Equal("invalid_token", again.Error);
    }

    [Theory]
    [InlineData(null)]
    [InlineData("")]
    [InlineData("abc")]
    [InlineData("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")]
    [InlineData("!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!")]
    public async Task Verify_rejects_unknown_tokens(string? token)
    {
        using var client = factory.Client();
        var r = await client.PostAsync("/api/auth/verify", new { token });
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal("invalid_token", r.Error);
    }

    [Fact]
    public async Task Verification_links_expire_after_48_hours()
    {
        using var own = new AccountsFactory();
        using var client = own.Client();
        var token = await Flows.RegisterAsync(own, client, Flows.NewEmail());
        own.Time.Advance(TimeSpan.FromHours(48) + TimeSpan.FromSeconds(1));
        var r = await client.PostAsync("/api/auth/verify", new { token });
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal("expired_token", r.Error);
    }

    [Fact]
    public async Task Verification_links_work_until_48_hours()
    {
        using var own = new AccountsFactory();
        using var client = own.Client();
        var token = await Flows.RegisterAsync(own, client, Flows.NewEmail());
        own.Time.Advance(TimeSpan.FromHours(47.9));
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/verify", new { token })).Status);
    }

    [Fact]
    public async Task A_reset_token_does_not_verify_and_a_verify_token_does_not_reset()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        var verifyToken = await Flows.RegisterAsync(factory, client, email);
        await client.PostAsync("/api/auth/forgot", new { email });
        var reset = CapturingEmailSender.TokenOf(await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset));
        Assert.Equal("invalid_token", (await client.PostAsync("/api/auth/verify", new { token = reset })).Error);
        Assert.Equal("invalid_token", (await client.PostAsync("/api/auth/reset", new { token = verifyToken, password = "brand-new-pass-99" })).Error);
    }

    [Fact]
    public async Task Resend_always_answers_202_and_only_mails_unverified_accounts()
    {
        using var client = factory.Client();
        var unverified = Flows.NewEmail();
        var oldToken = await Flows.RegisterAsync(factory, client, unverified);
        var verified = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(factory, verified);

        foreach (var email in new[] { unverified, verified, Flows.NewEmail(), "garbage" })
        {
            var r = await client.PostAsync("/api/auth/resend", new { email });
            Assert.Equal(HttpStatusCode.Accepted, r.Status);
        }
        var mail = await factory.Mail.WaitForAsync(unverified, EmailTemplates.Kinds.Verify, 2);
        Assert.Equal(1, factory.Mail.Count(verified, EmailTemplates.Kinds.Verify));
        Assert.Equal("invalid_token", (await client.PostAsync("/api/auth/verify", new { token = oldToken })).Error);
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/verify", new { token = CapturingEmailSender.TokenOf(mail) })).Status);
    }

    [Fact]
    public async Task Registering_with_a_paid_plan_joins_its_waiting_list_and_stays_free()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        var token = await Flows.RegisterAsync(factory, client, email, plan: "pro", billing: "yearly");
        await client.PostAsync("/api/auth/verify", new { token });
        var login = await client.PostAsync("/api/auth/login", new { email, password = Flows.Password });
        var user = login.Json!["user"]!;
        Assert.Equal("free", user["plan"]!["id"]!.GetValue<string>());
        Assert.Null(user["plan"]!["billing"]);
        var entry = Assert.Single(user["waitlist"]!.AsArray());
        Assert.Equal("pro", entry!["plan"]!.GetValue<string>());
        Assert.Equal("yearly", entry["billing"]!.GetValue<string>());
    }
}
