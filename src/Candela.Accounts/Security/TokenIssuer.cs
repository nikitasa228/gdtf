using Candela.Accounts.Api;
using Candela.Accounts.Data;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Security;

/// <summary>
/// Email tokens (verification: 48 h, reset: 1 h by default): 256-bit random, stored as SHA-256, single use. A new
/// token of a purpose supersedes the older ones of that purpose.
/// </summary>
public sealed class TokenIssuer(AccountsDbContext db, TimeProvider time, IOptions<AccountsOptions> options)
{
    /// <summary>Adds a new token for <paramref name="user"/> to the context (saved with the caller's changes) and returns it.</summary>
    public string Issue(UserAccount user, EmailTokenPurpose purpose)
    {
        var token = Secrets.NewToken();
        var now = time.GetUtcNow().UtcDateTime;
        var hours = purpose == EmailTokenPurpose.Verify ? options.Value.VerificationTokenHours : options.Value.ResetTokenHours;
        db.EmailTokens.Add(new EmailToken
        {
            TokenHash = Secrets.Hash(token),
            UserId = user.Id,
            Purpose = purpose,
            CreatedAt = now,
            ExpiresAt = now + TimeSpan.FromHours(Math.Max(0.01, hours)),
        });
        return token;
    }

    /// <summary>Marks every unused token of a purpose as used.</summary>
    public Task<int> SupersedeAsync(string userId, EmailTokenPurpose purpose, CancellationToken cancellationToken)
    {
        var now = time.GetUtcNow().UtcDateTime;
        return db.EmailTokens.Where(t => t.UserId == userId && t.Purpose == purpose && t.UsedAt == null)
            .ExecuteUpdateAsync(s => s.SetProperty(t => t.UsedAt, now), cancellationToken);
    }

    /// <summary>
    /// Finds an unused token. On failure the result holds the response: 400 <c>invalid_token</c> (unknown, malformed,
    /// already used or of another purpose) or 400 <c>expired_token</c>.
    /// </summary>
    public async Task<(EmailToken? Token, IResult? Error)> FindAsync(string? token, EmailTokenPurpose purpose, CancellationToken cancellationToken)
    {
        if (!Secrets.IsWellFormed(token))
            return (null, InvalidToken());
        var hash = Secrets.Hash(token!);
        var row = await db.EmailTokens.AsNoTracking().FirstOrDefaultAsync(t => t.TokenHash == hash, cancellationToken);
        if (row is null || row.Purpose != purpose || row.UsedAt is not null)
            return (null, InvalidToken());
        if (row.ExpiresAt <= time.GetUtcNow().UtcDateTime)
            return (null, ApiKit.Error(StatusCodes.Status400BadRequest, "expired_token", "The link has expired; ask for a new one."));
        return (row, null);
    }

    /// <summary>Uses a token up; <c>false</c> when a parallel request used it first.</summary>
    public async Task<bool> ConsumeAsync(EmailToken token, CancellationToken cancellationToken)
    {
        var now = time.GetUtcNow().UtcDateTime;
        var changed = await db.EmailTokens.Where(t => t.TokenHash == token.TokenHash && t.UsedAt == null)
            .ExecuteUpdateAsync(s => s.SetProperty(t => t.UsedAt, now), cancellationToken);
        return changed == 1;
    }

    /// <summary>The 400 <c>invalid_token</c> response.</summary>
    public static IResult InvalidToken() =>
        ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_token", "The link is not valid or was already used.");
}
