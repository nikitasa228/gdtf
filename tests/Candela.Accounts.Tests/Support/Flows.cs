using System.Net;
using Candela.Accounts.Email;

namespace Candela.Accounts.Tests.Support;

/// <summary>Common account flows for the tests.</summary>
public static class Flows
{
    public const string Password = "stage-light-42-amber";

    /// <summary>A fresh address.</summary>
    public static string NewEmail(string prefix = "user") => $"{prefix}-{Guid.NewGuid():N}@example.com";

    public static object Registration(string email, string password = Password, string lang = "en", string? plan = null, string? billing = null) =>
        new { email, password, name = "Test User", lang, plan, billing, acceptTerms = true };

    /// <summary>Registers and returns the verification token from the email.</summary>
    public static async Task<string> RegisterAsync(AccountsFactory factory, ApiClient client, string email, string password = Password,
        string lang = "en", string? plan = null, string? billing = null)
    {
        var count = factory.Mail.Count(email, EmailTemplates.Kinds.Verify);
        var r = await client.PostAsync("/api/auth/register", Registration(email, password, lang, plan, billing));
        Assert.Equal(HttpStatusCode.Accepted, r.Status);
        var mail = await factory.Mail.WaitForAsync(email, EmailTemplates.Kinds.Verify, count + 1);
        return CapturingEmailSender.TokenOf(mail);
    }

    /// <summary>Registers, verifies and signs in; returns the signed-in client.</summary>
    public static async Task<ApiClient> SignedInAsync(AccountsFactory factory, string email, string password = Password,
        bool remember = false, string ip = "203.0.113.10")
    {
        var client = factory.Client(ip);
        var token = await RegisterAsync(factory, client, email, password);
        var v = await client.PostAsync("/api/auth/verify", new { token });
        Assert.Equal(HttpStatusCode.OK, v.Status);
        var login = await client.PostAsync("/api/auth/login", new { email, password, remember });
        Assert.Equal(HttpStatusCode.OK, login.Status);
        return client;
    }

    /// <summary>Signs an existing, verified account in on a new client.</summary>
    public static async Task<ApiClient> LoginAsync(AccountsFactory factory, string email, string password = Password, string ip = "203.0.113.10")
    {
        var client = factory.Client(ip);
        var login = await client.PostAsync("/api/auth/login", new { email, password });
        Assert.Equal(HttpStatusCode.OK, login.Status);
        return client;
    }
}
