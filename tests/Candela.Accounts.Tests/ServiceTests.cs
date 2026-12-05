using System.Net;
using System.Text.Json.Nodes;
using Candela.Accounts.Plans;
using Candela.Accounts.Tests.Support;

namespace Candela.Accounts.Tests;

/// <summary>Health, plans and the shape of plans.json.</summary>
public sealed class ServiceTests(AccountsFactory factory) : IClassFixture<AccountsFactory>
{
    [Fact]
    public async Task Health_reports_ok_and_version()
    {
        using var client = factory.Client();
        var r = await client.GetAsync("/api/health");
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Equal("ok", r.Json!["status"]!.GetValue<string>());
        Assert.False(string.IsNullOrWhiteSpace(r.Json["version"]!.GetValue<string>()));
    }

    [Fact]
    public async Task Plans_endpoint_serves_plans_json_unchanged()
    {
        using var client = factory.Client();
        var r = await client.GetAsync("/api/plans");
        Assert.Equal(HttpStatusCode.OK, r.Status);
        Assert.Equal("application/json", r.Http.Content.Headers.ContentType?.MediaType);
        Assert.Equal(File.ReadAllText(AccountsFactory.PlansFile), r.Text);
    }

    [Fact]
    public void Repository_plans_json_has_the_agreed_plans_and_prices()
    {
        var catalog = PlanCatalog.Load(AccountsFactory.PlansFile);
        Assert.Equal("EUR", catalog.Currency);
        Assert.Equal(20, catalog.YearlyDiscountPercent);
        Assert.False(catalog.PaymentsEnabled);
        Assert.Equal(["free", "pro", "studio"], catalog.Plans.Select(p => p.Id));
        Assert.Equal(0m, catalog.Find("free")!.Monthly);
        Assert.Equal(29m, catalog.Find("pro")!.Monthly);
        Assert.Equal(79m, catalog.Find("studio")!.Monthly);
        Assert.Equal(278.4m, catalog.YearlyPrice(catalog.Find("pro")!));
        Assert.Equal(758.4m, catalog.YearlyPrice(catalog.Find("studio")!));
        Assert.True(catalog.Find("studio")!.Seats > 1);

        var json = JsonNode.Parse(File.ReadAllText(AccountsFactory.PlansFile))!;
        var plans = json["plans"]!.AsArray();
        Assert.Equal(1, plans[0]!["limits"]!["liveUniverses"]!.GetValue<int>());
        Assert.False(plans[0]!["limits"]!["finalRender"]!.GetValue<bool>());
        Assert.True(plans[1]!["highlight"]!.GetValue<bool>());
        Assert.True(plans[1]!["limits"]!["finalRender"]!.GetValue<bool>());
    }

    [Theory]
    [InlineData("not json")]
    [InlineData("[]")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[]}""")]
    [InlineData("""{"currency":"euro","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":120,"paymentsEnabled":false,"plans":[]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":"no","plans":[]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[{"id":"pro","name":{"ru":"Pro","en":"Pro"},"monthly":29,"tagline":{"ru":"a","en":"b"},"features":[],"limits":{"seats":1}}]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[{"id":"free","name":{"ru":"F"},"monthly":0,"tagline":{"ru":"a","en":"b"},"features":[],"limits":{"seats":1}}]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[{"id":"free","name":{"ru":"F","en":"F"},"monthly":-1,"tagline":{"ru":"a","en":"b"},"features":[],"limits":{"seats":1}}]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[{"id":"free","name":{"ru":"F","en":"F"},"monthly":0,"tagline":{"ru":"a","en":"b"},"features":[],"limits":{"seats":0}}]}""")]
    [InlineData("""{"currency":"EUR","yearlyDiscountPercent":20,"paymentsEnabled":false,"plans":[{"id":"Free!","name":{"ru":"F","en":"F"},"monthly":0,"tagline":{"ru":"a","en":"b"},"features":[],"limits":{"seats":1}}]}""")]
    public void Broken_plans_files_are_rejected_with_a_message(string json)
    {
        var e = Assert.Throws<InvalidDataException>(() => PlanCatalog.Parse(json, "test.json"));
        Assert.StartsWith("test.json", e.Message, StringComparison.Ordinal);
    }

    [Fact]
    public void Missing_plans_file_is_reported()
    {
        var e = Assert.Throws<InvalidDataException>(() => PlanCatalog.Load(Path.Combine(factory.Root, "nope.json")));
        Assert.Contains("nope.json", e.Message, StringComparison.Ordinal);
    }

    [Fact]
    public async Task Unknown_api_path_is_a_json_404()
    {
        using var client = factory.Client();
        var r = await client.GetAsync("/api/does-not-exist");
        Assert.Equal(HttpStatusCode.NotFound, r.Status);
        Assert.Equal("not_found", r.Error);
    }
}
