namespace Candela.Accounts.Plans;

/// <summary>
/// Where a payment service (Paddle, Stripe, ЮKassa…) plugs in. No implementation ships yet: while plans.json has
/// <c>"paymentsEnabled": false</c>, or no provider is registered, choosing a paid plan puts the account on that plan's
/// waiting list. An adapter registers itself as a singleton <see cref="IPaymentProvider"/>; see docs/accounts.md.
/// </summary>
public interface IPaymentProvider
{
    /// <summary>A short provider name for logs and the audit log, e.g. <c>paddle</c>.</summary>
    string Name { get; }

    /// <summary>
    /// Starts a checkout for <paramref name="planId"/> with <paramref name="billing"/> (<c>monthly</c> / <c>yearly</c>)
    /// and returns the address of the provider's checkout page that the site sends the browser to. The plan becomes
    /// active only when the provider confirms the payment (through <see cref="HandleWebhookAsync"/>).
    /// </summary>
    Task<Uri> BeginCheckoutAsync(string userId, string email, string planId, string billing, CancellationToken cancellationToken);

    /// <summary>
    /// Handles a provider webhook (payment completed, subscription renewed or cancelled): verifies its signature and
    /// returns the plan change to apply, or <c>null</c> when the event changes nothing.
    /// </summary>
    Task<PlanChange?> HandleWebhookAsync(HttpRequest request, CancellationToken cancellationToken);
}

/// <summary>A plan change confirmed by a payment provider.</summary>
/// <param name="UserId">The account.</param>
/// <param name="PlanId">The plan that is now active (<c>free</c> when a subscription ended).</param>
/// <param name="Billing">The billing period, or <c>null</c> for the free plan.</param>
public sealed record PlanChange(string UserId, string PlanId, string? Billing);
