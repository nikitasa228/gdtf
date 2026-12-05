using Candela.Accounts.Api;
using Candela.Accounts.Site;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Security;

/// <summary>
/// Adds the security headers to every response: a strict Content-Security-Policy (API: nothing may load; site: only
/// this origin plus Google Fonts), <c>frame-ancestors 'none'</c>, <c>X-Content-Type-Options</c>,
/// <c>Referrer-Policy</c>, and HSTS on https. API responses are never cached.
/// </summary>
public sealed class SecurityHeadersMiddleware(RequestDelegate next, IOptions<AccountsOptions> options, SiteContentSecurityPolicy csp)
{
    /// <summary>The policy of API responses: they are data, nothing in them may load or run.</summary>
    public const string ApiPolicy = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'";

    /// <summary>Runs the middleware.</summary>
    public Task InvokeAsync(HttpContext context)
    {
        var isApi = IsApi(context.Request.Path);
        context.Response.OnStarting(() =>
        {
            var h = context.Response.Headers;
            h.XContentTypeOptions = "nosniff";
            h["Referrer-Policy"] = "strict-origin-when-cross-origin";
            h.XFrameOptions = "DENY";
            h["Cross-Origin-Opener-Policy"] = "same-origin";
            h["Cross-Origin-Resource-Policy"] = "same-origin";
            h["Permissions-Policy"] = "camera=(), microphone=(), geolocation=(), payment=(), usb=()";
            if (isApi)
            {
                h.ContentSecurityPolicy = ApiPolicy;
                h.CacheControl = "no-store";
            }
            else if (string.IsNullOrEmpty(h.ContentSecurityPolicy))
            {
                // HTML pages get their policy (with the hashes of their inline scripts) from the site middleware.
                h.ContentSecurityPolicy = csp.Base;
            }
            if (context.Request.IsHttps && options.Value.Hsts)
                h.StrictTransportSecurity = "max-age=31536000; includeSubDomains";
            h.Remove("Server");
            h.Remove("X-Powered-By");
            return Task.CompletedTask;
        });
        return next(context);
    }

    /// <summary>Whether a path belongs to the API.</summary>
    public static bool IsApi(PathString path) => path.StartsWithSegments("/api", StringComparison.OrdinalIgnoreCase);
}

/// <summary>
/// CSRF protection by double submit: <c>GET /api/csrf</c> sets the <c>candela_csrf</c> cookie (readable by the page,
/// SameSite=Strict), and every state-changing API request (POST, PUT, PATCH, DELETE) must repeat it in the
/// <c>X-CSRF-Token</c> header; otherwise the answer is 403 <c>{"error":"csrf"}</c>.
/// </summary>
public sealed class CsrfMiddleware(RequestDelegate next)
{
    /// <summary>The CSRF cookie's name.</summary>
    public const string CookieName = "candela_csrf";

    /// <summary>The header that repeats the cookie.</summary>
    public const string HeaderName = "X-CSRF-Token";

    /// <summary>Runs the middleware.</summary>
    public async Task InvokeAsync(HttpContext context)
    {
        var method = context.Request.Method;
        if (SecurityHeadersMiddleware.IsApi(context.Request.Path)
            && (HttpMethods.IsPost(method) || HttpMethods.IsPut(method) || HttpMethods.IsPatch(method) || HttpMethods.IsDelete(method)))
        {
            var cookie = context.Request.Cookies[CookieName];
            var headers = context.Request.Headers[HeaderName];
            if (!Secrets.IsWellFormed(cookie) || headers.Count != 1 || !Secrets.FixedTimeEquals(cookie, headers[0]))
            {
                await ApiKit.Error(StatusCodes.Status403Forbidden, "csrf", "Missing or wrong X-CSRF-Token header; call GET /api/csrf first.")
                    .ExecuteAsync(context);
                return;
            }
        }
        await next(context);
    }

    /// <summary>Handles <c>GET /api/csrf</c>: keeps a valid cookie or issues a new one; 204.</summary>
    public static IResult Issue(HttpContext context, IOptions<AccountsOptions> options, IHostEnvironment env)
    {
        var token = context.Request.Cookies[CookieName];
        if (!Secrets.IsWellFormed(token))
            token = Secrets.NewToken();
        context.Response.Cookies.Append(CookieName, token!, new CookieOptions
        {
            HttpOnly = false,
            Secure = SessionManager.UseSecureCookies(context, options.Value, env),
            SameSite = SameSiteMode.Strict,
            Path = "/",
            IsEssential = true,
        });
        return Results.NoContent();
    }
}
