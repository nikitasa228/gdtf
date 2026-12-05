using System.Threading.Channels;
using MailKit.Net.Smtp;
using MailKit.Security;
using Microsoft.Extensions.Options;
using MimeKit;

namespace Candela.Accounts.Email;

/// <summary>An email ready to send: one recipient, plain text.</summary>
/// <param name="To">Recipient address.</param>
/// <param name="Subject">Subject line.</param>
/// <param name="Body">Plain-text body.</param>
/// <param name="Kind">Template name (<c>verify</c>, <c>reset</c>…), for logs and tests.</param>
public sealed record EmailMessage(string To, string Subject, string Body, string Kind);

/// <summary>Delivers emails.</summary>
public interface IEmailSender
{
    /// <summary>Sends one message; throws when it cannot be delivered.</summary>
    Task SendAsync(EmailMessage message, CancellationToken cancellationToken);
}

/// <summary>Builds the MIME message shared by the SMTP sender and the development outbox.</summary>
internal static class Mime
{
    public static MimeMessage Build(EmailMessage message, string from)
    {
        var mime = new MimeMessage();
        mime.From.Add(MailboxAddress.Parse(from));
        mime.To.Add(MailboxAddress.Parse(message.To));
        mime.Subject = message.Subject;
        mime.Body = new TextPart("plain") { Text = message.Body };
        return mime;
    }
}

/// <summary>Sends through an SMTP server with MailKit (host, port, TLS mode and credentials from configuration).</summary>
public sealed class SmtpEmailSender(IOptions<AccountsOptions> options) : IEmailSender
{
    /// <inheritdoc />
    public async Task SendAsync(EmailMessage message, CancellationToken cancellationToken)
    {
        var o = options.Value.Email;
        var mime = Mime.Build(message, o.From);
        var tls = o.SmtpTls.Trim().ToLowerInvariant() switch
        {
            "none" => SecureSocketOptions.None,
            "tls" or "ssl" or "implicit" => SecureSocketOptions.SslOnConnect,
            "auto" => SecureSocketOptions.Auto,
            _ => SecureSocketOptions.StartTls,
        };
        using var client = new SmtpClient { Timeout = 30_000 };
        await client.ConnectAsync(o.SmtpHost, o.SmtpPort, tls, cancellationToken);
        if (!string.IsNullOrEmpty(o.SmtpUser))
            await client.AuthenticateAsync(o.SmtpUser, o.SmtpPassword, cancellationToken);
        await client.SendAsync(mime, cancellationToken);
        await client.DisconnectAsync(true, cancellationToken);
    }
}

/// <summary>
/// Development sender: writes each message as an .eml file into <c>outbox/</c> of the data folder and logs where it
/// is and the links it holds, so a local sign-up can be finished without a mail server.
/// </summary>
public sealed class OutboxEmailSender(IOptions<AccountsOptions> options, IHostEnvironment env, ILogger<OutboxEmailSender> logger)
    : IEmailSender
{
    /// <summary>The folder the .eml files go to.</summary>
    public string OutboxDirectory =>
        Path.Combine(options.Value.ResolvePath(options.Value.DataDirectory, env.ContentRootPath), "outbox");

    /// <inheritdoc />
    public async Task SendAsync(EmailMessage message, CancellationToken cancellationToken)
    {
        Directory.CreateDirectory(OutboxDirectory);
        var name = $"{DateTime.UtcNow:yyyyMMdd-HHmmss-fff}-{message.Kind}-{Guid.NewGuid():N}.eml";
        var path = Path.Combine(OutboxDirectory, name);
        await Mime.Build(message, options.Value.Email.From).WriteToAsync(path, cancellationToken);
        if (!env.IsDevelopment())
        {
            // Outside development the links are secrets: they stay in the file.
            logger.LogWarning("Mail outbox: '{Kind}' email written to {Path} (no SMTP server configured).", message.Kind, path);
            return;
        }
        var links = string.Join(" ", message.Body.Split((char[])['\n', ' '], StringSplitOptions.RemoveEmptyEntries)
            .Where(w => w.StartsWith("http://", StringComparison.Ordinal) || w.StartsWith("https://", StringComparison.Ordinal)));
        // Development only: the outbox exists so that the developer can follow these links.
        logger.LogInformation("Mail outbox: '{Kind}' email written to {Path}. Links: {Links}", message.Kind, path, links);
    }
}

/// <summary>
/// Emails waiting to be sent. Requests only enqueue, so that an answer takes the same time whether or not an email is
/// sent (no account enumeration by timing) and a slow mail server never blocks a request.
/// </summary>
public sealed class EmailQueue
{
    private readonly Channel<EmailMessage> _channel =
        Channel.CreateBounded<EmailMessage>(new BoundedChannelOptions(10_000) { FullMode = BoundedChannelFullMode.DropOldest });

    /// <summary>Queues a message.</summary>
    public void Enqueue(EmailMessage message) => _channel.Writer.TryWrite(message);

    internal ChannelReader<EmailMessage> Reader => _channel.Reader;
}

/// <summary>Sends queued emails in the background, retrying a failed delivery a few times.</summary>
public sealed class EmailDispatcher(EmailQueue queue, IEmailSender sender, ILogger<EmailDispatcher> logger) : BackgroundService
{
    private static readonly TimeSpan[] RetryDelays = [TimeSpan.FromSeconds(5), TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(2)];

    /// <inheritdoc />
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        await foreach (var message in queue.Reader.ReadAllAsync(stoppingToken))
        {
            for (var attempt = 0; ; attempt++)
            {
                try
                {
                    await sender.SendAsync(message, stoppingToken);
                    break;
                }
                catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
                {
                    return;
                }
                catch (Exception e)
                {
                    if (attempt >= RetryDelays.Length)
                    {
                        // The recipient is personal data and the body holds a token: log neither.
                        logger.LogError(e, "Giving up on a '{Kind}' email after {Attempts} attempts.", message.Kind, attempt + 1);
                        break;
                    }
                    logger.LogWarning("Sending a '{Kind}' email failed ({Error}); retrying.", message.Kind, e.Message);
                    await Task.Delay(RetryDelays[attempt], stoppingToken);
                }
            }
        }
    }
}
