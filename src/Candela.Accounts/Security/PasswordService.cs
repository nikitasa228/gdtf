using System.Collections.Frozen;
using System.Reflection;
using Microsoft.AspNetCore.Identity;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Security;

/// <summary>Why a password was refused.</summary>
public enum PasswordProblem
{
    /// <summary>The password is acceptable.</summary>
    None,

    /// <summary>Shorter than <see cref="PasswordService.MinLength"/> characters.</summary>
    TooShort,

    /// <summary>Longer than <see cref="PasswordService.MaxLength"/> characters.</summary>
    TooLong,

    /// <summary>One of the 10 000 most common passwords.</summary>
    Common,

    /// <summary>The same as the email address.</summary>
    SameAsEmail,
}

/// <summary>
/// Password rules and hashing. Hashes are PBKDF2 with HMAC-SHA512 (ASP.NET Core Identity's
/// <see cref="PasswordHasher{TUser}"/>, version 3 format) with <see cref="AccountsOptions.PasswordHashIterations"/>
/// iterations; its verification compares in fixed time.
/// </summary>
public sealed class PasswordService
{
    /// <summary>Fewest characters in a password.</summary>
    public const int MinLength = 10;

    /// <summary>Most characters in a password (keeps hashing cost bounded).</summary>
    public const int MaxLength = 256;

    private static readonly Lazy<FrozenSet<string>> CommonPasswords = new(LoadCommonPasswords);

    private readonly PasswordHasher<object> _hasher;
    private readonly string _dummyHash;

    /// <summary>Creates the service with the configured iteration count.</summary>
    public PasswordService(IOptions<AccountsOptions> options)
    {
        var iterations = Math.Max(10_000, options.Value.PasswordHashIterations);
        _hasher = new PasswordHasher<object>(Options.Create(new PasswordHasherOptions
        {
            CompatibilityMode = PasswordHasherCompatibilityMode.IdentityV3,
            IterationCount = iterations,
        }));
        // Verified against when an address has no account, so that both cases cost the same time.
        _dummyHash = _hasher.HashPassword(Subject, Secrets.NewToken());
    }

    private static readonly object Subject = new();

    /// <summary>Checks the rules: length, the common-password list, not equal to the email address.</summary>
    public static PasswordProblem Check(string? password, string? email)
    {
        if (password is null || password.Length < MinLength)
            return PasswordProblem.TooShort;
        if (password.Length > MaxLength)
            return PasswordProblem.TooLong;
        if (CommonPasswords.Value.Contains(password.ToLowerInvariant()))
            return PasswordProblem.Common;
        if (email is not null && string.Equals(password.Trim(), email.Trim(), StringComparison.OrdinalIgnoreCase))
            return PasswordProblem.SameAsEmail;
        return PasswordProblem.None;
    }

    /// <summary>An English explanation of a refusal, for the error's <c>message</c>.</summary>
    public static string Describe(PasswordProblem problem) => problem switch
    {
        PasswordProblem.TooShort => $"The password must have at least {MinLength} characters.",
        PasswordProblem.TooLong => $"The password must have at most {MaxLength} characters.",
        PasswordProblem.Common => "This password is one of the most common ones; choose another.",
        PasswordProblem.SameAsEmail => "The password must not be the email address.",
        _ => "",
    };

    /// <summary>Hashes a new password.</summary>
    public string Hash(string password) => _hasher.HashPassword(Subject, password);

    /// <summary>The outcome of <see cref="Verify"/>.</summary>
    public enum Outcome
    {
        /// <summary>Wrong password (or a hash that cannot be read).</summary>
        Failed,

        /// <summary>Correct password.</summary>
        Success,

        /// <summary>Correct password whose hash uses older parameters and should be replaced.</summary>
        SuccessRehashNeeded,
    }

    /// <summary>Checks a password against a stored hash; <c>null</c> hash costs the same and fails.</summary>
    public Outcome Verify(string? storedHash, string password)
    {
        try
        {
            var result = _hasher.VerifyHashedPassword(Subject, storedHash ?? _dummyHash, password);
            if (storedHash is null)
                return Outcome.Failed;
            return result switch
            {
                PasswordVerificationResult.Success => Outcome.Success,
                PasswordVerificationResult.SuccessRehashNeeded => Outcome.SuccessRehashNeeded,
                _ => Outcome.Failed,
            };
        }
        catch (FormatException)
        {
            return Outcome.Failed;
        }
    }

    private static FrozenSet<string> LoadCommonPasswords()
    {
        using var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream("Candela.Accounts.common-passwords.txt")
            ?? throw new InvalidOperationException("The common-password list is missing from the assembly.");
        using var reader = new StreamReader(stream);
        var set = new HashSet<string>(StringComparer.Ordinal);
        while (reader.ReadLine() is { } line)
        {
            line = line.Trim();
            if (line.Length > 0)
                set.Add(line.ToLowerInvariant());
        }
        return set.ToFrozenSet(StringComparer.Ordinal);
    }
}
