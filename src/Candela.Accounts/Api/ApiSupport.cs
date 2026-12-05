using System.Text.Json;
using System.Text.Json.Serialization;
using Candela.Accounts.Data;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Api;

/// <summary>The error body of every failed API call: <c>{"error": "&lt;code&gt;", "message"?: "…"}</c>.</summary>
/// <param name="Error">Stable machine-readable code, e.g. <c>weak_password</c>.</param>
/// <param name="Message">Optional English explanation.</param>
public sealed record ApiError(
    [property: JsonPropertyName("error")] string Error,
    [property: JsonPropertyName("message"), JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingNull)] string? Message = null);

/// <summary>The user as the API returns it.</summary>
public sealed record UserDto(
    string Id,
    string Email,
    string Name,
    string Lang,
    bool EmailVerified,
    string CreatedAt,
    PlanDto Plan,
    IReadOnlyList<WaitlistDto> Waitlist)
{
    /// <summary>Maps an account (with its waiting list loaded).</summary>
    public static UserDto From(UserAccount u) => new(
        u.Id,
        u.Email,
        u.Name,
        u.Lang,
        u.EmailVerifiedAt is not null,
        Iso(u.CreatedAt),
        new PlanDto(u.PlanId, u.Billing),
        u.Waitlist.OrderBy(w => w.CreatedAt).Select(w => new WaitlistDto(w.PlanId, w.Billing, Iso(w.CreatedAt))).ToList());

    /// <summary>ISO 8601 UTC with second precision, e.g. <c>2026-12-05T10:00:00Z</c>.</summary>
    public static string Iso(DateTime t) =>
        DateTime.SpecifyKind(t, DateTimeKind.Utc).ToString("yyyy-MM-dd'T'HH:mm:ss'Z'", System.Globalization.CultureInfo.InvariantCulture);
}

/// <summary>The active plan: <c>{"id", "billing"}</c>; billing is <c>null</c> for the free plan.</summary>
public sealed record PlanDto(string Id, string? Billing);

/// <summary>A waiting-list entry: <c>{"plan", "billing", "createdAt"}</c>.</summary>
public sealed record WaitlistDto(string Plan, string Billing, string CreatedAt);

/// <summary>Helpers shared by the API endpoints.</summary>
public static class ApiKit
{
    /// <summary>JSON options of request bodies: camelCase or any case, numbers only as numbers.</summary>
    public static readonly JsonSerializerOptions RequestJson = new(JsonSerializerDefaults.Web)
    {
        AllowTrailingCommas = false,
        ReadCommentHandling = JsonCommentHandling.Disallow,
        MaxDepth = 8,
    };

    /// <summary>An error response.</summary>
    public static IResult Error(int status, string code, string? message = null) =>
        Results.Json(new ApiError(code, message), statusCode: status);

    /// <summary>The <c>{"user": …}</c> response.</summary>
    public static IResult User(UserAccount user) => Results.Json(new { user = UserDto.From(user) });

    /// <summary>
    /// Reads a JSON request body of at most <see cref="AccountsOptions.MaxRequestBodyBytes"/> bytes. On failure
    /// <c>Error</c> of the result holds the response: 413 <c>payload_too_large</c> or 400 <c>invalid_request</c>.
    /// </summary>
    public static async Task<(T? Body, IResult? Error)> ReadAsync<T>(HttpContext context) where T : class
    {
        var max = context.RequestServices.GetRequiredService<IOptions<AccountsOptions>>().Value.MaxRequestBodyBytes;
        if (context.Request.ContentLength > max)
            return (null, Error(StatusCodes.Status413PayloadTooLarge, "payload_too_large", "The request body is too large."));
        using var buffer = new MemoryStream();
        var chunk = new byte[4096];
        int read;
        try
        {
            while ((read = await context.Request.Body.ReadAsync(chunk, context.RequestAborted)) > 0)
            {
                if (buffer.Length + read > max)
                    return (null, Error(StatusCodes.Status413PayloadTooLarge, "payload_too_large", "The request body is too large."));
                buffer.Write(chunk, 0, read);
            }
        }
        catch (BadHttpRequestException e) when (e.StatusCode == StatusCodes.Status413PayloadTooLarge)
        {
            return (null, Error(StatusCodes.Status413PayloadTooLarge, "payload_too_large", "The request body is too large."));
        }
        if (buffer.Length == 0)
            return (null, Error(StatusCodes.Status400BadRequest, "invalid_request", "A JSON body is required."));
        try
        {
            var body = JsonSerializer.Deserialize<T>(buffer.GetBuffer().AsSpan(0, (int)buffer.Length), RequestJson);
            return body is null
                ? (null, Error(StatusCodes.Status400BadRequest, "invalid_request", "A JSON object is required."))
                : (body, null);
        }
        catch (JsonException)
        {
            return (null, Error(StatusCodes.Status400BadRequest, "invalid_request", "The body is not valid JSON of the expected shape."));
        }
    }

    /// <summary>The client's IP address as text (after trusted forwarded headers), or <c>null</c>.</summary>
    public static string? ClientIp(HttpContext context) => context.Connection.RemoteIpAddress?.ToString();

    /// <summary>Adds a security event to the context (saved with the caller's next <c>SaveChangesAsync</c>).</summary>
    public static void Audit(AccountsDbContext db, HttpContext context, TimeProvider time, string evt, string? userId, string? detail = null) =>
        db.AuditLog.Add(new AuditEvent
        {
            At = time.GetUtcNow().UtcDateTime,
            Event = evt,
            UserId = userId,
            Ip = ClientIp(context),
            Detail = detail is { Length: > 200 } ? detail[..200] : detail,
        });
}
