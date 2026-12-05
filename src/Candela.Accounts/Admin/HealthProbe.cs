namespace Candela.Accounts.Admin;

/// <summary>
/// <c>candela-accounts healthcheck [url]</c>: asks a running server for <c>/api/health</c> and exits 0 when it answers
/// 200. The container image has no curl, so its HEALTHCHECK uses this.
/// </summary>
public static class HealthProbe
{
    /// <summary>The address probed when none is given: the container's own port.</summary>
    public const string DefaultUrl = "http://127.0.0.1:8080/api/health";

    /// <summary>Probes the server; returns the process exit code.</summary>
    public static async Task<int> RunAsync(string[] args, TextWriter error)
    {
        var url = args.Length > 0 ? args[0] : DefaultUrl;
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri) || (uri.Scheme != Uri.UriSchemeHttp && uri.Scheme != Uri.UriSchemeHttps))
        {
            error.WriteLine($"Not an http(s) address: {url}");
            return 2;
        }
        using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };
        try
        {
            using var response = await http.GetAsync(uri);
            if (response.IsSuccessStatusCode)
                return 0;
            error.WriteLine($"{uri} answered {(int)response.StatusCode}.");
            return 1;
        }
        catch (Exception e) when (e is HttpRequestException or TaskCanceledException)
        {
            error.WriteLine($"{uri} did not answer: {e.Message}");
            return 1;
        }
    }
}
