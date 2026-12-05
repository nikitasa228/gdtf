namespace Candela.Accounts;

/// <summary>
/// Settings of the accounts server, bound from the <c>Accounts</c> configuration section (appsettings.json, or
/// environment variables such as <c>Accounts__PublicBaseUrl</c>). Every key is documented in docs/accounts.md.
/// Relative paths are resolved by <see cref="ResolvePath"/>.
/// </summary>
public sealed class AccountsOptions
{
    /// <summary>The configuration section name.</summary>
    public const string Section = "Accounts";

    /// <summary>Folder for the SQLite database and the development mail outbox (<c>outbox/</c>).</summary>
    public string DataDirectory { get; set; } = "data";

    /// <summary>Folder of the built website that the server serves (the output of website/build.py).</summary>
    public string SiteRoot { get; set; } = "website/dist";

    /// <summary>The plans file: prices, features and limits, shared with the site build.</summary>
    public string PlansFile { get; set; } = "website/plans.json";

    /// <summary>
    /// The public address of the site, e.g. <c>https://candela.example</c>. Links in emails are built from it; it must
    /// be an absolute http(s) URL.
    /// </summary>
    public string PublicBaseUrl { get; set; } = "http://localhost:5080";

    /// <summary>
    /// Database provider: <c>sqlite</c> (the only one bundled). The connection string comes from
    /// <c>ConnectionStrings:Accounts</c>; when it is empty the database is <c>accounts.db</c> in
    /// <see cref="DataDirectory"/>.
    /// </summary>
    public string DatabaseProvider { get; set; } = "sqlite";

    /// <summary>
    /// Whether cookies carry the <c>Secure</c> flag. <c>null</c> (the default) means: secure unless the environment is
    /// Development and the request came over plain http.
    /// </summary>
    public bool? SecureCookies { get; set; }

    /// <summary>Sliding lifetime of a "remember me" session, in days (the cookie persists that long).</summary>
    public double SessionLifetimeDays { get; set; } = 30;

    /// <summary>Sliding lifetime of a session without "remember me", in hours (the cookie ends with the browser).</summary>
    public double ShortSessionLifetimeHours { get; set; } = 12;

    /// <summary>Lifetime of an email verification link, in hours.</summary>
    public double VerificationTokenHours { get; set; } = 48;

    /// <summary>Lifetime of a password reset link, in hours.</summary>
    public double ResetTokenHours { get; set; } = 1;

    /// <summary>PBKDF2 (HMAC-SHA512) iteration count of new password hashes. Older hashes are upgraded at sign-in.</summary>
    public int PasswordHashIterations { get; set; } = 210_000;

    /// <summary>Requests per minute one IP address may make to the sign-in, registration and reset endpoints.</summary>
    public int AuthRequestsPerMinutePerIp { get; set; } = 30;

    /// <summary>Requests per 15 minutes that may name one email address (sign-in, registration, reset, resend).</summary>
    public int AuthRequestsPer15MinutesPerAccount { get; set; } = 10;

    /// <summary>
    /// Most account emails (verification, password reset, "already registered") sent to one address per hour; further
    /// requests are answered as usual but send nothing.
    /// </summary>
    public int EmailsPerHourPerAddress { get; set; } = 5;

    /// <summary>Failed sign-ins of one email address within <see cref="LockoutWindowMinutes"/> that start a lockout.</summary>
    public int MaxFailedLogins { get; set; } = 5;

    /// <summary>The window that failed sign-ins are counted in, and the length of a lockout, in minutes.</summary>
    public double LockoutWindowMinutes { get; set; } = 15;

    /// <summary>Largest accepted body of an API request, in bytes.</summary>
    public int MaxRequestBodyBytes { get; set; } = 16 * 1024;

    /// <summary>
    /// Reverse proxies whose <c>X-Forwarded-For</c> / <c>X-Forwarded-Proto</c> headers are trusted: single addresses
    /// (<c>10.0.0.2</c>) or networks in CIDR notation (<c>172.16.0.0/12</c>). Empty: no forwarded headers are used.
    /// </summary>
    public List<string> TrustedProxies { get; set; } = [];

