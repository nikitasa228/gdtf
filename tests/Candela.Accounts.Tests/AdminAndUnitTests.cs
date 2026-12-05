using Candela.Accounts.Admin;
using Candela.Accounts.Api;
using Candela.Accounts.Data;
using Candela.Accounts.Email;
using Candela.Accounts.Security;
using Candela.Accounts.Tests.Support;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Configuration;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Tests;

/// <summary>The owner's admin commands.</summary>
public sealed class AdminCliTests
{
    [Fact]
    public async Task Admin_lists_users_and_the_waiting_list_and_deletes_users()
    {
        using var factory = new AccountsFactory();
        var alice = Flows.NewEmail("alice");
        var bob = Flows.NewEmail("bob");
        using (var a = await Flows.SignedInAsync(factory, alice))
        {
            await a.PatchAsync("/api/me", new { name = "=HYPERLINK(\"x\")" });
            await a.PostAsync("/api/me/plan", new { plan = "pro", billing = "yearly" });
        }
        using (var b = factory.Client())
            await Flows.RegisterAsync(factory, b, bob, plan: "studio");

        var (code, output, _) = await RunAsync(factory, "users", "--csv");
        Assert.Equal(0, code);
        var lines = output.Trim().Split('\n');
        Assert.Equal("email,name,lang,verified,plan,created", lines[0].Trim());
        Assert.Equal(3, lines.Length);
        Assert.Contains(lines, l => l.StartsWith(alice + ",\"'=HYPERLINK(\"\"x\"\")\",en,yes,free,", StringComparison.Ordinal));
        Assert.Contains(lines, l => l.StartsWith(bob + ",Test User,en,no,free,", StringComparison.Ordinal));

        (code, output, _) = await RunAsync(factory, "waitlist", "--csv");
        Assert.Equal(0, code);
        Assert.Contains($"{alice},", output, StringComparison.Ordinal);
        Assert.Contains(",pro,yearly,", output, StringComparison.Ordinal);
        Assert.Contains(",studio,monthly,", output, StringComparison.Ordinal);

        (code, output, _) = await RunAsync(factory, "waitlist");
        Assert.Contains("pro: 1 (1 yearly)", output, StringComparison.Ordinal);

        (code, _, var error) = await RunAsync(factory, "delete-user", "nobody@example.com");
        Assert.Equal(1, code);
        Assert.Contains("No account", error, StringComparison.Ordinal);

        (code, output, _) = await RunAsync(factory, "delete-user", alice.ToUpperInvariant());
        Assert.Equal(0, code);
        Assert.False(await factory.DbAsync(db => db.Users.AnyAsync(u => u.NormalizedEmail == alice)));
        Assert.False(await factory.DbAsync(db => db.Waitlist.AnyAsync(w => w.PlanId == "pro")));

        var backup = Path.Combine(factory.Root, "backup", "accounts.db");
        (code, _, _) = await RunAsync(factory, "backup", backup);
        Assert.Equal(0, code);
        Assert.True(new FileInfo(backup).Length > 0);
        (code, _, error) = await RunAsync(factory, "backup", backup);
        Assert.Equal(1, code);

        (code, _, error) = await RunAsync(factory);
        Assert.Equal(2, code);
        Assert.Contains("Usage", error, StringComparison.Ordinal);
        (code, _, _) = await RunAsync(factory, "frobnicate");
        Assert.Equal(2, code);
    }

    private static async Task<(int Code, string Output, string Error)> RunAsync(AccountsFactory factory, params string[] args)
    {
        var output = new StringWriter();
        var error = new StringWriter();
        var code = await AdminCli.RunAsync(args, output, error, c => c.AddInMemoryCollection(factory.Settings));
        return (code, output.ToString(), error.ToString());
    }

    [Theory]
    [InlineData("plain", "plain")]
    [InlineData("a,b", "\"a,b\"")]
    [InlineData("say \"hi\"", "\"say \"\"hi\"\"\"")]
    [InlineData("=1+1", "'=1+1")]
    [InlineData("+7", "'+7")]
    [InlineData("-cmd", "'-cmd")]
    [InlineData("@SUM(A1)", "'@SUM(A1)")]
    public void Csv_fields_are_quoted_and_defused(string value, string expected) => Assert.Equal(expected, AdminCli.CsvField(value));
}

