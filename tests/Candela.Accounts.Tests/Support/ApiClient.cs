using System.Net;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Candela.Accounts.Tests.Support;

/// <summary>A response with its parsed JSON body (when there is one).</summary>
public sealed record ApiResponse(HttpResponseMessage Http, string Text)
{
    public HttpStatusCode Status => Http.StatusCode;

    public JsonNode? Json => Text.Length > 0 && (Http.Content.Headers.ContentType?.MediaType?.Contains("json") ?? false)
        ? JsonNode.Parse(Text)
        : null;

    /// <summary>The <c>error</c> code of an error body.</summary>
    public string? Error => Json?["error"]?.GetValue<string>();

    public string? Header(string name) =>
        Http.Headers.TryGetValues(name, out var v) ? string.Join(", ", v)
        : Http.Content.Headers.TryGetValues(name, out var c) ? string.Join(", ", c)
        : null;

    /// <summary>The raw Set-Cookie header for a cookie, or null.</summary>
    public string? SetCookie(string name) =>
        Http.Headers.TryGetValues("Set-Cookie", out var all) ? all.LastOrDefault(c => c.StartsWith(name + "=", StringComparison.Ordinal)) : null;
}

/// <summary>
/// A browser-like client: keeps its own cookies (parsed from Set-Cookie), sends the CSRF header on state-changing
/// requests (fetching the token first), and carries a client IP for the server's rate limiter.
/// </summary>
public sealed class ApiClient(HttpClient http, string ip) : IDisposable
{
    private readonly Dictionary<string, string> _cookies = new(StringComparer.Ordinal);

    public string Ip { get; set; } = ip;

    /// <summary>Whether to send the X-CSRF-Token header automatically.</summary>
    public bool SendCsrf { get; set; } = true;

    /// <summary>Extra headers sent on every request.</summary>
    public Dictionary<string, string> Headers { get; } = [];

    public IReadOnlyDictionary<string, string> Cookies => _cookies;

    public string? Cookie(string name) => _cookies.TryGetValue(name, out var v) ? v : null;

    public void SetCookie(string name, string? value)
    {
        if (value is null)
            _cookies.Remove(name);
        else
            _cookies[name] = value;
    }

    public Task<ApiResponse> GetAsync(string path) => SendAsync(HttpMethod.Get, path, null);

    public Task<ApiResponse> HeadAsync(string path) => SendAsync(HttpMethod.Head, path, null);

    public Task<ApiResponse> PostAsync(string path, object? body = null) => SendAsync(HttpMethod.Post, path, body);

    public Task<ApiResponse> PatchAsync(string path, object? body) => SendAsync(HttpMethod.Patch, path, body);

    public Task<ApiResponse> DeleteAsync(string path, object? body) => SendAsync(HttpMethod.Delete, path, body);

    public async Task<ApiResponse> SendRawAsync(HttpMethod method, string path, string? body, string contentType = "application/json")
    {
        await EnsureCsrfAsync(method);
        using var request = Build(method, path);
        if (body is not null)
            request.Content = new StringContent(body, Encoding.UTF8, contentType);
        return await ExecuteAsync(request);
    }

    public async Task<ApiResponse> SendAsync(HttpMethod method, string path, object? body)
    {
        await EnsureCsrfAsync(method);
        using var request = Build(method, path);
        if (body is not null)
            request.Content = new StringContent(JsonSerializer.Serialize(body), Encoding.UTF8, "application/json");
        return await ExecuteAsync(request);
    }

    public void Dispose() => http.Dispose();

    private async Task EnsureCsrfAsync(HttpMethod method)
    {
        if (SendCsrf && method != HttpMethod.Get && method != HttpMethod.Head && !_cookies.ContainsKey("candela_csrf"))
            await GetAsync("/api/csrf");
    }

    private HttpRequestMessage Build(HttpMethod method, string path)
    {
        var request = new HttpRequestMessage(method, path);
        request.Headers.Add("X-Test-Client-Ip", Ip);
        request.Headers.UserAgent.Add(new ProductInfoHeaderValue("CandelaTests", "1.0"));
        if (_cookies.Count > 0)
            request.Headers.Add("Cookie", string.Join("; ", _cookies.Select(c => $"{c.Key}={c.Value}")));
        if (SendCsrf && method != HttpMethod.Get && method != HttpMethod.Head && _cookies.TryGetValue("candela_csrf", out var csrf))
            request.Headers.Add("X-CSRF-Token", csrf);
        foreach (var (k, v) in Headers)
            request.Headers.TryAddWithoutValidation(k, v);
        return request;
    }

    private async Task<ApiResponse> ExecuteAsync(HttpRequestMessage request)
    {
        var response = await http.SendAsync(request);
        if (response.Headers.TryGetValues("Set-Cookie", out var setCookies))
        {
            foreach (var header in setCookies)
            {
                var first = header.Split(';')[0];
                var eq = first.IndexOf('=');
                if (eq <= 0)
                    continue;
                var name = first[..eq].Trim();
                var value = first[(eq + 1)..].Trim();
                var expired = header.Contains("expires=Thu, 01 Jan 1970", StringComparison.OrdinalIgnoreCase) || value.Length == 0;
                if (expired)
                    _cookies.Remove(name);
                else
                    _cookies[name] = value;
            }
        }
        var text = await response.Content.ReadAsStringAsync();
        return new ApiResponse(response, text);
    }
}
