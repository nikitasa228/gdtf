using Candela.Accounts.Data;
using Candela.Accounts.Email;
using Candela.Accounts.Plans;
using Candela.Accounts.Security;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Api;

/// <summary>Body of <c>POST /api/auth/register</c>.</summary>
public sealed class RegisterRequest
{
    /// <summary>Email address.</summary>
    public string? Email { get; set; }

    /// <summary>New password.</summary>
    public string? Password { get; set; }

    /// <summary>Display name.</summary>
    public string? Name { get; set; }

    /// <summary><c>ru</c> or <c>en</c> (default <c>en</c>).</summary>
    public string? Lang { get; set; }

    /// <summary>Plan chosen on the pricing page (default <c>free</c>).</summary>
    public string? Plan { get; set; }

    /// <summary>Billing period for a paid plan (default <c>monthly</c>).</summary>
    public string? Billing { get; set; }

    /// <summary>Must be <c>true</c>.</summary>
    public bool? AcceptTerms { get; set; }
}

/// <summary>Body with a single token.</summary>
public sealed class TokenRequest
{
    /// <summary>The token from the email link.</summary>
    public string? Token { get; set; }
}

/// <summary>Body with a single email address.</summary>
public sealed class EmailRequest
{
    /// <summary>Email address.</summary>
    public string? Email { get; set; }
}

/// <summary>Body of <c>POST /api/auth/login</c>.</summary>
public sealed class LoginRequest
{
    /// <summary>Email address.</summary>
    public string? Email { get; set; }

    /// <summary>Password.</summary>
    public string? Password { get; set; }

    /// <summary>Keep the session after the browser closes.</summary>
    public bool? Remember { get; set; }
}

/// <summary>Body of <c>POST /api/auth/reset</c>.</summary>
public sealed class ResetRequest
{
    /// <summary>The token from the email link.</summary>
    public string? Token { get; set; }

    /// <summary>New password.</summary>
    public string? Password { get; set; }
}

/// <summary>Registration, email verification, sign-in and password reset (<c>/api/auth/*</c>).</summary>
public static class AuthEndpoints
{
    /// <summary>Name of the per-IP rate-limit policy of the auth endpoints.</summary>
    public const string RateLimitPolicy = "auth";

    private static readonly object VerificationSent = new { status = "verification_sent" };
    private static readonly object Accepted = new { status = "accepted" };

    /// <summary>Maps the endpoints.</summary>
    public static void MapAuthEndpoints(this IEndpointRouteBuilder app)
    {
        var auth = app.MapGroup("/api/auth").RequireRateLimiting(RateLimitPolicy);
        auth.MapPost("/register", RegisterAsync);
        auth.MapPost("/verify", VerifyAsync);
        auth.MapPost("/resend", ResendAsync);
        auth.MapPost("/login", LoginAsync);
        auth.MapPost("/logout", LogoutAsync).DisableRateLimiting();
        auth.MapPost("/forgot", ForgotAsync);
        auth.MapPost("/reset", ResetAsync);
    }

    internal static IResult WeakPassword(PasswordProblem problem) =>
        ApiKit.Error(StatusCodes.Status400BadRequest, "weak_password", PasswordService.Describe(problem));

    internal static IResult RateLimited(HttpContext context, TimeSpan? retryAfter)
    {
        if (retryAfter is { } r)
            context.Response.Headers.RetryAfter = Math.Max(1, (int)Math.Ceiling(r.TotalSeconds)).ToString(System.Globalization.CultureInfo.InvariantCulture);
        return ApiKit.Error(StatusCodes.Status429TooManyRequests, "rate_limited", "Too many attempts; try again later.");
    }

