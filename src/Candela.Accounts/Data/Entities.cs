namespace Candela.Accounts.Data;

/// <summary>An account. Times are UTC.</summary>
public sealed class UserAccount
{
    /// <summary>Random identifier (32 hex characters), stable for the life of the account.</summary>
    public string Id { get; set; } = "";

    /// <summary>The email address as the user typed it (trimmed).</summary>
    public string Email { get; set; } = "";

    /// <summary>The address in lower case: the unique sign-in key.</summary>
    public string NormalizedEmail { get; set; } = "";

    /// <summary>Display name.</summary>
    public string Name { get; set; } = "";

    /// <summary>Language of the emails and of the site: <c>ru</c> or <c>en</c>.</summary>
    public string Lang { get; set; } = "en";

    /// <summary>PBKDF2 hash in the ASP.NET Core Identity format.</summary>
    public string PasswordHash { get; set; } = "";

    /// <summary>When the address was confirmed; <c>null</c> until then.</summary>
    public DateTime? EmailVerifiedAt { get; set; }

    /// <summary>When the account was created.</summary>
    public DateTime CreatedAt { get; set; }

    /// <summary>When the profile, password or plan last changed.</summary>
    public DateTime UpdatedAt { get; set; }

    /// <summary>The active plan id from plans.json.</summary>
    public string PlanId { get; set; } = "free";

    /// <summary>Billing period of the active plan (<c>monthly</c> / <c>yearly</c>); <c>null</c> for a free plan.</summary>
    public string? Billing { get; set; }

    /// <summary>Sessions of the account.</summary>
    public List<UserSession> Sessions { get; set; } = [];

    /// <summary>Outstanding and used email tokens.</summary>
    public List<EmailToken> Tokens { get; set; } = [];

    /// <summary>Waiting-list entries for paid plans.</summary>
    public List<WaitlistEntry> Waitlist { get; set; } = [];
}

/// <summary>A signed-in browser. Only the SHA-256 of the cookie value is stored.</summary>
public sealed class UserSession
{
    /// <summary>Hex SHA-256 of the session id carried by the cookie.</summary>
    public string IdHash { get; set; } = "";

    /// <summary>The account.</summary>
    public string UserId { get; set; } = "";

    /// <summary>The account (navigation).</summary>
    public UserAccount? User { get; set; }

    /// <summary>When the session started.</summary>
    public DateTime CreatedAt { get; set; }

    /// <summary>When the session was last used (refreshed at most every few minutes).</summary>
    public DateTime LastSeenAt { get; set; }

    /// <summary>When the session ends unless it is used again (sliding).</summary>
    public DateTime ExpiresAt { get; set; }

    /// <summary>"Remember me": the cookie outlives the browser.</summary>
    public bool Persistent { get; set; }

    /// <summary>The browser's User-Agent, truncated, so the user can recognise their sessions in the export.</summary>
    public string? UserAgent { get; set; }
}

/// <summary>What an email token is for.</summary>
public enum EmailTokenPurpose
{
    /// <summary>Confirms the email address.</summary>
    Verify = 1,

    /// <summary>Sets a new password.</summary>
    Reset = 2,
}

/// <summary>A single-use token sent by email. Only its SHA-256 is stored.</summary>
public sealed class EmailToken
{
    /// <summary>Hex SHA-256 of the token.</summary>
    public string TokenHash { get; set; } = "";

    /// <summary>The account.</summary>
    public string UserId { get; set; } = "";

    /// <summary>The account (navigation).</summary>
    public UserAccount? User { get; set; }

    /// <summary>What the token does.</summary>
    public EmailTokenPurpose Purpose { get; set; }

    /// <summary>When it was issued.</summary>
    public DateTime CreatedAt { get; set; }

    /// <summary>When it stops working.</summary>
    public DateTime ExpiresAt { get; set; }

    /// <summary>When it was used or superseded; a token works once.</summary>
    public DateTime? UsedAt { get; set; }
}

/// <summary>Interest in a paid plan while payments are not open.</summary>
public sealed class WaitlistEntry
{
    /// <summary>Row id.</summary>
    public long Id { get; set; }

    /// <summary>The account.</summary>
    public string UserId { get; set; } = "";

    /// <summary>The account (navigation).</summary>
    public UserAccount? User { get; set; }

    /// <summary>The plan id from plans.json.</summary>
    public string PlanId { get; set; } = "";

    /// <summary><c>monthly</c> or <c>yearly</c>.</summary>
    public string Billing { get; set; } = "monthly";

    /// <summary>When the user joined the list for this plan.</summary>
    public DateTime CreatedAt { get; set; }

    /// <summary>When the billing period was last changed.</summary>
    public DateTime UpdatedAt { get; set; }
}

/// <summary>A security event. Never holds passwords, tokens or session ids.</summary>
public sealed class AuditEvent
{
    /// <summary>Row id.</summary>
    public long Id { get; set; }

    /// <summary>When it happened.</summary>
    public DateTime At { get; set; }

    /// <summary>Event name, e.g. <c>login_failed</c>.</summary>
    public string Event { get; set; } = "";

    /// <summary>The account it concerns, if known. No foreign key: the entries are deleted with the account explicitly.</summary>
    public string? UserId { get; set; }

    /// <summary>Client IP address (after trusted forwarded headers).</summary>
    public string? Ip { get; set; }

    /// <summary>Short non-secret detail, e.g. the plan id.</summary>
    public string? Detail { get; set; }
}
