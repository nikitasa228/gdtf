using Candela.Accounts.Data;
using Candela.Accounts.Email;
using Candela.Accounts.Plans;
using Candela.Accounts.Security;
using Microsoft.EntityFrameworkCore;

namespace Candela.Accounts.Api;

/// <summary>Body of <c>PATCH /api/me</c>.</summary>
public sealed class UpdateProfileRequest
{
    /// <summary>New display name, or <c>null</c> to keep it.</summary>
    public string? Name { get; set; }

    /// <summary>New language, or <c>null</c> to keep it.</summary>
    public string? Lang { get; set; }
}

/// <summary>Body of <c>POST /api/me/password</c>.</summary>
public sealed class ChangePasswordRequest
{
    /// <summary>The current password.</summary>
    public string? Current { get; set; }

    /// <summary>The new password.</summary>
    public string? Password { get; set; }
}

/// <summary>Body of <c>POST /api/me/plan</c>.</summary>
public sealed class ChoosePlanRequest
{
    /// <summary>Plan id from plans.json.</summary>
    public string? Plan { get; set; }

    /// <summary><c>monthly</c> or <c>yearly</c> (default <c>monthly</c>; ignored for the free plan).</summary>
    public string? Billing { get; set; }
}

/// <summary>Body of <c>DELETE /api/me</c>.</summary>
public sealed class DeleteAccountRequest
{
    /// <summary>The current password, to confirm.</summary>
    public string? Password { get; set; }
}

/// <summary>The signed-in user's account (<c>/api/me*</c>).</summary>
public static class MeEndpoints
{
    /// <summary>Maps the endpoints.</summary>
    public static void MapMeEndpoints(this IEndpointRouteBuilder app)
    {
        var me = app.MapGroup("/api/me");
        me.MapGet("", GetAsync);
        me.MapPatch("", UpdateAsync);
        me.MapPost("/password", ChangePasswordAsync).RequireRateLimiting(AuthEndpoints.RateLimitPolicy);
        me.MapPost("/plan", ChoosePlanAsync);
        me.MapDelete("", DeleteAsync).RequireRateLimiting(AuthEndpoints.RateLimitPolicy);
        me.MapGet("/export", ExportAsync);
    }

    private static IResult Unauthenticated() =>
        ApiKit.Error(StatusCodes.Status401Unauthorized, "unauthenticated", "Sign in first.");

    private static async Task<IResult> GetAsync(HttpContext context, SessionManager sessions) =>
        await sessions.AuthenticateAsync(context) is { } current ? ApiKit.User(current.User) : Unauthenticated();

