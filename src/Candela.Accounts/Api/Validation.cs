namespace Candela.Accounts.Api;

/// <summary>Input rules for the account fields.</summary>
public static class Validation
{
    /// <summary>Most characters in a display name.</summary>
    public const int MaxNameLength = 100;

    /// <summary>The supported languages.</summary>
    public static bool IsLang(string? lang) => lang is "ru" or "en";

    /// <summary>
    /// Normalises an email address (trimmed; the lower-case form is the unique key) and checks that it is a plausible
    /// single mailbox: at most 254 characters, one '@', a local part of at most 64 characters, a dotted domain,
    /// no spaces, control characters, quotes or angle brackets, and no non-ASCII letter that lower-cases to ASCII.
    /// </summary>
    public static bool TryNormalizeEmail(string? input, out string email, out string normalized)
    {
        email = normalized = "";
        if (input is null)
            return false;
        var e = input.Trim();
        if (e.Length is < 3 or > 254)
            return false;
        var at = e.IndexOf('@');
        if (at <= 0 || at != e.LastIndexOf('@') || at > 64 || at == e.Length - 1)
            return false;
        foreach (var c in e)
        {
            if (char.IsWhiteSpace(c) || char.IsControl(c) || c is '"' or '<' or '>' or '(' or ')' or ',' or ';' or ':' or '\\' or '[' or ']')
                return false;
            // A non-ASCII letter whose lower case is ASCII (such as the Kelvin sign, U+212A → k) would make a second spelling
            // of another mailbox's key: the account of one would send its emails to the other.
            if (!char.IsAscii(c) && char.IsAscii(char.ToLowerInvariant(c)))
                return false;
        }
        var local = e[..at];
        var domain = e[(at + 1)..];
        if (local.StartsWith('.') || local.EndsWith('.') || local.Contains("..", StringComparison.Ordinal))
            return false;
        var labels = domain.Split('.');
        if (labels.Length < 2 || labels.Any(l => l.Length is 0 or > 63 || l.StartsWith('-') || l.EndsWith('-')))
            return false;
        if (labels[^1].Length < 2)
            return false;
        email = e;
        normalized = e.ToLowerInvariant();
        return true;
    }

    /// <summary>
    /// Normalises a display name: trimmed, inner runs of white space collapsed. Returns <c>null</c> when nothing is
    /// left; <paramref name="tooLong"/> or <paramref name="invalid"/> (control characters) report other problems.
    /// </summary>
    public static string? NormalizeName(string? input, out bool tooLong, out bool invalid)
    {
        tooLong = invalid = false;
        if (input is null)
            return null;
        var parts = input.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        var name = string.Join(' ', parts);
        if (name.Length == 0)
            return null;
        if (name.Any(char.IsControl) || name.Any(c => char.GetUnicodeCategory(c) == System.Globalization.UnicodeCategory.Format && c != '‍'))
            invalid = true;
        if (name.Length > MaxNameLength)
            tooLong = true;
        return name;
    }
}
