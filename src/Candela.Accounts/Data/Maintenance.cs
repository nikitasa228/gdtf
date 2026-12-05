using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Data;

/// <summary>Creates the data folder and applies the database migrations when the server starts.</summary>
public sealed class DatabaseInitializer(IServiceProvider services, IOptions<AccountsOptions> options, IHostEnvironment env) : IHostedService
{
    /// <inheritdoc />
    public async Task StartAsync(CancellationToken cancellationToken)
    {
        Directory.CreateDirectory(options.Value.ResolvePath(options.Value.DataDirectory, env.ContentRootPath));
        await using var scope = services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AccountsDbContext>();
        await db.Database.MigrateAsync(cancellationToken);
        if (db.Database.IsSqlite())
        {
            // Write-ahead logging lets readers work while a request writes; it is a property of the database file.
            await db.Database.ExecuteSqlRawAsync("PRAGMA journal_mode=WAL;", cancellationToken);
        }
    }

    /// <inheritdoc />
    public Task StopAsync(CancellationToken cancellationToken) => Task.CompletedTask;
}

/// <summary>Removes expired sessions and tokens and old audit entries once an hour.</summary>
public sealed class CleanupService(
    IServiceProvider services, TimeProvider time, IOptions<AccountsOptions> options, ILogger<CleanupService> logger) : BackgroundService
{
    /// <summary>Runs one cleanup pass; returns the number of rows removed.</summary>
    public async Task<int> RunOnceAsync(CancellationToken cancellationToken)
    {
        await using var scope = services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AccountsDbContext>();
        var now = time.GetUtcNow().UtcDateTime;
        var tokensBefore = now - TimeSpan.FromDays(7);
        var auditBefore = now - TimeSpan.FromDays(Math.Max(1, options.Value.AuditRetentionDays));
        var removed = await db.Sessions.Where(s => s.ExpiresAt <= now).ExecuteDeleteAsync(cancellationToken);
        removed += await db.EmailTokens.Where(t => t.ExpiresAt <= tokensBefore).ExecuteDeleteAsync(cancellationToken);
        removed += await db.AuditLog.Where(a => a.At <= auditBefore).ExecuteDeleteAsync(cancellationToken);
        return removed;
    }

    /// <inheritdoc />
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        using var timer = new PeriodicTimer(TimeSpan.FromHours(1), time);
        do
        {
            try
            {
                var removed = await RunOnceAsync(stoppingToken);
                if (removed > 0)
                    logger.LogInformation("Cleanup removed {Rows} expired rows.", removed);
            }
            catch (Exception e) when (e is not OperationCanceledException)
            {
                logger.LogWarning(e, "Cleanup failed; retrying in an hour.");
            }
        }
        while (await timer.WaitForNextTickAsync(stoppingToken));
    }
}
