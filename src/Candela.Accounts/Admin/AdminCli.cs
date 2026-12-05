using System.Text;
using Candela.Accounts.Api;
using Candela.Accounts.Data;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;

namespace Candela.Accounts.Admin;

/// <summary>
/// The owner's commands: <c>candela-accounts admin users|waitlist [--csv]</c>, <c>admin delete-user &lt;email&gt;</c>,
/// <c>admin backup &lt;file&gt;</c>. They read the same configuration as the server (appsettings.json, environment
/// variables) and work on the same database; there is no web admin.
/// </summary>
public static class AdminCli
{
    private const string Usage = """
        Usage: candela-accounts admin <command>

          users [--csv]          list accounts (email, name, language, verified, plan, created)
          waitlist [--csv]       list the waiting lists of paid plans (email, name, language, plan, billing, joined)
          delete-user <email>    delete an account and all its data
          backup <file>          write a consistent copy of the SQLite database to <file>
        """;

    /// <summary>Runs an admin command (the arguments after <c>admin</c>); returns the process exit code.</summary>
    public static async Task<int> RunAsync(string[] args, TextWriter output, TextWriter error, Action<IConfigurationBuilder>? configure = null)
    {
        if (args.Length == 0 || args[0] is "help" or "--help" or "-h")
        {
            (args.Length == 0 ? error : output).WriteLine(Usage);
            return args.Length == 0 ? 2 : 0;
        }

        var builder = WebApplication.CreateBuilder(new WebApplicationOptions { Args = [] });
        configure?.Invoke(builder.Configuration);
        builder.Logging.ClearProviders();
        AccountsApplication.AddServices(builder.Services, builder.Configuration);
        await using var app = builder.Build();
        await app.Services.GetServices<IHostedService>().OfType<DatabaseInitializer>().Single().StartAsync(CancellationToken.None);
        await using var scope = app.Services.CreateAsyncScope();
        var db = scope.ServiceProvider.GetRequiredService<AccountsDbContext>();
        var csv = args.Contains("--csv");
        try
        {
            switch (args[0])
            {
                case "users":
                    await ListUsersAsync(db, output, csv);
                    return 0;
                case "waitlist":
                    await ListWaitlistAsync(db, output, csv);
                    return 0;
                case "delete-user" when args.Length == 2:
                    return await DeleteUserAsync(db, args[1], output, error);
                case "backup" when args.Length == 2:
                    return Backup(db, args[1], output, error);
                default:
                    error.WriteLine(Usage);
                    return 2;
            }
        }
        catch (Exception e) when (e is DbUpdateException or SqliteException or IOException or UnauthorizedAccessException)
        {
            error.WriteLine($"Error: {e.Message}");
            return 1;
        }
    }

    private static async Task ListUsersAsync(AccountsDbContext db, TextWriter output, bool csv)
    {
        var users = await db.Users.AsNoTracking().OrderBy(u => u.CreatedAt).ToListAsync();
        var rows = users.Select(u => new[]
        {
            u.Email, u.Name, u.Lang, u.EmailVerifiedAt is null ? "no" : "yes", u.PlanId + (u.Billing is null ? "" : "/" + u.Billing),
            UserDto.Iso(u.CreatedAt),
        });
        Write(output, csv, ["email", "name", "lang", "verified", "plan", "created"], rows);
        if (!csv)
            output.WriteLine($"{users.Count} account(s).");
    }

    private static async Task ListWaitlistAsync(AccountsDbContext db, TextWriter output, bool csv)
    {
        var entries = await db.Waitlist.AsNoTracking().Include(w => w.User)
            .OrderBy(w => w.PlanId).ThenBy(w => w.CreatedAt).ToListAsync();
        var rows = entries.Select(w => new[]
        {
            w.User!.Email, w.User.Name, w.User.Lang, w.User.EmailVerifiedAt is null ? "no" : "yes", w.PlanId, w.Billing,
            UserDto.Iso(w.CreatedAt),
        });
        Write(output, csv, ["email", "name", "lang", "verified", "plan", "billing", "joined"], rows);
        if (!csv)
        {
            foreach (var g in entries.GroupBy(w => w.PlanId))
                output.WriteLine($"{g.Key}: {g.Count()} ({g.Count(w => w.Billing == "yearly")} yearly)");
        }
    }

    private static async Task<int> DeleteUserAsync(AccountsDbContext db, string email, TextWriter output, TextWriter error)
    {
        var normalized = email.Trim().ToLowerInvariant();
        var user = await db.Users.FirstOrDefaultAsync(u => u.NormalizedEmail == normalized);
        if (user is null)
        {
            error.WriteLine($"No account with the address '{email}'.");
            return 1;
        }
        var id = user.Id;
        await using var tx = await db.Database.BeginTransactionAsync();
        await db.AuditLog.Where(a => a.UserId == id).ExecuteDeleteAsync();
        await db.Sessions.Where(s => s.UserId == id).ExecuteDeleteAsync();
        await db.EmailTokens.Where(t => t.UserId == id).ExecuteDeleteAsync();
        await db.Waitlist.Where(w => w.UserId == id).ExecuteDeleteAsync();
        await db.Users.Where(u => u.Id == id).ExecuteDeleteAsync();
        db.ChangeTracker.Clear();
        db.AuditLog.Add(new AuditEvent { At = DateTime.UtcNow, Event = "account_deleted", Detail = "admin" });
        await db.SaveChangesAsync();
        await tx.CommitAsync();
        output.WriteLine($"Deleted the account '{user.Email}' and all its data.");
        return 0;
    }

    private static int Backup(AccountsDbContext db, string file, TextWriter output, TextWriter error)
    {
        if (!db.Database.IsSqlite())
        {
            error.WriteLine("backup works with the SQLite database only.");
            return 1;
        }
        var target = Path.GetFullPath(file);
        if (File.Exists(target))
        {
            error.WriteLine($"'{target}' exists; choose a new file name.");
            return 1;
        }
        Directory.CreateDirectory(Path.GetDirectoryName(target)!);
        using var source = new SqliteConnection(db.Database.GetConnectionString());
        using var destination = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = target, Pooling = false }.ToString());
        source.Open();
        destination.Open();
        source.BackupDatabase(destination);
        output.WriteLine($"Backup written to {target}.");
        return 0;
    }

    private static void Write(TextWriter output, bool csv, string[] header, IEnumerable<string[]> rows)
    {
        var all = new List<string[]> { header };
        all.AddRange(rows);
        if (csv)
        {
            foreach (var row in all)
                output.WriteLine(string.Join(',', row.Select(CsvField)));
            return;
        }
        var widths = Enumerable.Range(0, header.Length).Select(i => all.Max(r => r[i].Length)).ToArray();
        foreach (var row in all)
            output.WriteLine(string.Join("  ", row.Select((v, i) => v.PadRight(widths[i]))).TrimEnd());
    }

    /// <summary>
    /// One CSV field (RFC 4180 quoting). A value that a spreadsheet would run as a formula (starting with = + - @, tab
    /// or carriage return) gets a leading apostrophe, because names are typed by users.
    /// </summary>
    public static string CsvField(string value)
    {
        if (value.Length > 0 && value[0] is '=' or '+' or '-' or '@' or '\t' or '\r')
            value = "'" + value;
        if (value.IndexOfAny([',', '"', '\n', '\r']) < 0)
            return value;
        var sb = new StringBuilder("\"");
        sb.Append(value.Replace("\"", "\"\"", StringComparison.Ordinal));
        return sb.Append('"').ToString();
    }
}