    private static async Task<IResult> RegisterAsync(
        HttpContext context, AccountsDbContext db, PasswordService passwords, PlanCatalog plans, AccountThrottle throttle,
        EmailQueue mail, EmailTemplates templates, TokenIssuer tokens, TimeProvider time)
    {
        var (body, error) = await ApiKit.ReadAsync<RegisterRequest>(context);
        if (body is null)
            return error!;
        if (!Validation.TryNormalizeEmail(body.Email, out var email, out var normalized))
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_email", "The email address is not valid.");
        if (PasswordService.Check(body.Password, email) is not PasswordProblem.None and var problem)
            return WeakPassword(problem);
        var name = Validation.NormalizeName(body.Name, out var tooLong, out var badName);
        if (name is null)
            return ApiKit.Error(StatusCodes.Status400BadRequest, "name_required", "A name is required.");
        if (tooLong || badName)
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_request",
                $"The name must be at most {Validation.MaxNameLength} printable characters.");
        if (body.AcceptTerms != true)
            return ApiKit.Error(StatusCodes.Status400BadRequest, "terms_required", "The terms must be accepted.");
        var lang = body.Lang ?? "en";
        if (!Validation.IsLang(lang))
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_request", "'lang' must be \"ru\" or \"en\".");
        var plan = plans.Find(body.Plan ?? PlanCatalog.FreePlanId);
        if (plan is null)
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_plan", "Unknown plan.");
        var billing = body.Billing ?? Billing.Monthly;
        if (!Billing.IsValid(billing))
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_request", "'billing' must be \"monthly\" or \"yearly\".");
        if (!throttle.TryAcquire(normalized))
            return RateLimited(context, TimeSpan.FromMinutes(1));

        // Hash in every case, so that the answer takes as long for a registered address as for a new one.
        var hash = passwords.Hash(body.Password!);
        var now = time.GetUtcNow().UtcDateTime;
        var existing = await db.Users.Include(u => u.Waitlist).FirstOrDefaultAsync(u => u.NormalizedEmail == normalized, context.RequestAborted);
        var registration = new Registration(hash, name, lang, plan, billing);
        if (existing is not null)
        {
            await NotifyExistingAsync(context, db, existing, registration, throttle, mail, templates, tokens, time);
            return Results.Json(VerificationSent, statusCode: StatusCodes.Status202Accepted);
        }

        var user = new UserAccount
        {
            Id = Secrets.NewId(),
            Email = email,
            NormalizedEmail = normalized,
            Name = name,
            Lang = lang,
            PasswordHash = hash,
            CreatedAt = now,
            UpdatedAt = now,
            PlanId = PlanCatalog.FreePlanId,
        };
        if (plan.IsPaid)
            user.Waitlist.Add(new WaitlistEntry { PlanId = plan.Id, Billing = billing, CreatedAt = now, UpdatedAt = now });
        db.Users.Add(user);
        var token = tokens.Issue(user, EmailTokenPurpose.Verify);
        ApiKit.Audit(db, context, time, "register", user.Id, plan.IsPaid ? $"waitlist {plan.Id}/{billing}" : null);
        try
        {
            await db.SaveChangesAsync(context.RequestAborted);
        }
        catch (DbUpdateException)
        {
            // The same address registered in parallel: answer as for an existing account.
            db.ChangeTracker.Clear();
            existing = await db.Users.Include(u => u.Waitlist).FirstOrDefaultAsync(u => u.NormalizedEmail == normalized, context.RequestAborted);
            if (existing is not null)
                await NotifyExistingAsync(context, db, existing, registration, throttle, mail, templates, tokens, time);
            return Results.Json(VerificationSent, statusCode: StatusCodes.Status202Accepted);
        }
        if (throttle.TryAcquireEmail(normalized))
            mail.Enqueue(templates.Verify(user.Email, user.Lang, token));
        return Results.Json(VerificationSent, statusCode: StatusCodes.Status202Accepted);
    }

    // What a registration asked for: applied to an existing address only while it is unconfirmed.
    private sealed record Registration(string PasswordHash, string Name, string Lang, PlanInfo Plan, string Billing);

    // A verified account gets "you already have an account" and stays as it is. An unverified one takes the details of
    // the newest registration (password included) and gets a fresh verification link; the older links stop working.
    // Otherwise whoever registered someone else's address first would know the password of the account that the
    // owner later confirms (pre-registration takeover).
    private static async Task NotifyExistingAsync(
        HttpContext context, AccountsDbContext db, UserAccount existing, Registration registration, AccountThrottle throttle,
        EmailQueue mail, EmailTemplates templates, TokenIssuer tokens, TimeProvider time)
    {
        if (existing.EmailVerifiedAt is not null)
        {
            ApiKit.Audit(db, context, time, "register_existing", existing.Id);
            await db.SaveChangesAsync(context.RequestAborted);
            if (throttle.TryAcquireEmail(existing.NormalizedEmail))
                mail.Enqueue(templates.AlreadyRegistered(existing.Email, existing.Name, existing.Lang));
            return;
        }
        var now = time.GetUtcNow().UtcDateTime;
        existing.PasswordHash = registration.PasswordHash;
        existing.Name = registration.Name;
        existing.Lang = registration.Lang;
        existing.UpdatedAt = now;
        var wanted = registration.Plan.IsPaid ? registration.Plan.Id : null;
        existing.Waitlist.RemoveAll(w => w.PlanId != wanted);
        if (wanted is not null)
        {
            if (existing.Waitlist.FirstOrDefault() is { } entry)
            {
                entry.Billing = registration.Billing;
                entry.UpdatedAt = now;
            }
            else
            {
                existing.Waitlist.Add(new WaitlistEntry
                {
                    UserId = existing.Id,
                    PlanId = wanted,
                    Billing = registration.Billing,
                    CreatedAt = now,
                    UpdatedAt = now,
                });
            }
        }
        await tokens.SupersedeAsync(existing.Id, EmailTokenPurpose.Verify, context.RequestAborted);
        await tokens.SupersedeAsync(existing.Id, EmailTokenPurpose.Reset, context.RequestAborted);
        var token = tokens.Issue(existing, EmailTokenPurpose.Verify);
        ApiKit.Audit(db, context, time, "registration_replaced", existing.Id);
        await db.SaveChangesAsync(context.RequestAborted);
        if (throttle.TryAcquireEmail(existing.NormalizedEmail))
            mail.Enqueue(templates.Verify(existing.Email, existing.Lang, token));
    }

    private static async Task<IResult> VerifyAsync(HttpContext context, AccountsDbContext db, TokenIssuer tokens, TimeProvider time)
    {
        var (body, error) = await ApiKit.ReadAsync<TokenRequest>(context);
        if (body is null)
            return error!;
        var (token, failure) = await tokens.FindAsync(body.Token, EmailTokenPurpose.Verify, context.RequestAborted);
        if (token is null)
            return failure!;
        if (!await tokens.ConsumeAsync(token, context.RequestAborted))
            return TokenIssuer.InvalidToken();
        var user = await db.Users.FirstAsync(u => u.Id == token.UserId, context.RequestAborted);
        var now = time.GetUtcNow().UtcDateTime;
        user.EmailVerifiedAt ??= now;
        user.UpdatedAt = now;
        ApiKit.Audit(db, context, time, "email_verified", user.Id);
        await db.SaveChangesAsync(context.RequestAborted);
        return Results.Ok(new { status = "verified" });
    }

    private static async Task<IResult> ResendAsync(
        HttpContext context, AccountsDbContext db, AccountThrottle throttle, EmailQueue mail, EmailTemplates templates,
        TokenIssuer tokens, TimeProvider time)
    {
        var (body, error) = await ApiKit.ReadAsync<EmailRequest>(context);
        if (body is null)
            return error!;
        if (Validation.TryNormalizeEmail(body.Email, out _, out var normalized) && throttle.TryAcquire(normalized))
        {
            var user = await db.Users.FirstOrDefaultAsync(u => u.NormalizedEmail == normalized, context.RequestAborted);
            string? token = null;
            if (user is { EmailVerifiedAt: null })
            {
                await tokens.SupersedeAsync(user.Id, EmailTokenPurpose.Verify, context.RequestAborted);
                token = tokens.Issue(user, EmailTokenPurpose.Verify);
            }
            // Written in every case, so that the answer costs the same for any address.
            ApiKit.Audit(db, context, time, "verification_resend", token is null ? null : user!.Id);
            await db.SaveChangesAsync(context.RequestAborted);
            if (token is not null && throttle.TryAcquireEmail(normalized))
                mail.Enqueue(templates.Verify(user!.Email, user.Lang, token));
        }
        return Results.Json(Accepted, statusCode: StatusCodes.Status202Accepted);
    }

    private static async Task<IResult> LoginAsync(
        HttpContext context, AccountsDbContext db, PasswordService passwords, AccountThrottle throttle, SessionManager sessions,
        TimeProvider time)
    {
        var (body, error) = await ApiKit.ReadAsync<LoginRequest>(context);
        if (body is null)
            return error!;
        var password = body.Password ?? "";
        if (!Validation.TryNormalizeEmail(body.Email, out _, out var normalized) || password.Length > PasswordService.MaxLength)
        {
            passwords.Verify(null, password.Length > PasswordService.MaxLength ? "" : password);
            return InvalidCredentials();
        }
        if (!throttle.TryAcquire(normalized))
            return RateLimited(context, TimeSpan.FromMinutes(1));
        if (throttle.LockedFor(normalized) is { } locked)
            return RateLimited(context, locked);

        var user = await db.Users.Include(u => u.Waitlist).FirstOrDefaultAsync(u => u.NormalizedEmail == normalized, context.RequestAborted);
        var outcome = passwords.Verify(user?.PasswordHash, password);
        if (user is null || outcome == PasswordService.Outcome.Failed)
        {
            var lockout = throttle.RecordFailure(normalized);
            ApiKit.Audit(db, context, time, "login_failed", user?.Id);
            if (lockout)
                ApiKit.Audit(db, context, time, "lockout", user?.Id);
            await db.SaveChangesAsync(context.RequestAborted);
            return InvalidCredentials();
        }
        throttle.Reset(normalized);
        if (user.EmailVerifiedAt is null)
            return ApiKit.Error(StatusCodes.Status403Forbidden, "email_not_verified", "Confirm the email address first.");
        if (outcome == PasswordService.Outcome.SuccessRehashNeeded)
            user.PasswordHash = passwords.Hash(password);
        ApiKit.Audit(db, context, time, "login", user.Id);
        await db.SaveChangesAsync(context.RequestAborted);
        await sessions.StartAsync(context, user, body.Remember == true);
        return ApiKit.User(user);
    }

    internal static IResult InvalidCredentials() =>
        ApiKit.Error(StatusCodes.Status401Unauthorized, "invalid_credentials", "Wrong email or password.");

    private static async Task<IResult> LogoutAsync(HttpContext context, AccountsDbContext db, SessionManager sessions, TimeProvider time)
    {
        if (await sessions.AuthenticateAsync(context) is { } current)
        {
            ApiKit.Audit(db, context, time, "logout", current.User.Id);
            await db.SaveChangesAsync(context.RequestAborted);
        }
        await sessions.EndCurrentAsync(context);
        return Results.NoContent();
    }

    private static async Task<IResult> ForgotAsync(
        HttpContext context, AccountsDbContext db, AccountThrottle throttle, EmailQueue mail, EmailTemplates templates,
        TokenIssuer tokens, TimeProvider time)
    {
        var (body, error) = await ApiKit.ReadAsync<EmailRequest>(context);
        if (body is null)
            return error!;
        if (Validation.TryNormalizeEmail(body.Email, out _, out var normalized) && throttle.TryAcquire(normalized))
        {
            var user = await db.Users.FirstOrDefaultAsync(u => u.NormalizedEmail == normalized, context.RequestAborted);
            string? token = null;
            if (user is not null)
            {
                await tokens.SupersedeAsync(user.Id, EmailTokenPurpose.Reset, context.RequestAborted);
                token = tokens.Issue(user, EmailTokenPurpose.Reset);
            }
            // Written in every case, so that the answer costs the same for any address.
            ApiKit.Audit(db, context, time, "reset_requested", user?.Id);
            await db.SaveChangesAsync(context.RequestAborted);
            if (user is not null && throttle.TryAcquireEmail(normalized))
            {
                // The name of an unconfirmed account was typed by whoever registered it: not repeated to the address.
                var name = user.EmailVerifiedAt is null ? null : user.Name;
                mail.Enqueue(templates.Reset(user.Email, name, user.Lang, token!));
            }
        }
        return Results.Json(Accepted, statusCode: StatusCodes.Status202Accepted);
    }

    private static async Task<IResult> ResetAsync(
        HttpContext context, AccountsDbContext db, PasswordService passwords, AccountThrottle throttle, SessionManager sessions,
        EmailQueue mail, EmailTemplates templates, TokenIssuer tokens, TimeProvider time)
    {
        var (body, error) = await ApiKit.ReadAsync<ResetRequest>(context);
        if (body is null)
            return error!;
        var (token, failure) = await tokens.FindAsync(body.Token, EmailTokenPurpose.Reset, context.RequestAborted);
        if (token is null)
            return failure!;
        var user = await db.Users.FirstAsync(u => u.Id == token.UserId, context.RequestAborted);
        if (PasswordService.Check(body.Password, user.Email) is not PasswordProblem.None and var problem)
            return WeakPassword(problem);
        if (!await tokens.ConsumeAsync(token, context.RequestAborted))
            return TokenIssuer.InvalidToken();

        var now = time.GetUtcNow().UtcDateTime;
        var wasVerified = user.EmailVerifiedAt is not null;
        user.PasswordHash = passwords.Hash(body.Password!);
        user.EmailVerifiedAt ??= now; // the link proved that the address is theirs
        user.UpdatedAt = now;
        ApiKit.Audit(db, context, time, "password_reset", user.Id);
        await db.SaveChangesAsync(context.RequestAborted);
        await tokens.SupersedeAsync(user.Id, EmailTokenPurpose.Reset, context.RequestAborted);
        await sessions.EndAllAsync(user.Id, null, context.RequestAborted);
        sessions.ClearCookie(context);
        throttle.Reset(user.NormalizedEmail);
        mail.Enqueue(templates.PasswordChanged(user.Email, wasVerified ? user.Name : null, user.Lang));
        return Results.Ok(new { status = "password_changed" });
    }
}