    private static async Task<IResult> UpdateAsync(HttpContext context, AccountsDbContext db, SessionManager sessions, TimeProvider time)
    {
        if (await sessions.AuthenticateAsync(context) is not { } current)
            return Unauthenticated();
        var (body, error) = await ApiKit.ReadAsync<UpdateProfileRequest>(context);
        if (body is null)
            return error!;
        var user = current.User;
        if (body.Name is not null)
        {
            var name = Validation.NormalizeName(body.Name, out var tooLong, out var invalid);
            if (name is null)
                return ApiKit.Error(StatusCodes.Status400BadRequest, "name_required", "A name is required.");
            if (tooLong || invalid)
                return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_request",
                    $"The name must be at most {Validation.MaxNameLength} printable characters.");
            user.Name = name;
        }
        if (body.Lang is not null)
        {
            if (!Validation.IsLang(body.Lang))
                return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_request", "'lang' must be \"ru\" or \"en\".");
            user.Lang = body.Lang;
        }
        user.UpdatedAt = time.GetUtcNow().UtcDateTime;
        await db.SaveChangesAsync(context.RequestAborted);
        return ApiKit.User(user);
    }

    private static async Task<IResult> ChangePasswordAsync(
        HttpContext context, AccountsDbContext db, SessionManager sessions, PasswordService passwords, AccountThrottle throttle,
        EmailQueue mail, EmailTemplates templates, TokenIssuer tokens, TimeProvider time)
    {
        if (await sessions.AuthenticateAsync(context) is not { } current)
            return Unauthenticated();
        var (body, error) = await ApiKit.ReadAsync<ChangePasswordRequest>(context);
        if (body is null)
            return error!;
        var user = current.User;
        if (PasswordService.Check(body.Password, user.Email) is not PasswordProblem.None and var problem)
            return AuthEndpoints.WeakPassword(problem);
        if (await CheckPasswordAsync(context, db, passwords, throttle, time, user, body.Current) is { } failure)
            return failure;

        user.PasswordHash = passwords.Hash(body.Password!);
        user.UpdatedAt = time.GetUtcNow().UtcDateTime;
        ApiKit.Audit(db, context, time, "password_changed", user.Id);
        await db.SaveChangesAsync(context.RequestAborted);
        // Every other browser is signed out, and this one gets a new session id.
        await sessions.EndAllAsync(user.Id, current.Session.IdHash, context.RequestAborted);
        await sessions.StartAsync(context, user, current.Session.Persistent);
        // A reset link asked for before the change must not undo it.
        await tokens.SupersedeAsync(user.Id, EmailTokenPurpose.Reset, context.RequestAborted);
        mail.Enqueue(templates.PasswordChanged(user.Email, user.Name, user.Lang));
        return Results.NoContent();
    }

    // Confirms a password of a signed-in user: 429 during a lockout, 401 when wrong (counted towards the lockout).
    private static async Task<IResult?> CheckPasswordAsync(
        HttpContext context, AccountsDbContext db, PasswordService passwords, AccountThrottle throttle, TimeProvider time,
        UserAccount user, string? password)
    {
        if (throttle.LockedFor(user.NormalizedEmail) is { } locked)
            return AuthEndpoints.RateLimited(context, locked);
        if (password is null || password.Length > PasswordService.MaxLength
            || passwords.Verify(user.PasswordHash, password) == PasswordService.Outcome.Failed)
        {
            if (throttle.RecordFailure(user.NormalizedEmail))
                ApiKit.Audit(db, context, time, "lockout", user.Id);
            ApiKit.Audit(db, context, time, "password_check_failed", user.Id);
            await db.SaveChangesAsync(context.RequestAborted);
            return ApiKit.Error(StatusCodes.Status401Unauthorized, "invalid_credentials", "The password is wrong.");
        }
        return null;
    }

    private static async Task<IResult> ChoosePlanAsync(
        HttpContext context, AccountsDbContext db, SessionManager sessions, PlanCatalog plans, TimeProvider time,
        IEnumerable<IPaymentProvider> providers)
    {
        if (await sessions.AuthenticateAsync(context) is not { } current)
            return Unauthenticated();
        var (body, error) = await ApiKit.ReadAsync<ChoosePlanRequest>(context);
        if (body is null)
            return error!;
        var plan = plans.Find(body.Plan);
        if (plan is null)
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_plan", "Unknown plan.");
        var billing = body.Billing ?? Billing.Monthly;
        if (!Billing.IsValid(billing))
            return ApiKit.Error(StatusCodes.Status400BadRequest, "invalid_request", "'billing' must be \"monthly\" or \"yearly\".");

        var user = current.User;
        var now = time.GetUtcNow().UtcDateTime;
        if (!plan.IsPaid)
        {
            user.PlanId = plan.Id;
            user.Billing = null;
            user.UpdatedAt = now;
            ApiKit.Audit(db, context, time, "plan_changed", user.Id, plan.Id);
            await db.SaveChangesAsync(context.RequestAborted);
            return ApiKit.User(user);
        }

        if (plans.PaymentsEnabled && providers.FirstOrDefault() is { } provider)
        {
            var checkout = await provider.BeginCheckoutAsync(user.Id, user.Email, plan.Id, billing, context.RequestAborted);
            ApiKit.Audit(db, context, time, "checkout_started", user.Id, $"{provider.Name} {plan.Id}/{billing}");
            await db.SaveChangesAsync(context.RequestAborted);
            return Results.Json(new { user = UserDto.From(user), checkoutUrl = checkout.ToString() });
        }

        // Payments are not open yet: the choice is recorded on the plan's waiting list, the active plan stays.
        var entry = user.Waitlist.FirstOrDefault(w => w.PlanId == plan.Id);
        if (entry is null)
            user.Waitlist.Add(new WaitlistEntry { UserId = user.Id, PlanId = plan.Id, Billing = billing, CreatedAt = now, UpdatedAt = now });
        else if (entry.Billing != billing)
        {
            entry.Billing = billing;
            entry.UpdatedAt = now;
        }
        ApiKit.Audit(db, context, time, "waitlist_joined", user.Id, $"{plan.Id}/{billing}");
        try
        {
            await db.SaveChangesAsync(context.RequestAborted);
        }
        catch (DbUpdateException)
        {
            // A parallel request added the same plan; the entry exists, which is what was asked.
            db.ChangeTracker.Clear();
            user = await db.Users.Include(u => u.Waitlist).FirstAsync(u => u.Id == user.Id, context.RequestAborted);
        }
        return ApiKit.User(user);
    }

    private static async Task<IResult> DeleteAsync(
        HttpContext context, AccountsDbContext db, SessionManager sessions, PasswordService passwords, AccountThrottle throttle,
        EmailQueue mail, EmailTemplates templates, TimeProvider time)
    {
        if (await sessions.AuthenticateAsync(context) is not { } current)
            return Unauthenticated();
        var (body, error) = await ApiKit.ReadAsync<DeleteAccountRequest>(context);
        if (body is null)
            return error!;
        var user = current.User;
        if (await CheckPasswordAsync(context, db, passwords, throttle, time, user, body.Password) is { } failure)
            return failure;

        var (email, name, lang, id) = (user.Email, user.Name, user.Lang, user.Id);
        await using (var tx = await db.Database.BeginTransactionAsync(context.RequestAborted))
        {
            await db.AuditLog.Where(a => a.UserId == id).ExecuteDeleteAsync(context.RequestAborted);
            await db.Sessions.Where(s => s.UserId == id).ExecuteDeleteAsync(context.RequestAborted);
            await db.EmailTokens.Where(t => t.UserId == id).ExecuteDeleteAsync(context.RequestAborted);
            await db.Waitlist.Where(w => w.UserId == id).ExecuteDeleteAsync(context.RequestAborted);
            await db.Users.Where(u => u.Id == id).ExecuteDeleteAsync(context.RequestAborted);
            db.ChangeTracker.Clear();
            // The event keeps no link to the deleted account.
            ApiKit.Audit(db, context, time, "account_deleted", null);
            await db.SaveChangesAsync(context.RequestAborted);
            await tx.CommitAsync(context.RequestAborted);
        }
        throttle.Reset(user.NormalizedEmail);
        sessions.ClearCookie(context);
        mail.Enqueue(templates.AccountDeleted(email, name, lang));
        return Results.NoContent();
    }

    private static async Task<IResult> ExportAsync(HttpContext context, AccountsDbContext db, SessionManager sessions, TimeProvider time)
    {
        if (await sessions.AuthenticateAsync(context) is not { } current)
            return Unauthenticated();
        var user = current.User;
        var sessionRows = await db.Sessions.AsNoTracking().Where(s => s.UserId == user.Id).OrderBy(s => s.CreatedAt).ToListAsync(context.RequestAborted);
        var tokenRows = await db.EmailTokens.AsNoTracking().Where(t => t.UserId == user.Id).OrderBy(t => t.CreatedAt).ToListAsync(context.RequestAborted);
        var auditRows = await db.AuditLog.AsNoTracking().Where(a => a.UserId == user.Id).OrderBy(a => a.Id).ToListAsync(context.RequestAborted);
        static string? Iso(DateTime? t) => t is { } v ? UserDto.Iso(v) : null;

        var export = new
        {
            exportedAt = UserDto.Iso(time.GetUtcNow().UtcDateTime),
            about = "Everything the Candela accounts server stores about this account. Passwords are stored only as "
                + "salted PBKDF2 hashes, session ids and email links only as SHA-256 hashes; neither is included.",
            user = new
            {
                id = user.Id,
                email = user.Email,
                name = user.Name,
                lang = user.Lang,
                emailVerified = user.EmailVerifiedAt is not null,
                emailVerifiedAt = Iso(user.EmailVerifiedAt),
                createdAt = UserDto.Iso(user.CreatedAt),
                updatedAt = UserDto.Iso(user.UpdatedAt),
                plan = new PlanDto(user.PlanId, user.Billing),
            },
            waitlist = user.Waitlist.OrderBy(w => w.CreatedAt).Select(w => new
            {
                plan = w.PlanId,
                billing = w.Billing,
                createdAt = UserDto.Iso(w.CreatedAt),
                updatedAt = UserDto.Iso(w.UpdatedAt),
            }),
            sessions = sessionRows.Select(s => new
            {
                createdAt = UserDto.Iso(s.CreatedAt),
                lastSeenAt = UserDto.Iso(s.LastSeenAt),
                expiresAt = UserDto.Iso(s.ExpiresAt),
                persistent = s.Persistent,
                userAgent = s.UserAgent,
                current = s.IdHash == current.Session.IdHash,
            }),
            emailLinks = tokenRows.Select(t => new
            {
                purpose = t.Purpose == EmailTokenPurpose.Verify ? "verify" : "reset",
                createdAt = UserDto.Iso(t.CreatedAt),
                expiresAt = UserDto.Iso(t.ExpiresAt),
                usedAt = Iso(t.UsedAt),
            }),
            securityLog = auditRows.Select(a => new
            {
                at = UserDto.Iso(a.At),
                @event = a.Event,
                ip = a.Ip,
                detail = a.Detail,
            }),
        };
        context.Response.Headers.ContentDisposition = "attachment; filename=\"candela-account.json\"";
        return Results.Json(export);
    }
}
