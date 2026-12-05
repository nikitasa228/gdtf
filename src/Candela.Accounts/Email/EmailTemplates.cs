using Microsoft.Extensions.Options;

namespace Candela.Accounts.Email;

/// <summary>
/// The account emails in Russian and English. Links are built from <see cref="AccountsOptions.PublicBaseUrl"/> and the
/// configured page paths; tokens travel in the URL fragment.
/// </summary>
public sealed class EmailTemplates(IOptions<AccountsOptions> options)
{
    /// <summary>Template names, also used as <see cref="EmailMessage.Kind"/>.</summary>
    public static class Kinds
    {
        /// <summary>Confirm your address.</summary>
        public const string Verify = "verify";

        /// <summary>Someone tried to register an address that already has an account.</summary>
        public const string AlreadyRegistered = "already_registered";

        /// <summary>Set a new password.</summary>
        public const string Reset = "reset";

        /// <summary>The password was changed.</summary>
        public const string PasswordChanged = "password_changed";

        /// <summary>The account was deleted.</summary>
        public const string AccountDeleted = "account_deleted";
    }

    /// <summary>
    /// The "confirm your email" message. It greets nobody by name: the address is not confirmed yet, so the name was
    /// typed by whoever registered it and must not reach the mailbox (no content injection into our emails).
    /// </summary>
    public EmailMessage Verify(string to, string lang, string token)
    {
        var link = Link(options.Value.VerifyPath, token);
        var hours = options.Value.VerificationTokenHours;
        return Ru(lang)
            ? new(to, "Candela: подтвердите адрес почты",
                $"""
                Здравствуйте!

                Чтобы закончить регистрацию в Candela, откройте ссылку:
                {link}

                Ссылка работает {hours:0.#} ч и только один раз. Если вы не регистрировались, просто удалите это письмо.
                """, Kinds.Verify)
            : new(to, "Candela: confirm your email address",
                $"""
                Hello,

                To finish creating your Candela account, open this link:
                {link}

                The link works once, for {hours:0.#} hours. If you did not sign up, just delete this email.
                """, Kinds.Verify);
    }

    /// <summary>The message sent instead of a verification when the address already has an account.</summary>
    public EmailMessage AlreadyRegistered(string to, string name, string lang)
    {
        var login = Link(options.Value.LoginPath, null);
        var forgot = Link(options.Value.ForgotPath, null);
        return Ru(lang)
            ? new(to, "Candela: у вас уже есть учётная запись",
                $"""
                Здравствуйте, {name}!

                Кто-то (возможно, вы) пытался зарегистрироваться в Candela с этим адресом, но учётная запись с ним уже есть.

                Войти: {login}
                Забыли пароль? Задайте новый: {forgot}

                Если это были не вы, ничего делать не нужно.
                """, Kinds.AlreadyRegistered)
            : new(to, "Candela: you already have an account",
                $"""
                Hello {name},

                Someone (perhaps you) tried to sign up for Candela with this address, but it already has an account.

                Sign in: {login}
                Forgot the password? Set a new one: {forgot}

                If this was not you, there is nothing to do.
                """, Kinds.AlreadyRegistered);
    }

    /// <summary>
    /// The "set a new password" message; <paramref name="name"/> is <c>null</c> for an unconfirmed account (its name
    /// was typed by whoever registered the address), and the greeting then has no name.
    /// </summary>
    public EmailMessage Reset(string to, string? name, string lang, string token)
    {
        var link = Link(options.Value.ResetPath, token);
        var minutes = options.Value.ResetTokenHours * 60;
        return Ru(lang)
            ? new(to, "Candela: новый пароль",
                $"""
                {Greeting(lang, name)}

                Чтобы задать новый пароль для Candela, откройте ссылку:
                {link}

                Ссылка работает {minutes:0} мин и только один раз. Если вы не просили сменить пароль, удалите это письмо: пароль останется прежним.
                """, Kinds.Reset)
            : new(to, "Candela: set a new password",
                $"""
                {Greeting(lang, name)}

                To set a new password for Candela, open this link:
                {link}

                The link works once, for {minutes:0} minutes. If you did not ask for this, delete this email: your password stays as it is.
                """, Kinds.Reset);
    }

    /// <summary>The notice that the password was changed (<paramref name="name"/> as in <see cref="Reset"/>).</summary>
    public EmailMessage PasswordChanged(string to, string? name, string lang)
    {
        var forgot = Link(options.Value.ForgotPath, null);
        return Ru(lang)
            ? new(to, "Candela: пароль изменён",
                $"""
                {Greeting(lang, name)}

                Пароль вашей учётной записи Candela только что изменён, и все остальные входы завершены.

                Если это были не вы, сразу задайте новый пароль: {forgot}
                """, Kinds.PasswordChanged)
            : new(to, "Candela: your password was changed",
                $"""
                {Greeting(lang, name)}

                The password of your Candela account was just changed, and every other sign-in was ended.

                If this was not you, set a new password right away: {forgot}
                """, Kinds.PasswordChanged);
    }

    /// <summary>The confirmation that the account and its data were deleted.</summary>
    public EmailMessage AccountDeleted(string to, string name, string lang) =>
        Ru(lang)
            ? new(to, "Candela: учётная запись удалена",
                $"""
                Здравствуйте, {name}!

                Ваша учётная запись Candela и все её данные удалены. Программа продолжит работать: для бесплатной версии учётная запись не нужна.
                """, Kinds.AccountDeleted)
            : new(to, "Candela: your account was deleted",
                $"""
                Hello {name},

                Your Candela account and all its data have been deleted. The program keeps working: the free version needs no account.
                """, Kinds.AccountDeleted);

    private static bool Ru(string lang) => lang == "ru";

    private static string Greeting(string lang, string? name) =>
        Ru(lang) ? (name is null ? "Здравствуйте!" : $"Здравствуйте, {name}!") : (name is null ? "Hello," : $"Hello {name},");

    private string Link(string pathTemplate, string? token)
    {
        var path = token is null ? pathTemplate : pathTemplate.Replace("{token}", Uri.EscapeDataString(token), StringComparison.Ordinal);
        return options.Value.PublicBaseUrl.TrimEnd('/') + "/" + path.TrimStart('/');
    }
}
