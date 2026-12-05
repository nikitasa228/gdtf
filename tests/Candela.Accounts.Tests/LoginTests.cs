using System.Net;
using Candela.Accounts.Email;
using Candela.Accounts.Security;
using Candela.Accounts.Tests.Support;
using Microsoft.EntityFrameworkCore;

namespace Candela.Accounts.Tests;

/// <summary>Sign-in, sessions, lockout and password reset.</summary>
public sealed class LoginTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Fact]
    public async Task Login_returns_the_user_and_sets_a_session_cookie()
    {
        var email = Flows.NewEmail();
        using var client = factory.Client();
        var token = await Flows.RegisterAsync(factory, client, email, lang: "ru");
        await client.PostAsync("/api/auth/verify", new { token });
        var r = await client.PostAsync("/api/auth/login", new { email, password = Flows.Password });
        Assert.Equal(HttpStatusCode.OK, r.Status);

        var user = r.Json!["user"]!;
        Assert.Matches("^[0-9a-f]{32}$", user["id"]!.GetValue<string>());
        Assert.Equal(email, user["email"]!.GetValue<string>());
        Assert.Equal("Test User", user["name"]!.GetValue<string>());
        Assert.Equal("ru", user["lang"]!.GetValue<string>());
        Assert.True(user["emailVerified"]!.GetValue<bool>());
        Assert.Matches(@"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", user["createdAt"]!.GetValue<string>());
        Assert.Equal("free", user["plan"]!["id"]!.GetValue<string>());
        Assert.True(user["plan"]!.AsObject().ContainsKey("billing"));
        Assert.Empty(user["waitlist"]!.AsArray());

        var cookie = r.SetCookie(SessionManager.CookieName)!;
        Assert.Contains("httponly", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("samesite=lax", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.Contains("path=/", cookie, StringComparison.OrdinalIgnoreCase);
        Assert.DoesNotContain("expires=", cookie, StringComparison.OrdinalIgnoreCase); // no "remember me": a browser session
        Assert.DoesNotContain("secure", cookie, StringComparison.OrdinalIgnoreCase); // Development over http

        var me = await client.GetAsync("/api/me");
        Assert.Equal(HttpStatusCode.OK, me.Status);
        Assert.Equal(email, me.Json!["user"]!["email"]!.GetValue<string>());

        // The database holds only the hash of the session id.
        var sid = client.Cookie(SessionManager.CookieName)!;
        Assert.True(await factory.DbAsync(db => db.Sessions.AnyAsync(s => s.IdHash == Secrets.Hash(sid))));
        Assert.False(await factory.DbAsync(db => db.Sessions.AnyAsync(s => s.IdHash == sid)));
    }

    [Fact]
    public async Task Remember_me_makes_a_persistent_cookie_for_30_days()
    {
        var email = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(factory, email);
        using var client = factory.Client();
        var r = await client.PostAsync("/api/auth/login", new { email, password = Flows.Password, remember = true });
        var cookie = r.SetCookie(SessionManager.CookieName)!;
        var expires = DateTimeOffset.Parse(cookie.Split(';').Single(p => p.Trim().StartsWith("expires=", StringComparison.OrdinalIgnoreCase)).Trim()[8..],
            System.Globalization.CultureInfo.InvariantCulture);
        Assert.InRange((expires - factory.Time.GetUtcNow()).TotalDays, 29.9, 30.1);
    }

    [Fact]
    public async Task Wrong_password_and_unknown_address_get_the_same_answer()
    {
        var email = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(factory, email);
        using var client = factory.Client();
        var wrong = await client.PostAsync("/api/auth/login", new { email, password = "not-the-password" });
        var unknown = await client.PostAsync("/api/auth/login", new { email = Flows.NewEmail(), password = "not-the-password" });
        var garbage = await client.PostAsync("/api/auth/login", new { email = "garbage", password = "x" });
        foreach (var r in new[] { wrong, unknown, garbage })
        {
            Assert.Equal(HttpStatusCode.Unauthorized, r.Status);
            Assert.Equal("invalid_credentials", r.Error);
        }
        Assert.Equal(wrong.Text, unknown.Text);
        Assert.Null(wrong.SetCookie(SessionManager.CookieName));
    }

    [Fact]
    public async Task Unverified_accounts_cannot_sign_in_but_only_the_right_password_says_so()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        await Flows.RegisterAsync(factory, client, email);
        var right = await client.PostAsync("/api/auth/login", new { email, password = Flows.Password });
        Assert.Equal(HttpStatusCode.Forbidden, right.Status);
        Assert.Equal("email_not_verified", right.Error);
        var wrong = await client.PostAsync("/api/auth/login", new { email, password = "not-the-password" });
        Assert.Equal("invalid_credentials", wrong.Error);
    }

    [Fact]
    public async Task Repeated_failures_lock_the_account_for_the_window()
    {
        using var own = new AccountsFactory();
        var email = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(own, email);
        using var client = own.Client();
        for (var i = 0; i < 5; i++)
            Assert.Equal(HttpStatusCode.Unauthorized, (await client.PostAsync("/api/auth/login", new { email, password = $"wrong-{i}-password" })).Status);

        var locked = await client.PostAsync("/api/auth/login", new { email, password = Flows.Password });
        Assert.Equal(HttpStatusCode.TooManyRequests, locked.Status);
        Assert.Equal("rate_limited", locked.Error);
        Assert.NotNull(locked.Header("Retry-After"));

        // An address without an account locks the same way (no enumeration through the lockout).
        var ghost = Flows.NewEmail();
        for (var i = 0; i < 5; i++)
            await client.PostAsync("/api/auth/login", new { email = ghost, password = "wrong-password" });
        Assert.Equal(HttpStatusCode.TooManyRequests, (await client.PostAsync("/api/auth/login", new { email = ghost, password = "x-password-1" })).Status);

        own.Time.Advance(TimeSpan.FromMinutes(15) + TimeSpan.FromSeconds(1));
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/login", new { email, password = Flows.Password })).Status);
        Assert.True(await own.DbAsync(db => db.AuditLog.AnyAsync(a => a.Event == "lockout")));
    }

    [Fact]
    public async Task Login_rotates_the_session()
    {
        var email = Flows.NewEmail();
        using var client = await Flows.SignedInAsync(factory, email);
        var before = client.Cookie(SessionManager.CookieName)!;
        var r = await client.PostAsync("/api/auth/login", new { email, password = Flows.Password });
        Assert.Equal(HttpStatusCode.OK, r.Status);
        var after = client.Cookie(SessionManager.CookieName)!;
        Assert.NotEqual(before, after);

        using var thief = factory.Client();
        thief.SetCookie(SessionManager.CookieName, before);
        Assert.Equal(HttpStatusCode.Unauthorized, (await thief.GetAsync("/api/me")).Status);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/api/me")).Status);
    }

    [Fact]
    public async Task A_session_id_planted_before_login_is_not_kept()
    {
        var email = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(factory, email);
        using var client = factory.Client();
        var planted = Secrets.NewToken();
        client.SetCookie(SessionManager.CookieName, planted);
        await client.PostAsync("/api/auth/login", new { email, password = Flows.Password });
        Assert.NotEqual(planted, client.Cookie(SessionManager.CookieName));
    }

    [Fact]
    public async Task Logout_ends_the_session()
    {
        using var client = await Flows.SignedInAsync(factory, Flows.NewEmail());
        var sid = client.Cookie(SessionManager.CookieName)!;
        var r = await client.PostAsync("/api/auth/logout");
        Assert.Equal(HttpStatusCode.NoContent, r.Status);
        Assert.Contains("expires=Thu, 01 Jan 1970", r.SetCookie(SessionManager.CookieName)!, StringComparison.OrdinalIgnoreCase);
        Assert.Null(client.Cookie(SessionManager.CookieName));
        client.SetCookie(SessionManager.CookieName, sid);
        var me = await client.GetAsync("/api/me");
        Assert.Equal(HttpStatusCode.Unauthorized, me.Status);
        Assert.Equal("unauthenticated", me.Error);

        // Logging out without a session is fine too.
        using var anonymous = factory.Client();
        Assert.Equal(HttpStatusCode.NoContent, (await anonymous.PostAsync("/api/auth/logout")).Status);
    }

    [Fact]
    public async Task Sessions_slide_and_expire()
    {
        using var own = new AccountsFactory();
        var email = Flows.NewEmail();
        using var shortSession = await Flows.SignedInAsync(own, email);
        using var longSession = await Flows.LoginAsync(own, email);
        await longSession.PostAsync("/api/auth/login", new { email, password = Flows.Password, remember = true });

        // Used every 10 hours, the short (12 h) session keeps going.
        for (var i = 0; i < 3; i++)
        {
            own.Time.Advance(TimeSpan.FromHours(10));
            Assert.Equal(HttpStatusCode.OK, (await shortSession.GetAsync("/api/me")).Status);
        }
        own.Time.Advance(TimeSpan.FromHours(12.1));
        Assert.Equal(HttpStatusCode.Unauthorized, (await shortSession.GetAsync("/api/me")).Status);
        Assert.Equal(HttpStatusCode.OK, (await longSession.GetAsync("/api/me")).Status);

        own.Time.Advance(TimeSpan.FromDays(29));
        Assert.Equal(HttpStatusCode.OK, (await longSession.GetAsync("/api/me")).Status);
        own.Time.Advance(TimeSpan.FromDays(30.1));
        Assert.Equal(HttpStatusCode.Unauthorized, (await longSession.GetAsync("/api/me")).Status);
    }

    [Fact]
    public async Task Forgot_always_answers_202_and_mails_only_existing_accounts()
    {
        var email = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(factory, email);
        using var client = factory.Client();
        var stranger = Flows.NewEmail();
        var known = await client.PostAsync("/api/auth/forgot", new { email });
        var unknown = await client.PostAsync("/api/auth/forgot", new { email = stranger });
        var garbage = await client.PostAsync("/api/auth/forgot", new { email = "nope" });
        Assert.All([known, unknown, garbage], r => Assert.Equal(HttpStatusCode.Accepted, r.Status));
        Assert.Equal(known.Text, unknown.Text);
        var mail = await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset);
        Assert.Contains("https://candela.test/account/reset/#token=", mail.Body, StringComparison.Ordinal);
        await Task.Delay(100);
        Assert.DoesNotContain(factory.Mail.Messages, m => m.To == stranger);
    }

    [Fact]
    public async Task Reset_sets_the_password_once_and_signs_out_everywhere()
    {
        var email = Flows.NewEmail();
        using var browserA = await Flows.SignedInAsync(factory, email);
        using var browserB = await Flows.LoginAsync(factory, email);
        using var client = factory.Client();
        await client.PostAsync("/api/auth/forgot", new { email });
        var token = CapturingEmailSender.TokenOf(await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset));

        var weak = await client.PostAsync("/api/auth/reset", new { token, password = "password" });
        Assert.Equal("weak_password", weak.Error);
        var same = await client.PostAsync("/api/auth/reset", new { token, password = email });
        Assert.Equal("weak_password", same.Error);

        var ok = await client.PostAsync("/api/auth/reset", new { token, password = "new-stage-pass-2026" });
        Assert.Equal(HttpStatusCode.OK, ok.Status);
        Assert.Equal("password_changed", ok.Json!["status"]!.GetValue<string>());
        Assert.Equal("invalid_token", (await client.PostAsync("/api/auth/reset", new { token, password = "another-pass-2027" })).Error);

        Assert.Equal(HttpStatusCode.Unauthorized, (await browserA.GetAsync("/api/me")).Status);
        Assert.Equal(HttpStatusCode.Unauthorized, (await browserB.GetAsync("/api/me")).Status);
        Assert.Equal(HttpStatusCode.Unauthorized, (await client.PostAsync("/api/auth/login", new { email, password = Flows.Password })).Status);
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/login", new { email, password = "new-stage-pass-2026" })).Status);
        await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.PasswordChanged);
    }

    [Fact]
    public async Task Only_the_newest_reset_link_works_and_links_expire_after_an_hour()
    {
        using var own = new AccountsFactory();
        var email = Flows.NewEmail();
        using var _ = await Flows.SignedInAsync(own, email);
        using var client = own.Client();
        await client.PostAsync("/api/auth/forgot", new { email });
        var first = CapturingEmailSender.TokenOf(await own.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset));
        await client.PostAsync("/api/auth/forgot", new { email });
        var second = CapturingEmailSender.TokenOf(await own.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset, 2));
        Assert.Equal("invalid_token", (await client.PostAsync("/api/auth/reset", new { token = first, password = "fresh-password-11" })).Error);

        own.Time.Advance(TimeSpan.FromMinutes(61));
        Assert.Equal("expired_token", (await client.PostAsync("/api/auth/reset", new { token = second, password = "fresh-password-11" })).Error);
    }

    [Fact]
    public async Task Reset_verifies_an_unverified_address()
    {
        using var client = factory.Client();
        var email = Flows.NewEmail();
        await Flows.RegisterAsync(factory, client, email);
        await client.PostAsync("/api/auth/forgot", new { email });
        var token = CapturingEmailSender.TokenOf(await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Reset));
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/reset", new { token, password = "fresh-password-12" })).Status);
        Assert.Equal(HttpStatusCode.OK, (await client.PostAsync("/api/auth/login", new { email, password = "fresh-password-12" })).Status);
    }
}
