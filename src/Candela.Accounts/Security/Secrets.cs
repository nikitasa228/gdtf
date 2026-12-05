using System.Security.Cryptography;
using System.Text;

namespace Candela.Accounts.Security;

/// <summary>Random tokens and their stored hashes.</summary>
public static class Secrets
{
    /// <summary>Bytes of entropy in session ids, email tokens and CSRF tokens (256 bits).</summary>
    public const int TokenBytes = 32;

    /// <summary>A new 256-bit random token in URL-safe Base64 without padding (43 characters).</summary>
    public static string NewToken() => Base64Url(RandomNumberGenerator.GetBytes(TokenBytes));

    /// <summary>A new random identifier: 128 bits as 32 lower-case hex characters.</summary>
    public static string NewId() => Convert.ToHexString(RandomNumberGenerator.GetBytes(16)).ToLowerInvariant();

    /// <summary>The hex SHA-256 of a token: what the database stores instead of the token.</summary>
    public static string Hash(string token) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(token))).ToLowerInvariant();

    /// <summary>
    /// Whether <paramref name="token"/> looks like a token this server issued (43 URL-safe Base64 characters), so that
    /// garbage is rejected before it reaches the database.
    /// </summary>
    public static bool IsWellFormed(string? token)
    {
        if (token is null || token.Length != 43)
            return false;
        foreach (var c in token)
        {
            if (!(char.IsAsciiLetterOrDigit(c) || c == '-' || c == '_'))
                return false;
        }
        return true;
    }

    /// <summary>Compares two strings in time that does not depend on where they differ.</summary>
    public static bool FixedTimeEquals(string? a, string? b)
    {
        if (a is null || b is null)
            return false;
        return CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(a), Encoding.UTF8.GetBytes(b));
    }

    private static string Base64Url(byte[] bytes) =>
        Convert.ToBase64String(bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_');
}
