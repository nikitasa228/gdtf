using System.Net;
using Candela.Accounts.Email;
using Candela.Accounts.Tests.Support;

namespace Candela.Accounts.Tests;

/// <summary>Attacks found in the security review; each test failed before its fix.</summary>
public sealed class ReviewRegressionTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Fact]
    public async Task Pre_registering_someone_elses_address_does_not_let_the_attacker_in()
    {
        // The attacker registers the victim's address first (unverified, attacker's password)…
        var victim = Flows.NewEmail("victim");
        using var attacker = factory.Client("198.51.100.66");
        var a = await attacker.PostAsync("/api/auth/register",
            new { email = victim, password = "attacker-chosen-secret-1", name = "Attacker", lang = "en", acceptTerms = true });
        Assert.Equal(HttpStatusCode.Accepted, a.Status);
        await factory.Mail.WaitForAsync(victim, EmailTemplates.Kinds.Verify);

        // …then the victim signs up with their own password and follows the newest link.
        using var client = factory.Client();
        var token = await Flows.RegisterAsync(factory, client, victim, "victims-own-password-77");
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/verify", new { token })).Status);

        var asAttacker = await attacker.PostAsync("/api/auth/login", new { email = victim, password = "attacker-chosen-secret-1" });
        Assert.Equal(HttpStatusCode.Unauthorized, asAttacker.Status);
        var asVictim = await client.PostAsync("/api/auth/login", new { email = victim, password = "victims-own-password-77" });
        Assert.Equal(HttpStatusCode.OK, asVictim.Status);
        Assert.Equal("Test User", asVictim.Json!["user"]!["name"]!.GetValue<string>());
    }

    [Fact]
    public async Task Emails_to_unconfirmed_addresses_do_not_carry_text_typed_by_the_sender()
    {
        var victim = Flows.NewEmail("phish");
        const string bait = "Your account is blocked, pay at https://evil.example now";
        using var attacker = factory.Client("198.51.100.67");
        var r = await attacker.PostAsync("/api/auth/register",
            new { email = victim, password = "attacker-chosen-secret-2", name = bait, lang = "en", acceptTerms = true });
        Assert.Equal(HttpStatusCode.Accepted, r.Status);
        var verify = await factory.Mail.WaitForAsync(victim, EmailTemplates.Kinds.Verify);
        Assert.DoesNotContain("evil.example", verify.Body, StringComparison.Ordinal);

        Assert.Equal(HttpStatusCode.Accepted, (await attacker.PostAsync("/api/auth/forgot", new { email = victim })).Status);
        var reset = await factory.Mail.WaitForAsync(victim, EmailTemplates.Kinds.Reset);
        Assert.DoesNotContain("evil.example", reset.Body, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Ipv6_clients_of_one_network_share_the_per_ip_limit()
    {
        using var own = new AccountsFactory(new() { ["Accounts:AuthRequestsPerMinutePerIp"] = "3" });
        var statuses = new List<HttpStatusCode>();
        for (var i = 1; i <= 5; i++)
        {
            // Every request from a different address of the same /64.
            using var client = own.Client($"2001:db8:1:2::{i:x}");
            statuses.Add((await client.PostAsync("/api/auth/forgot", new { email = Flows.NewEmail() })).Status);
        }
        Assert.Equal(HttpStatusCode.TooManyRequests, statuses[^1]);

        using var other = own.Client("2001:db8:1:3::1");
        Assert.Equal(HttpStatusCode.Accepted, (await other.PostAsync("/api/auth/forgot", new { email = Flows.NewEmail() })).Status);
    }

    [Fact]
    public async Task One_address_cannot_be_flooded_with_emails()
    {
        using var own = new AccountsFactory(new() { ["Accounts:EmailsPerHourPerAddress"] = "3" });
        using var client = own.Client();
        var email = Flows.NewEmail("flood");
        await Flows.SignedInAsync(own, email);
        for (var i = 0; i < 8; i++)
        {
            // Different source addresses, so only the per-address email limit can stop it.
            client.Ip = $"198.51.100.{100 + i}";
            Assert.Equal(HttpStatusCode.Accepted, (await client.PostAsync("/api/auth/forgot", new { email })).Status);
        }
        await own.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset, 2);
        await Task.Delay(300);
        Assert.Equal(2, own.Mail.Count(email, EmailTemplates.Kinds.Reset)); // 3 per hour, the verification was the first
    }

    [Fact]
    public async Task Double_slash_paths_do_not_skip_the_csrf_check()
    {
        var email = Flows.NewEmail();
        using var signedIn = await Flows.SignedInAsync(factory, email);
        signedIn.SendCsrf = false;
        foreach (var path in new[] { "//api/me/plan", "/API/me/plan", "/api//me/plan", "/api/me/plan/" })
        {
            var r = await signedIn.PostAsync(path, new { plan = "pro", billing = "yearly" });
            Assert.NotEqual(HttpStatusCode.OK, r.Status);
        }
    }

    [Fact]
    public async Task A_password_change_invalidates_reset_links_asked_for_earlier()
    {
        var email = Flows.NewEmail();
        using var client = await Flows.SignedInAsync(factory, email);
        Assert.Equal(HttpStatusCode.Accepted, (await client.PostAsync("/api/auth/forgot", new { email })).Status);
        var token = CapturingEmailSender.TokenOf(await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset));

        var change = await client.PostAsync("/api/me/password", new { current = Flows.Password, password = "fresh-password-after-scare" });
        Assert.Equal(HttpStatusCode.NoContent, change.Status);

        var reset = await factory.Client().PostAsync("/api/auth/reset", new { token, password = "the-old-link-strikes-back" });
        Assert.Equal(HttpStatusCode.BadRequest, reset.Status);
        Assert.Equal("invalid_token", reset.Error);
    }

    [Fact]
    public void Delivery_failures_are_logged_without_the_servers_reply()
    {
        var e = new MailKit.Net.Smtp.SmtpCommandException(MailKit.Net.Smtp.SmtpErrorCode.RecipientNotAccepted,
            MailKit.Net.Smtp.SmtpStatusCode.MailboxUnavailable, "<victim@example.com>: Recipient address rejected");
        var text = EmailDispatcher.Describe(e);
        Assert.DoesNotContain("victim", text, StringComparison.Ordinal);
        Assert.Contains("550", text, StringComparison.Ordinal);
    }

    [Fact]
    public async Task A_lookalike_spelling_cannot_take_the_key_of_another_address()
    {
        // "\u212A" is the Kelvin sign, which lower-cases to the ASCII "k": both spellings would share one account.
        var real = $"ken-{Guid.NewGuid():N}@example.com";
        var lookalike = "\u212A" + real[1..];
        using var attacker = factory.Client("198.51.100.68");
        var r = await attacker.PostAsync("/api/auth/register", Flows.Registration(lookalike));
        Assert.Equal(HttpStatusCode.BadRequest, r.Status);
        Assert.Equal("invalid_email", r.Error);

        // Non-ASCII addresses that are their own key stay allowed.
        using var client = factory.Client();
        Assert.Equal(HttpStatusCode.Accepted, (await client.PostAsync("/api/auth/register", Flows.Registration($"анна-{Guid.NewGuid():N}@example.com"))).Status);
    }
}