/// <summary>Validation, passwords, tokens and the email templates.</summary>
public sealed class UnitTests
{
    [Theory]
    [InlineData("user@example.com", true)]
    [InlineData("first.last+tag@sub.example.co.uk", true)]
    [InlineData("имя@пример.рф", true)]
    [InlineData("user@localhost", false)]
    [InlineData("user@example.c", false)]
    [InlineData(".user@example.com", false)]
    [InlineData("us..er@example.com", false)]
    [InlineData("user@-example.com", false)]
    [InlineData("user@example..com", false)]
    [InlineData("user@", false)]
    [InlineData("@example.com", false)]
    [InlineData("a\"b@example.com", false)]
    [InlineData("a\nb@example.com", false)]
    [InlineData("", false)]
    [InlineData(null, false)]
    public void Email_validation(string? email, bool valid) =>
        Assert.Equal(valid, Validation.TryNormalizeEmail(email, out _, out _));

    [Fact]
    public void Overlong_addresses_are_rejected()
    {
        Assert.False(Validation.TryNormalizeEmail(new string('a', 65) + "@example.com", out _, out _));
        Assert.False(Validation.TryNormalizeEmail("a@" + string.Join('.', Enumerable.Repeat(new string('b', 60), 5)) + ".com", out _, out _));
    }

    [Theory]
    [InlineData("correct-horse-battery", PasswordProblem.None)]
    [InlineData("Сложный-пароль-2026", PasswordProblem.None)]
    [InlineData("short", PasswordProblem.TooShort)]
    [InlineData("", PasswordProblem.TooShort)]
    [InlineData(null, PasswordProblem.TooShort)]
    [InlineData("1234567890", PasswordProblem.Common)]
    [InlineData("QWERTYUIOP", PasswordProblem.Common)]
    [InlineData("Password123!", PasswordProblem.Common)]
    [InlineData("2024-qwerty", PasswordProblem.Common)]
    [InlineData("aaaaaaaaaaaa", PasswordProblem.Common)]
    [InlineData("ababababab", PasswordProblem.Common)]
    [InlineData("abcdefghijkl", PasswordProblem.Common)]
    [InlineData("9876543210", PasswordProblem.Common)]
    [InlineData("1234567890-lighting-desk", PasswordProblem.None)]
    [InlineData("me@example.com", PasswordProblem.SameAsEmail)]
    public void Password_rules(string? password, PasswordProblem expected) =>
        Assert.Equal(expected, PasswordService.Check(password, "me@example.com"));

    [Fact]
    public void Password_length_is_capped()
    {
        Assert.Equal(PasswordProblem.TooLong, PasswordService.Check(new string('x', PasswordService.MaxLength + 1), null));
        Assert.Equal(PasswordProblem.None, PasswordService.Check(new string('x', 9) + "y-" + new string('z', 30), null));
    }

    [Fact]
    public void Hashes_verify_and_old_iteration_counts_ask_for_a_rehash()
    {
        var weak = new PasswordService(Options.Create(new AccountsOptions { PasswordHashIterations = 10_000 }));
        var strong = new PasswordService(Options.Create(new AccountsOptions { PasswordHashIterations = 20_000 }));
        var hash = weak.Hash("a-good-password-1");
        Assert.StartsWith("AQAAAA", hash, StringComparison.Ordinal); // Identity v3 format
        Assert.Equal(PasswordService.Outcome.Success, weak.Verify(hash, "a-good-password-1"));
        Assert.Equal(PasswordService.Outcome.Failed, weak.Verify(hash, "a-good-password-2"));
        Assert.Equal(PasswordService.Outcome.SuccessRehashNeeded, strong.Verify(hash, "a-good-password-1"));
        Assert.Equal(PasswordService.Outcome.Failed, weak.Verify(null, "a-good-password-1"));
        Assert.Equal(PasswordService.Outcome.Failed, weak.Verify("not a hash", "a-good-password-1"));
        Assert.NotEqual(hash, weak.Hash("a-good-password-1")); // salted
    }

    [Fact]
    public void Tokens_are_256_bit_and_url_safe()
    {
        var tokens = Enumerable.Range(0, 200).Select(_ => Secrets.NewToken()).ToList();
        Assert.Equal(200, tokens.Distinct().Count());
        Assert.All(tokens, t =>
        {
            Assert.Equal(43, t.Length); // 32 bytes in Base64 without padding
            Assert.True(Secrets.IsWellFormed(t));
            Assert.Equal(64, Secrets.Hash(t).Length);
        });
        Assert.False(Secrets.IsWellFormed(tokens[0] + "="));
        Assert.True(Secrets.FixedTimeEquals(tokens[0], tokens[0]));
        Assert.False(Secrets.FixedTimeEquals(tokens[0], tokens[1]));
        Assert.False(Secrets.FixedTimeEquals(tokens[0], null));
    }

