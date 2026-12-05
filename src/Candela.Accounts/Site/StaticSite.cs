using System.Collections.Concurrent;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using Candela.Accounts.Security;
using Microsoft.AspNetCore.StaticFiles;
using Microsoft.Extensions.FileProviders;
using Microsoft.Extensions.Options;

namespace Candela.Accounts.Site;

/// <summary>
/// The Content-Security-Policy of the site's pages: only this origin. The site uses the system font, one stylesheet
/// and one script module, no inline styles and no third-party resources (website/check.py enforces that). Inline <c>&lt;script&gt;</c> blocks of a page are allowed by their SHA-256 hashes, computed from the
/// served file (so the policy always matches the page); inline event-handler attributes are not allowed.
/// </summary>
public sealed partial class SiteContentSecurityPolicy
{
    private readonly ConcurrentDictionary<string, (DateTime Written, long Length, string Policy)> _cache = new();

    /// <summary>The policy without any script hashes (non-HTML responses and pages without inline scripts).</summary>
    public string Base { get; } = Build([]);

    /// <summary>The policy for an HTML file on disk, with the hashes of its inline scripts.</summary>
    public string ForHtmlFile(string physicalPath)
    {
        try
        {
            var info = new FileInfo(physicalPath);
            if (_cache.TryGetValue(physicalPath, out var c) && c.Written == info.LastWriteTimeUtc && c.Length == info.Length)
                return c.Policy;
            var policy = ForHtml(File.ReadAllText(physicalPath, Encoding.UTF8));
            _cache[physicalPath] = (info.LastWriteTimeUtc, info.Length, policy);
            return policy;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return Base;
        }
    }

    /// <summary>The policy for HTML text, with the hashes of its inline scripts.</summary>
    public static string ForHtml(string html)
    {
        var hashes = new List<string>();
        foreach (Match m in InlineScript().Matches(html))
        {
            var hash = Convert.ToBase64String(SHA256.HashData(Encoding.UTF8.GetBytes(m.Groups["body"].Value)));
            var source = $"'sha256-{hash}'";
            if (!hashes.Contains(source))
                hashes.Add(source);
        }
        return Build(hashes);
    }

    private static string Build(IEnumerable<string> scriptHashes)
    {
        var scripts = string.Join(' ', new[] { "'self'" }.Concat(scriptHashes));
        return "default-src 'self'; "
            + $"script-src {scripts}; "
            + "style-src 'self'; "
            + "font-src 'self'; "
            + "img-src 'self' data:; "
            + "connect-src 'self'; "
            + "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'";
    }

    [GeneratedRegex(@"<script(?![^>]*\bsrc\s*=)[^>]*>(?<body>.*?)</script\s*>", RegexOptions.IgnoreCase | RegexOptions.Singleline)]
    private static partial Regex InlineScript();
}

/// <summary>
/// Serves the built website: clean URLs (<c>/pricing</c> → <c>pricing/index.html</c>, <c>/about</c> →
/// <c>about.html</c>), long immutable caching for content-hashed assets, <c>no-cache</c> for HTML, short caching
/// for other files, and the site's <c>404.html</c> for anything missing. Requests under <c>/api</c> pass through.
/// </summary>
public static partial class StaticSite
{
    /// <summary>Cache-Control of HTML: always revalidate.</summary>
    public const string HtmlCache = "no-cache";

    /// <summary>Cache-Control of assets whose file name carries a content hash.</summary>
    public const string ImmutableCache = "public, max-age=31536000, immutable";

    /// <summary>Cache-Control of other assets.</summary>
    public const string AssetCache = "public, max-age=3600";

