using Candela.Accounts;
using Candela.Accounts.Admin;

// `candela-accounts admin …` runs an owner's command, `candela-accounts healthcheck` probes a running server
// (the container's HEALTHCHECK); anything else starts the server.
if (args.Length > 0 && args[0] == "admin")
    return await AdminCli.RunAsync(args[1..], Console.Out, Console.Error);
if (args.Length > 0 && args[0] == "healthcheck")
    return await HealthProbe.RunAsync(args[1..], Console.Error);

var app = AccountsApplication.Build(args);
await app.RunAsync();
return 0;

/// <summary>The entry point (public so that the tests' WebApplicationFactory can start the server).</summary>
public partial class Program;