    /// <summary>Whether to send <c>Strict-Transport-Security</c> on https responses.</summary>
    public bool Hsts { get; set; } = true;

    /// <summary>Days that audit log entries are kept.</summary>
    public int AuditRetentionDays { get; set; } = 180;

    /// <summary>
    /// Path and fragment of the page that confirms an email address; <c>{token}</c> is replaced by the token. The
    /// token travels in the fragment so it never reaches server logs or the Referer header.
    /// </summary>
    public string VerifyPath { get; set; } = "/account/verify/#token={token}";

    /// <summary>Path and fragment of the page that sets a new password; <c>{token}</c> is replaced by the token.</summary>
    public string ResetPath { get; set; } = "/account/reset/#token={token}";

    /// <summary>Path of the sign-in page, used in the "you already have an account" email.</summary>
    public string LoginPath { get; set; } = "/account/signin/";

    /// <summary>Path of the page that asks for a password reset link.</summary>
    public string ForgotPath { get; set; } = "/account/forgot/";

    /// <summary>Outgoing mail settings.</summary>
    public EmailOptions Email { get; set; } = new();

    /// <summary>
    /// The folder that relative paths start from. Empty: the content root, or — when the server runs from a project
    /// folder inside the repository or the site bundle (<c>dotnet run --project src/Candela.Accounts</c>) — the
    /// nearest folder above that holds Candela.sln or website/plans.json.
    /// </summary>
    public string BaseDirectory { get; set; } = "";

    /// <summary>Resolves a configured path: absolute paths stay, relative ones start at <see cref="BaseDirectory"/>.</summary>
    public string ResolvePath(string path, string contentRoot)
    {
        if (Path.IsPathRooted(path))
            return Path.GetFullPath(path);
        string baseDirectory;
        if (!string.IsNullOrWhiteSpace(BaseDirectory))
            baseDirectory = Path.GetFullPath(BaseDirectory, contentRoot);
        else
        {
            baseDirectory = contentRoot;
            for (var dir = new DirectoryInfo(contentRoot); dir is not null; dir = dir.Parent)
            {
                if (File.Exists(Path.Combine(dir.FullName, "Candela.sln"))
                    || File.Exists(Path.Combine(dir.FullName, "website", "plans.json")))
                {
                    baseDirectory = dir.FullName;
                    break;
                }
            }
        }
        return Path.GetFullPath(path, baseDirectory);
    }
}

/// <summary>Outgoing mail settings (<c>Accounts:Email</c>).</summary>
public sealed class EmailOptions
{
    /// <summary>
    /// <c>smtp</c> sends through <see cref="SmtpHost"/>; <c>outbox</c> writes .eml files into <c>outbox/</c> of the data
    /// folder and logs the links (development). Empty: <c>smtp</c> when a host is set, otherwise <c>outbox</c>.
    /// </summary>
    public string Mode { get; set; } = "";

    /// <summary>The sender, e.g. <c>Candela &lt;no-reply@candela.example&gt;</c>.</summary>
    public string From { get; set; } = "Candela <no-reply@localhost>";

    /// <summary>SMTP server host name.</summary>
    public string SmtpHost { get; set; } = "";

    /// <summary>SMTP server port (587 for STARTTLS, 465 for implicit TLS).</summary>
    public int SmtpPort { get; set; } = 587;

    /// <summary>TLS mode: <c>starttls</c> (required), <c>tls</c> (implicit, port 465), <c>auto</c>, or <c>none</c>.</summary>
    public string SmtpTls { get; set; } = "starttls";

    /// <summary>SMTP user name; empty for no authentication.</summary>
    public string SmtpUser { get; set; } = "";

    /// <summary>SMTP password (set it through an environment variable or a secret, never in a committed file).</summary>
    public string SmtpPassword { get; set; } = "";
}