    /// <summary>Adds the site to the pipeline. Call before routing; it ends every request outside <c>/api</c>.</summary>
    public static void UseStaticSite(this WebApplication app)
    {
        var options = app.Services.GetRequiredService<IOptions<AccountsOptions>>().Value;
        var root = options.ResolvePath(options.SiteRoot, app.Environment.ContentRootPath);
        IFileProvider files;
        if (Directory.Exists(root))
        {
            files = new PhysicalFileProvider(root);
        }
        else
        {
            app.Logger.LogWarning("The site folder {Root} does not exist; build it with 'python3 website/build.py'. Only the API is served.", root);
            files = new NullFileProvider();
        }
        var csp = app.Services.GetRequiredService<SiteContentSecurityPolicy>();
        var types = new FileExtensionContentTypeProvider();
        types.Mappings[".webmanifest"] = "application/manifest+json";
        types.Mappings[".avif"] = "image/avif";
        // Text files are UTF-8: say so, so that no browser guesses another encoding.
        foreach (var (extension, type) in new[] { (".html", "text/html"), (".css", "text/css"), (".js", "text/javascript"), (".json", "application/json"), (".svg", "image/svg+xml"), (".txt", "text/plain"), (".xml", "text/xml") })
            types.Mappings[extension] = type + "; charset=utf-8";

        app.UseWhen(c => !SecurityHeadersMiddleware.IsApi(c.Request.Path), site =>
        {
            site.Use((context, next) =>
            {
                var request = context.Request;
                if (!HttpMethods.IsGet(request.Method) && !HttpMethods.IsHead(request.Method))
                {
                    context.Response.StatusCode = StatusCodes.Status405MethodNotAllowed;
                    context.Response.Headers.Allow = "GET, HEAD";
                    return Task.CompletedTask;
                }
                if (Resolve(files, request.Path.Value ?? "/") is { } resolved)
                    request.Path = resolved;
                return next(context);
            });
            site.UseStaticFiles(new StaticFileOptions
            {
                FileProvider = files,
                ContentTypeProvider = types,
                OnPrepareResponse = c => PrepareResponse(c.Context, c.File, csp),
            });
            site.Run(context => NotFoundAsync(context, files, csp));
        });
    }

    /// <summary>
    /// Maps a request path to a file path: <c>/</c> and <c>/dir/</c> to their <c>index.html</c>, an extension-less path
    /// to <c>path/index.html</c> or <c>path.html</c> when that file exists. Returns <c>null</c> to keep the path.
    /// </summary>
    public static string? Resolve(IFileProvider files, string path)
    {
        if (path.EndsWith('/'))
            return path + "index.html";
        var last = path[(path.LastIndexOf('/') + 1)..];
        if (last.Contains('.'))
            return null;
        if (files.GetFileInfo(path + "/index.html") is { Exists: true, IsDirectory: false })
            return path + "/index.html";
        if (files.GetFileInfo(path + ".html") is { Exists: true, IsDirectory: false })
            return path + ".html";
        return null;
    }

    /// <summary>The Cache-Control for a served file name.</summary>
    public static string CacheControlFor(string fileName) =>
        fileName.EndsWith(".html", StringComparison.OrdinalIgnoreCase) ? HtmlCache
        : HashedName().IsMatch(fileName) ? ImmutableCache
        : AssetCache;

    private static void PrepareResponse(HttpContext context, IFileInfo file, SiteContentSecurityPolicy csp)
    {
        var headers = context.Response.Headers;
        headers.CacheControl = CacheControlFor(file.Name);
        if (file.Name.EndsWith(".html", StringComparison.OrdinalIgnoreCase) && file.PhysicalPath is { } path)
            headers.ContentSecurityPolicy = csp.ForHtmlFile(path);
    }

    private static async Task NotFoundAsync(HttpContext context, IFileProvider files, SiteContentSecurityPolicy csp)
    {
        context.Response.StatusCode = StatusCodes.Status404NotFound;
        context.Response.Headers.CacheControl = HtmlCache;
        var page = files.GetFileInfo("/404.html");
        if (page is { Exists: true, IsDirectory: false })
        {
            context.Response.ContentType = "text/html; charset=utf-8";
            if (page.PhysicalPath is { } path)
                context.Response.Headers.ContentSecurityPolicy = csp.ForHtmlFile(path);
            context.Response.ContentLength = page.Length;
            if (!HttpMethods.IsHead(context.Request.Method))
                await context.Response.SendFileAsync(page, context.RequestAborted);
            return;
        }
        context.Response.ContentType = "text/plain; charset=utf-8";
        if (!HttpMethods.IsHead(context.Request.Method))
            await context.Response.WriteAsync("404 — page not found.", context.RequestAborted);
    }

    // style.3f2a9c1d.css, app-5d41402abc4b2a76.js: eight or more hex digits right before the extension.
    [GeneratedRegex(@"[.\-][0-9a-fA-F]{8,}\.[A-Za-z0-9]+$")]
    private static partial Regex HashedName();
}
