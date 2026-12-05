using System.Net;
using Candela.Accounts.Site;
using Candela.Accounts.Tests.Support;

namespace Candela.Accounts.Tests;

/// <summary>Serving the built website: clean URLs, caching, 404.</summary>
public sealed class StaticSiteTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Theory]
    [InlineData("/", "home")]
    [InlineData("/index.html", "home")]
    [InlineData("/pricing", "pricing page")]
    [InlineData("/pricing/", "pricing page")]
    [InlineData("/pricing/index.html", "pricing page")]
    [InlineData("/about", "about page")]
    [InlineData("/about.html", "about page")]
    public async Task Pages_are_served_with_clean_urls_and_no_cache(string path, string text)
    {
        using var client = factory.Client();
        var r = await client.GetAsync(path);
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Contains(text, r.Text, StringComparison.Ordinal);
        Assert.Equal("text/html", r.Http.Content.Headers.ContentType?.MediaType);
        Assert.Equal("utf-8", r.Http.Content.Headers.ContentType?.CharSet);
        Assert.Equal(StaticSite.HtmlCache, r.Header("Cache-Control"));
    }

    [Fact]
    public async Task Hashed_assets_are_immutable_and_others_cached_briefly()
    {
        using var client = factory.Client();
        var js = await client.GetAsync("/assets/app.0123abcd.js");
        Assert.Equal(HttpStatusCode.OK, js.Status);
        Assert.Equal(StaticSite.ImmutableCache, js.Header("Cache-Control"));
        var img = await client.GetAsync("/img/hero.webp");
        Assert.Equal(HttpStatusCode.OK, img.Status);
        Assert.Equal("image/webp", img.Http.Content.Headers.ContentType?.MediaType);
        Assert.Equal(StaticSite.AssetCache, img.Header("Cache-Control"));
        Assert.NotNull(img.Http.Headers.ETag);
    }

    [Theory]
    [InlineData("/missing")]
    [InlineData("/missing/")]
    [InlineData("/img/missing.webp")]
    [InlineData("/.secret")]
    [InlineData("/../data/accounts.db")]
    [InlineData("/%2e%2e/data/accounts.db")]
    [InlineData("/pricing/../../data/accounts.db")]
    public async Task Missing_or_hidden_files_get_the_404_page(string path)
    {
        using var client = factory.Client();
        var r = await client.GetAsync(path);
        Assert.Equal(HttpStatusCode.NotFound, r.Status);
        Assert.Contains("custom not found", r.Text, StringComparison.Ordinal);
        Assert.Equal(StaticSite.HtmlCache, r.Header("Cache-Control"));
    }

    [Fact]
    public async Task Head_requests_work_and_other_methods_are_refused()
    {
        using var client = factory.Client();
        var head = await client.HeadAsync("/pricing");
        Assert.Equal(HttpStatusCode.OK, head.Status);
        Assert.Equal("", head.Text);
        var post = await client.PostAsync("/pricing", new { });
        Assert.Equal(HttpStatusCode.MethodNotAllowed, post.Status);
    }

    [Fact]
    public async Task Without_a_404_page_a_plain_404_is_sent()
    {
        using var own = new AccountsFactory();
        File.Delete(Path.Combine(own.SiteRoot, "404.html"));
        using var client = own.Client();
        var r = await client.GetAsync("/nothing");
        Assert.Equal(HttpStatusCode.NotFound, r.Status);
        Assert.Contains("404", r.Text, StringComparison.Ordinal);
    }

    [Fact]
    public async Task A_missing_site_folder_still_serves_the_api()
    {
        using var own = new AccountsFactory(new() { ["Accounts:SiteRoot"] = Path.Combine(Path.GetTempPath(), $"no-site-{Guid.NewGuid():N}") });
        using var client = own.Client();
        Assert.Equal(HttpStatusCode.NotFound, (await client.GetAsync("/")).Status);
        Assert.Equal(HttpStatusCode.OK, (await client.GetAsync("/api/health")).Status);
    }

    [Theory]
    [InlineData("app.0123abcd.js", StaticSite.ImmutableCache)]
    [InlineData("style-5d41402abc4b2a76.css", StaticSite.ImmutableCache)]
    [InlineData("hero.webp", StaticSite.AssetCache)]
    [InlineData("v1.2.css", StaticSite.AssetCache)]
    [InlineData("index.html", StaticSite.HtmlCache)]
    public void Cache_policy_by_file_name(string name, string expected) =>
        Assert.Equal(expected, StaticSite.CacheControlFor(name));
}
