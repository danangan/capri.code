# Integrations

An integration is a template that gives the agent more tools. The user adds an instance of it for each account or project. For each instance, they choose which of their secrets and variables it uses. To add an integration:

1. Create a class in [core/integrations](../src/capri/core/integrations) that has everything in the `Integration` protocol in [base.py](../src/capri/core/integrations/base.py). The [Jira integration](../src/capri/core/integrations/jira/integration.py) is an example.
2. Add it to `INTEGRATIONS` in [registry.py](../src/capri/core/integrations/registry.py). Keep integrations in the same category together, since the app shows them in this order.

The user can then find it in Settings. Integrations are part of the app: they can't be installed while it's running, and **they aren't isolated from it**.

```python
class ExampleIntegration:
    id: str = "example"
    name: str = "Example"
    category: IntegrationCategory = IntegrationCategory.DOCS
    summary: str = "Search Example, and add comments."
    description: str = "A guide for the user, as **Markdown**."
    fields: Sequence[IntegrationField] = (
        IntegrationField("base_url", "Site URL", "For your own server", default=URL),
        IntegrationField("api_token", "API token", "Where to find it", secret=True),
    )

    def create_tools(self, get_value: GetValue) -> list[BaseTool]:
        @tool
        def example_search(query: str) -> str:
            """Tells the agent what this does and when to use it."""
            return search(get_value("base_url"), query, token=get_value("api_token"))

        @makes_changes
        @tool
        def example_add_comment(comment: str) -> str:
            """Add a comment. Only use this if you were asked to."""
            ...

        return [example_search, example_add_comment]
```

With an instance named `Web shop`, these tools are called `example_web_shop_search` and `example_web_shop_add_comment`. Their descriptions start with `[Example: Web shop]`.

## Rules

- **Names:** tools start with the ID (`example_`). Otherwise, they aren't used. With the longest instance name, they have to fit in 64 characters, which a test checks. Don't change an ID or a field's key, since instances use them.
- **Fields:** a field without a default has to be linked before an instance can be enabled. A secret field can't have a default, and only accepts secrets.
- **Values:** only call `get_value` while a tool runs, and don't keep its values. It only returns the fields' values for that instance.
- **Errors:** raise `IntegrationError` with a message that helps the agent. The agent and the logs get it, so never include a secret. For other errors, they only get the type.
- **Where tools run:** in the backend, not in the sandbox. Send requests with `ApiClient` from [http.py](../src/capri/core/integrations/http.py), which needs HTTPS, has a timeout, doesn't follow redirects and never uses saved logins. Don't let the agent choose which server gets a secret. Check values in a path with `check_path_value`.
- **Private data:** only return what the agent needs, instead of the whole response. Check whether text from the agent can do something else, such as GitLab's quick actions.
- **Changes:** mark tools that change something with `makes_changes`, and say "Only use this if you were asked to." in their descriptions. A test checks that they match. If it isn't clear whether a change worked, say so in the error, so that it isn't made twice.

[IntegrationManager](../src/capri/core/integrations/manager.py) connects instances to the [secrets and variables](../src/capri/core/variables/store.py), which don't depend on integrations. Enabled instances with missing values are skipped.
