using Candela.Accounts.Data;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Security;

/// <summary>
/// Server-side sessions behind the <c>candela_session</c> cookie. The cookie carries a 256-bit random id; the database
/// keeps only its SHA-256. Sessions slide: each use (at most once a minute) pushes the end back by the full lifetime.
/// </summary>
public sealed class SessionManager(AccountsDbContext db, TimeProvider time, IOptions<AccountsOptions> options, IHostEnvironment env)
{
    /// <summary>The session cookie's name.</summary>
    public const string CookieName = "candela_session";

    private const string ItemKey = "candela.session";
    private static readonly TimeSpan RefreshInterval = TimeSpan.FromMinutes(1);

    /// <summary>The authenticated account and session of the current request, or <c>null</c>.</summary>
    public async Task<(UserAccount User, UserSession Session)?> AuthenticateAsync(HttpContext context)
    {
        if (context.Items.TryGetValue(ItemKey, out var cached))
            return cached as Tuple<UserAccount, UserSession> is { } t ? (t.Item1, t.Item2) : null;

        (UserAccount, UserSession)? result = null;
        var cookie = context.Request.Cookies[CookieName];
        if (Secrets.IsWellFormed(cookie))
        {
            var hash = Secrets.Hash(cookie!);
            var session = await db.Sessions.Include(s => s.User).ThenInclude(u => u!.Waitlist)
                .FirstOrDefaultAsync(s => s.IdHash == hash, context.RequestAborted);
            var now = time.GetUtcNow().UtcDateTime;
            if (session?.User is not null && session.ExpiresAt > now)
            {
                var alive = true;
                if (now - session.LastSeenAt >= RefreshInterval)
                {
                    session.LastSeenAt = now;
                    session.ExpiresAt = now + Lifetime(session.Persistent);
                    try
                    {
                        await db.SaveChangesAsync(context.RequestAborted);
                        SetCookie(context, cookie!, session);
                    }
                    catch (DbUpdateConcurrencyException)
                    {
                        // Ended by a parallel request (sign-out, password change) in the meantime.
                        db.Entry(session).State = EntityState.Detached;
                        alive = false;
                    }
                }
                if (alive)
                    result = (session.User, session);
            }
            else if (session is not null)
            {
                db.Sessions.Remove(session);
                await db.SaveChangesAsync(context.RequestAborted);
            }
        }
        context.Items[ItemKey] = result is { } r ? Tuple.Create(r.Item1, r.Item2) : null;
        return result;
    }

    /// <summary>
    /// Starts a new session for <paramref name="user"/> and sets the cookie. The session the request came with, if
    /// any, is ended first (rotation: a session id known before sign-in is never valid after it).
    /// </summary>
    public async Task<UserSession> StartAsync(HttpContext context, UserAccount user, bool persistent)
    {
        await EndCurrentAsync(context, clearCookie: false);
        var now = time.GetUtcNow().UtcDateTime;
        var token = Secrets.NewToken();
        var ua = context.Request.Headers.UserAgent.ToString();
        var session = new UserSession
        {
            IdHash = Secrets.Hash(token),
            UserId = user.Id,
            CreatedAt = now,
            LastSeenAt = now,
            ExpiresAt = now + Lifetime(persistent),
            Persistent = persistent,
            UserAgent = ua.Length == 0 ? null : ua.Length > 200 ? ua[..200] : ua,
        };
        db.Sessions.Add(session);
        await db.SaveChangesAsync(context.RequestAborted);
        SetCookie(context, token, session);
        context.Items[ItemKey] = Tuple.Create(user, session);
        return session;
    }

    /// <summary>Ends the session the request came with and, unless told otherwise, clears the cookie.</summary>
    public async Task EndCurrentAsync(HttpContext context, bool clearCookie = true)
    {
        var cookie = context.Request.Cookies[CookieName];
        if (Secrets.IsWellFormed(cookie))
        {
            var hash = Secrets.Hash(cookie!);
            await db.Sessions.Where(s => s.IdHash == hash).ExecuteDeleteAsync(context.RequestAborted);
        }
        context.Items[ItemKey] = null;
        if (clearCookie)
            ClearCookie(context);
    }

    /// <summary>Ends every session of a user except, optionally, one.</summary>
    public Task<int> EndAllAsync(string userId, string? exceptIdHash, CancellationToken cancellationToken) =>
        db.Sessions.Where(s => s.UserId == userId && s.IdHash != exceptIdHash).ExecuteDeleteAsync(cancellationToken);

    /// <summary>Removes the session cookie from the browser.</summary>
    public void ClearCookie(HttpContext context) =>
        context.Response.Cookies.Delete(CookieName, BaseCookie(context));

    /// <summary>Whether cookies should be <c>Secure</c> for this request.</summary>
    public static bool UseSecureCookies(HttpContext context, AccountsOptions options, IHostEnvironment env) =>
        options.SecureCookies ?? !(env.IsDevelopment() && !context.Request.IsHttps);

    private TimeSpan Lifetime(bool persistent) => persistent
        ? TimeSpan.FromDays(Math.Max(0.01, options.Value.SessionLifetimeDays))
        : TimeSpan.FromHours(Math.Max(0.01, options.Value.ShortSessionLifetimeHours));

    private void SetCookie(HttpContext context, string token, UserSession session)
    {
        var o = BaseCookie(context);
        if (session.Persistent)
            o.Expires = new DateTimeOffset(session.ExpiresAt, TimeSpan.Zero);
        context.Response.Cookies.Append(CookieName, token, o);
    }

    private CookieOptions BaseCookie(HttpContext context) => new()
    {
        HttpOnly = true,
        Secure = UseSecureCookies(context, options.Value, env),
        SameSite = SameSiteMode.Lax,
        Path = "/",
        IsEssential = true,
    };
}
