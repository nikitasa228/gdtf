using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Design;
using Microsoft.EntityFrameworkCore.Storage.ValueConversion;

namespace Candela.Accounts.Data;

/// <summary>The accounts database: users, sessions, email tokens, the waiting list and the audit log.</summary>
public sealed class AccountsDbContext(DbContextOptions<AccountsDbContext> options) : DbContext(options)
{
    /// <summary>Accounts.</summary>
    public DbSet<UserAccount> Users => Set<UserAccount>();

    /// <summary>Signed-in browsers.</summary>
    public DbSet<UserSession> Sessions => Set<UserSession>();

    /// <summary>Verification and reset tokens.</summary>
    public DbSet<EmailToken> EmailTokens => Set<EmailToken>();

    /// <summary>Waiting-list entries for paid plans.</summary>
    public DbSet<WaitlistEntry> Waitlist => Set<WaitlistEntry>();

    /// <summary>Security events.</summary>
    public DbSet<AuditEvent> AuditLog => Set<AuditEvent>();

    /// <inheritdoc />
    protected override void ConfigureConventions(ModelConfigurationBuilder configurationBuilder)
    {
        // Every time is stored as UTC; SQLite returns them without a kind, so mark them UTC on the way back.
        configurationBuilder.Properties<DateTime>().HaveConversion<UtcConverter>();
        configurationBuilder.Properties<DateTime?>().HaveConversion<UtcConverter>();
    }

    /// <inheritdoc />
    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<UserAccount>(e =>
        {
            e.ToTable("users");
            e.HasKey(u => u.Id);
            e.Property(u => u.Id).HasMaxLength(32);
            e.Property(u => u.Email).HasMaxLength(254).IsRequired();
            e.Property(u => u.NormalizedEmail).HasMaxLength(254).IsRequired();
            e.HasIndex(u => u.NormalizedEmail).IsUnique();
            e.Property(u => u.Name).HasMaxLength(100).IsRequired();
            e.Property(u => u.Lang).HasMaxLength(2).IsRequired();
            e.Property(u => u.PasswordHash).HasMaxLength(200).IsRequired();
            e.Property(u => u.PlanId).HasMaxLength(32).IsRequired();
            e.Property(u => u.Billing).HasMaxLength(16);
        });
        modelBuilder.Entity<UserSession>(e =>
        {
            e.ToTable("sessions");
            e.HasKey(s => s.IdHash);
            e.Property(s => s.IdHash).HasMaxLength(64);
            e.Property(s => s.UserAgent).HasMaxLength(200);
            e.HasOne(s => s.User).WithMany(u => u.Sessions).HasForeignKey(s => s.UserId).OnDelete(DeleteBehavior.Cascade);
            e.HasIndex(s => s.UserId);
            e.HasIndex(s => s.ExpiresAt);
        });
        modelBuilder.Entity<EmailToken>(e =>
        {
            e.ToTable("email_tokens");
            e.HasKey(t => t.TokenHash);
            e.Property(t => t.TokenHash).HasMaxLength(64);
            e.Property(t => t.Purpose).HasConversion<int>();
            e.HasOne(t => t.User).WithMany(u => u.Tokens).HasForeignKey(t => t.UserId).OnDelete(DeleteBehavior.Cascade);
            e.HasIndex(t => new { t.UserId, t.Purpose });
            e.HasIndex(t => t.ExpiresAt);
        });
        modelBuilder.Entity<WaitlistEntry>(e =>
        {
            e.ToTable("waitlist_entries");
            e.HasKey(w => w.Id);
            e.Property(w => w.PlanId).HasMaxLength(32).IsRequired();
            e.Property(w => w.Billing).HasMaxLength(16).IsRequired();
            e.HasOne(w => w.User).WithMany(u => u.Waitlist).HasForeignKey(w => w.UserId).OnDelete(DeleteBehavior.Cascade);
            e.HasIndex(w => new { w.UserId, w.PlanId }).IsUnique();
        });
        modelBuilder.Entity<AuditEvent>(e =>
        {
            e.ToTable("audit_log");
            e.HasKey(a => a.Id);
            e.Property(a => a.Event).HasMaxLength(40).IsRequired();
            e.Property(a => a.UserId).HasMaxLength(32);
            e.Property(a => a.Ip).HasMaxLength(45);
            e.Property(a => a.Detail).HasMaxLength(200);
            e.HasIndex(a => a.UserId);
            e.HasIndex(a => a.At);
        });
    }
}

/// <summary>Stores <see cref="DateTime"/> values as UTC and reads them back with <see cref="DateTimeKind.Utc"/>.</summary>
internal sealed class UtcConverter() : ValueConverter<DateTime, DateTime>(
    v => v.Kind == DateTimeKind.Utc ? v : v.ToUniversalTime(),
    v => DateTime.SpecifyKind(v, DateTimeKind.Utc));

/// <summary>Lets <c>dotnet ef migrations add</c> create the context without starting the server.</summary>
public sealed class AccountsDbContextDesignFactory : IDesignTimeDbContextFactory<AccountsDbContext>
{
    /// <inheritdoc />
    public AccountsDbContext CreateDbContext(string[] args) =>
        new(new DbContextOptionsBuilder<AccountsDbContext>().UseSqlite("Data Source=design.db").Options);
}
