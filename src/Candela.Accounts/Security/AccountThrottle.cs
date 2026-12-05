using System.Collections.Concurrent;
using System.Threading.RateLimiting;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Security;

/// <summary>
/// Limits per email address, which complement the per-IP limiter of the auth endpoints: a request rate per address
/// (sliding window of 15 minutes) and a sign-in lockout after repeated failures. Keys are hashes of the normalised
/// address and apply whether or not an account exists, so neither limit tells which addresses are registered.
/// </summary>
public sealed class AccountThrottle : IDisposable
{
    private readonly PartitionedRateLimiter<string> _perAccount;
    private readonly PartitionedRateLimiter<string> _emails;
    private readonly ConcurrentDictionary<string, Failures> _failures = new(StringComparer.Ordinal);
    private readonly TimeProvider _time;
    private readonly IOptions<AccountsOptions> _options;
    private int _operations;

    /// <summary>Creates the limiter from the configured limits.</summary>
    public AccountThrottle(IOptions<AccountsOptions> options, TimeProvider time)
    {
        _options = options;
        _time = time;
        var permits = Math.Max(1, options.Value.AuthRequestsPer15MinutesPerAccount);
        _perAccount = PartitionedRateLimiter.Create<string, string>(key => RateLimitPartition.GetSlidingWindowLimiter(key,
            _ => new SlidingWindowRateLimiterOptions
            {
                PermitLimit = permits,
                Window = TimeSpan.FromMinutes(15),
                SegmentsPerWindow = 15,
                QueueLimit = 0,
                AutoReplenishment = true,
            }));
        var emails = Math.Max(1, options.Value.EmailsPerHourPerAddress);
        _emails = PartitionedRateLimiter.Create<string, string>(key => RateLimitPartition.GetSlidingWindowLimiter(key,
            _ => new SlidingWindowRateLimiterOptions
            {
                PermitLimit = emails,
                Window = TimeSpan.FromHours(1),
                SegmentsPerWindow = 12,
                QueueLimit = 0,
                AutoReplenishment = true,
            }));
    }

    /// <summary>
    /// Takes one permit to email an address (verification, reset, "already registered"); <c>false</c> when the address
    /// had <see cref="AccountsOptions.EmailsPerHourPerAddress"/> emails in the last hour. The caller then answers as
    /// usual and sends nothing, so nobody can flood a mailbox through the public endpoints.
    /// </summary>
    public bool TryAcquireEmail(string normalizedEmail)
    {
        using var lease = _emails.AttemptAcquire(Key(normalizedEmail));
        return lease.IsAcquired;
    }

    /// <summary>Takes one request permit for an address; <c>false</c> when its rate is exhausted.</summary>
    public bool TryAcquire(string normalizedEmail)
    {
        using var lease = _perAccount.AttemptAcquire(Key(normalizedEmail));
        return lease.IsAcquired;
    }

    /// <summary>The time left of a lockout of this address, or <c>null</c> when sign-in is open.</summary>
    public TimeSpan? LockedFor(string normalizedEmail)
    {
        if (!_failures.TryGetValue(Key(normalizedEmail), out var f))
            return null;
        lock (f)
        {
            var now = _time.GetUtcNow();
            return f.LockedUntil > now ? f.LockedUntil - now : null;
        }
    }

    /// <summary>Counts a failed sign-in; returns <c>true</c> when it starts a lockout.</summary>
    public bool RecordFailure(string normalizedEmail)
    {
        Sweep();
        var o = _options.Value;
        var window = TimeSpan.FromMinutes(Math.Max(0.1, o.LockoutWindowMinutes));
        var f = _failures.GetOrAdd(Key(normalizedEmail), _ => new Failures());
        lock (f)
        {
            var now = _time.GetUtcNow();
            if (now - f.WindowStart > window)
            {
                f.WindowStart = now;
                f.Count = 0;
            }
            f.Count++;
            if (f.Count >= Math.Max(1, o.MaxFailedLogins))
            {
                f.LockedUntil = now + window;
                f.Count = 0;
                f.WindowStart = now;
                return true;
            }
            return false;
        }
    }

    /// <summary>Forgets the failures of an address after a successful sign-in.</summary>
    public void Reset(string normalizedEmail) => _failures.TryRemove(Key(normalizedEmail), out _);

    /// <inheritdoc />
    public void Dispose()
    {
        _perAccount.Dispose();
        _emails.Dispose();
    }

    private static string Key(string normalizedEmail) => Secrets.Hash(normalizedEmail);

    private void Sweep()
    {
        if (Interlocked.Increment(ref _operations) % 1024 != 0)
            return;
        var now = _time.GetUtcNow();
        var window = TimeSpan.FromMinutes(Math.Max(0.1, _options.Value.LockoutWindowMinutes));
        foreach (var (key, f) in _failures)
        {
            bool stale;
            lock (f)
                stale = f.LockedUntil <= now && now - f.WindowStart > window;
            if (stale)
                _failures.TryRemove(key, out _);
        }
    }

    private sealed class Failures
    {
        public DateTimeOffset WindowStart = DateTimeOffset.MinValue;
        public int Count;
        public DateTimeOffset LockedUntil = DateTimeOffset.MinValue;
    }
}