    [Theory]
    [InlineData("ru")]
    [InlineData("en")]
    public void Every_template_exists_in_both_languages_with_working_links(string lang)
    {
        var templates = new EmailTemplates(Options.Create(new AccountsOptions { PublicBaseUrl = "https://candela.example/" }));
        var token = Secrets.NewToken();
        var messages = new[]
        {
            templates.Verify("a@example.com", lang, token),
            templates.AlreadyRegistered("a@example.com", "Аня", lang),
            templates.Reset("a@example.com", "Аня", lang, token),
            templates.PasswordChanged("a@example.com", "Аня", lang),
            templates.AccountDeleted("a@example.com", "Аня", lang),
        };
        Assert.Equal(5, messages.Select(m => m.Kind).Distinct().Count());
        Assert.All(messages, m =>
        {
            // The verification goes to an unconfirmed address: no name typed by whoever registered it.
            if (m.Kind == EmailTemplates.Kinds.Verify)
                Assert.DoesNotContain("Аня", m.Body, StringComparison.Ordinal);
            else
                Assert.Contains("Аня", m.Body, StringComparison.Ordinal);
            Assert.Equal(lang == "ru", m.Subject.Any(c => c is >= 'а' and <= 'я'));
            Assert.DoesNotContain("candela.example//", m.Body, StringComparison.Ordinal);
        });
        Assert.Contains($"https://candela.example/account/verify/#token={token}", messages[0].Body, StringComparison.Ordinal);
        Assert.Contains($"https://candela.example/account/reset/#token={token}", messages[2].Body, StringComparison.Ordinal);
        Assert.DoesNotContain("Аня", templates.Reset("a@example.com", null, lang, token).Body, StringComparison.Ordinal);
        Assert.DoesNotContain("Аня", templates.PasswordChanged("a@example.com", null, lang).Body, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Outbox_sender_writes_eml_files()
    {
        var dir = Path.Combine(Path.GetTempPath(), $"outbox-{Guid.NewGuid():N}");
        try
        {
            var services = new ServiceCollection().AddLogging().BuildServiceProvider();
            var env = new TestEnvironment(dir);
            var sender = new OutboxEmailSender(Options.Create(new AccountsOptions { DataDirectory = "data" }), env,
                services.GetRequiredService<Microsoft.Extensions.Logging.ILogger<OutboxEmailSender>>());
            await sender.SendAsync(new EmailMessage("a@example.com", "Тема", "Body https://x.example/#token=abc", "verify"), CancellationToken.None);
            var file = Assert.Single(Directory.GetFiles(Path.Combine(dir, "data", "outbox"), "*.eml"));
            var text = File.ReadAllText(file);
            Assert.Contains("To: a@example.com", text, StringComparison.Ordinal);
        }
        finally
        {
            if (Directory.Exists(dir))
                Directory.Delete(dir, true);
        }
    }

    [Fact]
    public async Task Cleanup_removes_expired_sessions_and_old_tokens()
    {
        using var factory = new AccountsFactory();
        using var client = await Flows.SignedInAsync(factory, Flows.NewEmail());
        factory.Time.Advance(TimeSpan.FromDays(40));
        var cleanup = factory.Services.GetRequiredService<CleanupService>();
        // The hourly timer runs on the same (fake) clock and may get there first; either way the rows go.
        await cleanup.RunOnceAsync(CancellationToken.None);
        Assert.Equal(0, await factory.DbAsync(db => db.Sessions.CountAsync()));
        Assert.Equal(0, await factory.DbAsync(db => db.EmailTokens.CountAsync()));
    }

    [Theory]
    [InlineData("user@example.com")]
    [InlineData("first.last+tag@sub.example.co.uk")]
    [InlineData("имя@пример.рф")]
    public void Every_valid_address_can_be_mailed(string address)
    {
        Assert.True(Validation.TryNormalizeEmail(address, out var email, out _));
        var mime = Mime.Build(new EmailMessage(email, "s", "b", "verify"), "Candela <no-reply@candela.example>");
        Assert.Single(mime.To.Mailboxes);
    }

    [Fact]
    public async Task A_failing_email_does_not_hold_up_the_others()
    {
        var queue = new EmailQueue();
        var sender = new FlakySender();
        var services = new ServiceCollection().AddLogging().BuildServiceProvider();
        using var dispatcher = new EmailDispatcher(queue, sender,
            services.GetRequiredService<Microsoft.Extensions.Logging.ILogger<EmailDispatcher>>());
        await dispatcher.StartAsync(CancellationToken.None);
        queue.Enqueue(new EmailMessage("bad@example.com", "s", "b", "verify"));
        queue.Enqueue(new EmailMessage("down@example.com", "s", "b", "verify"));
        queue.Enqueue(new EmailMessage("good@example.com", "s", "b", "verify"));
        var deadline = DateTime.UtcNow.AddSeconds(5);
        while (!sender.Sent.Contains("good@example.com") && DateTime.UtcNow < deadline)
            await Task.Delay(10);
        Assert.Contains("good@example.com", sender.Sent);
        Assert.Equal(1, sender.Attempts("bad@example.com"));
        await dispatcher.StopAsync(CancellationToken.None);
    }

    private sealed class FlakySender : IEmailSender
    {
        private readonly System.Collections.Concurrent.ConcurrentQueue<string> _tries = new();

        public System.Collections.Concurrent.ConcurrentBag<string> Sent { get; } = [];

        public int Attempts(string to) => _tries.Count(t => t == to);

        public Task SendAsync(EmailMessage message, CancellationToken cancellationToken)
        {
            _tries.Enqueue(message.To);
            return message.To switch
            {
                "bad@example.com" => throw new ArgumentException("cannot build"),
                "down@example.com" => throw new IOException("server down"),
                _ => Task.Run(() => Sent.Add(message.To), cancellationToken),
            };
        }
    }

    [Fact]
    public void Relative_paths_start_at_the_repository_root_or_the_base_directory()
    {
        var project = Path.Combine(AccountsFactory.RepositoryRoot, "src", "Candela.Accounts");
        var options = new AccountsOptions();
        Assert.Equal(AccountsFactory.PlansFile, options.ResolvePath("website/plans.json", project));
        var outside = Path.Combine(Path.GetTempPath(), $"app-{Guid.NewGuid():N}");
        Assert.Equal(Path.Combine(outside, "site"), options.ResolvePath("site", outside));
        options.BaseDirectory = "/srv/candela";
        Assert.Equal("/srv/candela/plans.json", options.ResolvePath("plans.json", project));
        Assert.Equal("/data", options.ResolvePath("/data", project));
    }

    [Fact]
    public void Relative_paths_start_at_the_site_bundle_root_without_a_solution_file()
    {
        // The site bundle (website/ + src/Candela.Accounts, no Candela.sln) run with 'dotnet run --project'.
        var bundle = Path.Combine(Path.GetTempPath(), $"bundle-{Guid.NewGuid():N}");
        var project = Path.Combine(bundle, "src", "Candela.Accounts");
        Directory.CreateDirectory(project);
        Directory.CreateDirectory(Path.Combine(bundle, "website"));
        File.WriteAllText(Path.Combine(bundle, "website", "plans.json"), "{}");
        try
        {
            var options = new AccountsOptions();
            Assert.Equal(Path.Combine(bundle, "website", "plans.json"), options.ResolvePath("website/plans.json", project));
            Assert.Equal(Path.Combine(bundle, "website", "dist"), options.ResolvePath("website/dist", project));
        }
        finally
        {
            Directory.Delete(bundle, recursive: true);
        }
    }

    [Fact]
    public async Task Healthcheck_command_reports_the_server_state()
    {
        var error = new StringWriter();
        Assert.Equal(2, await HealthProbe.RunAsync(["not a url"], error));
        Assert.Equal(1, await HealthProbe.RunAsync(["http://127.0.0.1:9/api/health"], error));
        Assert.Contains("did not answer", error.ToString(), StringComparison.Ordinal);
    }

    private sealed class TestEnvironment(string root) : Microsoft.Extensions.Hosting.IHostEnvironment
    {
        public string EnvironmentName { get; set; } = "Development";
        public string ApplicationName { get; set; } = "test";
        public string ContentRootPath { get; set; } = root;
        public Microsoft.Extensions.FileProviders.IFileProvider ContentRootFileProvider { get; set; } = new Microsoft.Extensions.FileProviders.NullFileProvider();
    }
}
