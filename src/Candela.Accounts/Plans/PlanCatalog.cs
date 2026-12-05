using System.Text.Json;
using System.Text.Json.Nodes;

namespace Candela.Accounts.Plans;

/// <summary>Billing periods.</summary>
public static class Billing
{
    /// <summary>Paid every month.</summary>
    public const string Monthly = "monthly";

    /// <summary>Paid once a year, with the yearly discount.</summary>
    public const string Yearly = "yearly";

    /// <summary>Whether <paramref name="value"/> is a known billing period.</summary>
    public static bool IsValid(string? value) => value is Monthly or Yearly;
}

/// <summary>One plan of plans.json.</summary>
/// <param name="Id">Plan id, e.g. <c>pro</c>.</param>
/// <param name="Monthly">Price per month in <see cref="PlanCatalog.Currency"/> when paid monthly.</param>
/// <param name="Seats">Seats included.</param>
public sealed record PlanInfo(string Id, decimal Monthly, int Seats)
{
    /// <summary>Whether the plan costs money (and so needs payments, or the waiting list).</summary>
    public bool IsPaid => Monthly > 0;
}

/// <summary>
/// The plans: website/plans.json, the single source of prices, features and limits for both the site build and the
/// server. The file is validated when the server starts; a broken file stops the start with a clear message.
/// </summary>
public sealed class PlanCatalog
{
    /// <summary>The free plan's id, which every account starts on.</summary>
    public const string FreePlanId = "free";

    private readonly Dictionary<string, PlanInfo> _plans;

    private PlanCatalog(string json, string currency, int yearlyDiscountPercent, bool paymentsEnabled, List<PlanInfo> plans)
    {
        Json = json;
        Currency = currency;
        YearlyDiscountPercent = yearlyDiscountPercent;
        PaymentsEnabled = paymentsEnabled;
        Plans = plans;
        _plans = plans.ToDictionary(p => p.Id, StringComparer.Ordinal);
    }

    /// <summary>The file's content, served unchanged by <c>GET /api/plans</c>.</summary>
    public string Json { get; }

    /// <summary>ISO 4217 currency code of the prices.</summary>
    public string Currency { get; }

    /// <summary>Discount for paying yearly, in percent.</summary>
    public int YearlyDiscountPercent { get; }

    /// <summary>Whether payments are open. While false, choosing a paid plan joins its waiting list.</summary>
    public bool PaymentsEnabled { get; }

    /// <summary>The plans in display order.</summary>
    public IReadOnlyList<PlanInfo> Plans { get; }

    /// <summary>Looks a plan up by id.</summary>
    public PlanInfo? Find(string? id) => id is not null && _plans.TryGetValue(id, out var plan) ? plan : null;

    /// <summary>Price of a year when paid yearly: monthly × 12 × (1 − discount), rounded to cents.</summary>
    public decimal YearlyPrice(PlanInfo plan) =>
        Math.Round(plan.Monthly * 12m * (100 - YearlyDiscountPercent) / 100m, 2, MidpointRounding.AwayFromZero);

    /// <summary>Reads and validates a plans file.</summary>
    /// <exception cref="InvalidDataException">The file is missing, not JSON, or breaks the rules.</exception>
    public static PlanCatalog Load(string path)
    {
        string json;
        try
        {
            json = File.ReadAllText(path);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            throw new InvalidDataException($"Cannot read the plans file '{path}': {e.Message}", e);
        }
        return Parse(json, path);
    }

    /// <summary>Validates plans JSON.</summary>
    /// <exception cref="InvalidDataException">The JSON breaks the rules.</exception>
    public static PlanCatalog Parse(string json, string source = "plans.json")
    {
        JsonNode? root;
        try
        {
            root = JsonNode.Parse(json, documentOptions: new JsonDocumentOptions { CommentHandling = JsonCommentHandling.Disallow });
        }
        catch (JsonException e)
        {
            throw new InvalidDataException($"{source} is not valid JSON: {e.Message}", e);
        }
        if (root is not JsonObject obj)
            throw Invalid(source, "the top level must be an object");

        var currency = ReadString(obj, "currency", source);
        if (currency.Length != 3 || !currency.All(char.IsAsciiLetterUpper))
            throw Invalid(source, "'currency' must be a three-letter ISO 4217 code");
        var discount = ReadInt(obj, "yearlyDiscountPercent", source);
        if (discount is < 0 or > 100)
            throw Invalid(source, "'yearlyDiscountPercent' must be between 0 and 100");
        if (obj["paymentsEnabled"] is not JsonValue pe || !pe.TryGetValue<bool>(out var paymentsEnabled))
            throw Invalid(source, "'paymentsEnabled' must be true or false");
        if (obj["plans"] is not JsonArray array || array.Count == 0)
            throw Invalid(source, "'plans' must be a non-empty array");

        var plans = new List<PlanInfo>();
        foreach (var node in array)
        {
            if (node is not JsonObject p)
                throw Invalid(source, "every plan must be an object");
            var id = ReadString(p, "id", source);
            if (id.Length is 0 or > 32 || !id.All(c => char.IsAsciiLetterLower(c) || char.IsAsciiDigit(c) || c == '-'))
                throw Invalid(source, $"plan id '{id}' must be 1-32 lower-case letters, digits or '-'");
            if (plans.Any(x => x.Id == id))
                throw Invalid(source, $"plan id '{id}' appears twice");
            if (p["monthly"] is not JsonValue mv || !mv.TryGetValue<decimal>(out var monthly) || monthly < 0)
                throw Invalid(source, $"plan '{id}': 'monthly' must be a number ≥ 0");
            RequireLocalized(p["name"], source, $"plan '{id}': 'name'");
            RequireLocalized(p["tagline"], source, $"plan '{id}': 'tagline'");
            if (p["features"] is not JsonArray features)
                throw Invalid(source, $"plan '{id}': 'features' must be an array");
            foreach (var f in features)
                RequireLocalized(f, source, $"plan '{id}': every feature");
            if (p["limits"] is not JsonObject limits)
                throw Invalid(source, $"plan '{id}': 'limits' must be an object");
            var seats = limits["seats"] is JsonValue sv && sv.TryGetValue<int>(out var s) && s >= 1
                ? s
                : throw Invalid(source, $"plan '{id}': 'limits.seats' must be an integer ≥ 1");
            plans.Add(new PlanInfo(id, monthly, seats));
        }
        if (!plans.Any(p => p.Id == FreePlanId && !p.IsPaid))
            throw Invalid(source, $"a plan '{FreePlanId}' with 'monthly': 0 is required");
        return new PlanCatalog(json, currency, discount, paymentsEnabled, plans);
    }

    private static void RequireLocalized(JsonNode? node, string source, string what)
    {
        if (node is not JsonObject o
            || o["ru"] is not JsonValue ru || !ru.TryGetValue<string>(out var r) || string.IsNullOrWhiteSpace(r)
            || o["en"] is not JsonValue en || !en.TryGetValue<string>(out var e) || string.IsNullOrWhiteSpace(e))
            throw Invalid(source, $"{what} must be an object with non-empty 'ru' and 'en' texts");
    }

    private static string ReadString(JsonObject o, string key, string source) =>
        o[key] is JsonValue v && v.TryGetValue<string>(out var s) ? s : throw Invalid(source, $"'{key}' must be a string");

    private static int ReadInt(JsonObject o, string key, string source) =>
        o[key] is JsonValue v && v.TryGetValue<int>(out var i) ? i : throw Invalid(source, $"'{key}' must be an integer");

    private static InvalidDataException Invalid(string source, string message) => new($"{source}: {message}.");
}
