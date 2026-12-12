package tools

import (
	"context"
	"net"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/danangan/capri/backend-go/pkg/agent"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/skills"
)

func TestCalculator(t *testing.T) {
	tool := Calculator()
	cases := map[string]string{
		"6*7":             "42",
		"2 * (3 + 4) ^ 2": "98",
		"sqrt(16)":        "4",
		"1/2":             "0.5",
		"7 // 2":          "3",
		"7 % 4":           "3",
	}
	for expression, want := range cases {
		got, err := tool.Run(context.Background(), nil, map[string]any{"expression": expression})
		if err != nil {
			t.Fatalf("%q: %v", expression, err)
		}
		if got != want {
			t.Errorf("%q = %q, want %q", expression, got, want)
		}
	}
	got, _ := tool.Run(context.Background(), nil, map[string]any{"expression": "1/0"})
	if got != "Error: division by zero" {
		t.Errorf("1/0 = %q", got)
	}
}

func TestBuildURL(t *testing.T) {
	integration := api_integration.ApiIntegration{
		Name: "GitLab", BaseURL: "https://gitlab.example.com/api/v4",
	}
	valid := map[string]string{
		"/projects?per_page=5":                   "https://gitlab.example.com/api/v4/projects?per_page=5",
		"projects":                               "https://gitlab.example.com/api/v4/projects",
		"":                                       "https://gitlab.example.com/api/v4/",
		"https://GITLAB.example.com/api/v4/user": "https://GITLAB.example.com/api/v4/user",
	}
	for path, want := range valid {
		got, err := BuildURL(integration, path)
		if err != nil || got != want {
			t.Errorf("BuildURL(%q) = %q, %v; want %q", path, got, err, want)
		}
	}
	invalid := []string{
		"https://evil.example.com/api/v4/user",
		"https://gitlab.example.com.evil.com/api/v4",
		"https://token@evil.example.com/api/v4",
		"http://gitlab.example.com/api/v4/user",
		"https://gitlab.example.com/other",
		"https://gitlab.example.com/api/v4x",
		"/../../admin",
		"/a#fragment",
	}
	for _, path := range invalid {
		if _, err := BuildURL(integration, path); err == nil {
			t.Errorf("BuildURL(%q) was allowed", path)
		}
	}
}

func TestBuildCommandRejectsBadRequests(t *testing.T) {
	integration := api_integration.ApiIntegration{
		Name: "GitLab", BaseURL: "https://gitlab.example.com/api/v4", Secret: "secret",
	}
	url := "https://gitlab.example.com/api/v4/user"
	if _, err := BuildCommand(integration, url, "TRACE", nil, nil); err == nil {
		t.Error("TRACE was allowed")
	}
	if _, err := BuildCommand(integration, url, "GET", []string{"Authorization: Bearer x"}, nil); err == nil {
		t.Error("an Authorization header was allowed")
	}
	if _, err := BuildCommand(integration, url, "GET", []string{"X-A: 1\r\nX-B: 2"}, nil); err == nil {
		t.Error("a multi-line header was allowed")
	}
	command, err := BuildCommand(integration, url, "POST", []string{"Content-Type: application/json"}, stringPtr(`{"a":1}`))
	if err != nil {
		t.Fatal(err)
	}
	if contains(command, "secret") {
		t.Fatalf("command leaked secret: %s", command)
	}
	if !contains(command, `Authorization: Bearer ${CAPRI_API_INTEGRATION_BEARER}`) || !contains(command, "HTTP status: ") {
		t.Fatalf("command = %s", command)
	}
}

func TestAddCredsOnlyChangesGit(t *testing.T) {
	command := "echo hi && git clone https://github.com/a/b.git . | head"
	got, err := AddCreds(command, func(args []string) ([]string, error) {
		return append([]string{args[0], "-c", "cred"}, args[1:]...), nil
	})
	if err != nil {
		t.Fatal(err)
	}
	want := "echo hi && git -c cred clone https://github.com/a/b.git . | head"
	if got != want {
		t.Fatalf("got %q, want %q", got, want)
	}
}

func TestAddressAllowed(t *testing.T) {
	if AddressAllowed(nil) {
		t.Error("nil is allowed")
	}
	for _, address := range []string{"127.0.0.1", "10.0.0.1", "192.168.1.1", "::1", "169.254.1.1"} {
		if AddressAllowed(parseIP(address)) {
			t.Errorf("%s is allowed", address)
		}
	}
	if !AddressAllowed(parseIP("93.184.216.34")) {
		t.Error("a public address is blocked")
	}
}

func contains(text, part string) bool { return strings.Contains(text, part) }

func stringPtr(value string) *string { return &value }

func parseIP(value string) net.IP { return net.ParseIP(value) }

type fakeGit struct{}

func (fakeGit) Request(string, string, any) (any, error)    { return nil, nil }
func (fakeGit) AuthCommand(args []string) ([]string, error) { return args, nil }
func (fakeGit) IdentityCommand(args []string) []string      { return args }
func (fakeGit) DefaultBranch(string) (string, error)        { return "main", nil }

func TestNonPushGitCommandsWorkWithoutARepo(t *testing.T) {
	context := &agent.AgentContext{GitHelper: fakeGit{}}
	if got := refusal(context, "git status", ""); got != "" {
		t.Fatalf("git status was refused: %s", got)
	}
	if got := refusal(context, "git push origin feature", ""); !strings.Contains(got, "set repo") {
		t.Fatalf("a push without a repo = %q", got)
	}
	if got := refusal(context, "git push origin main", "o/r"); !strings.Contains(got, "base or default") {
		t.Fatalf("a push to main = %q", got)
	}
}

func TestSkillToolsAreBound(t *testing.T) {
	location := filepath.Join(t.TempDir(), "SKILL.md")
	if err := os.WriteFile(location, []byte("---\nname: review-code\ndescription: Review a change\n---\n# Review"), 0o600); err != nil {
		t.Fatal(err)
	}
	skillList := []skills.Skill{{Name: "review-code", Description: "Review a change", Location: location}}
	created := CreateTools(nil, 1024, nil, skillList, nil)
	byName := map[string]agent.ToolBinding{}
	for _, tool := range created {
		byName[tool.Definition.Function.Name] = tool
	}
	for _, name := range []string{"list_all_skills", "find_skills", "load_skills"} {
		if _, ok := byName[name]; !ok {
			t.Fatalf("%s isn't there", name)
		}
	}
	listed, err := byName["list_all_skills"].Run(context.Background(), nil, map[string]any{})
	if err != nil || !strings.Contains(listed, "review-code: Review a change") {
		t.Fatalf("list_all_skills = %q, %v", listed, err)
	}
	found, err := byName["find_skills"].Run(context.Background(), nil, map[string]any{"search": "review"})
	if err != nil || !strings.Contains(found, "review-code") {
		t.Fatalf("find_skills = %q, %v", found, err)
	}
	got, err := byName["load_skills"].Run(context.Background(), nil, map[string]any{"skill_name": "review-code"})
	if err != nil || !strings.Contains(got, "# Review") || strings.Contains(got, "description:") {
		t.Fatalf("load_skills = %q, %v", got, err)
	}
	if len(CreateTools(nil, 1024, nil, nil, nil)) != len(created)-3 {
		t.Fatal("the skill tools are there without skills")
	}
}

func TestListSecretsToolIsOfferedOnlyWhenSecretsExist(t *testing.T) {
	without := CreateTools(nil, 1024, nil, nil, nil)
	for _, tool := range without {
		if tool.Definition.Function.Name == "list_secrets" {
			t.Fatal("list_secrets is offered without secrets")
		}
	}
	metas := []agent.SecretMeta{{Name: "OPENAI_API_KEY", Description: "Key for evals", SetInEnv: true}, {Name: "NOT_SET", Description: "missing", SetInEnv: false}}
	withSecrets := CreateTools(nil, 1024, nil, nil, metas)
	byName := map[string]agent.ToolBinding{}
	for _, tool := range withSecrets {
		byName[tool.Definition.Function.Name] = tool
	}
	tool, ok := byName["list_secrets"]
	if !ok {
		t.Fatal("list_secrets isn't there")
	}
	got, err := tool.Run(context.Background(), &agent.AgentContext{SecretMetas: metas}, map[string]any{})
	if err != nil {
		t.Fatal(err)
	}
	for _, want := range []string{"OPENAI_API_KEY", "Key for evals", "set_in_env", "NOT_SET"} {
		if !strings.Contains(got, want) {
			t.Fatalf("list_secrets missing %q: %s", want, got)
		}
	}
	for _, bad := range []string{"sk-", "value", "secret_value"} {
		if strings.Contains(strings.ToLower(got), bad) {
			t.Fatalf("list_secrets leaked %q: %s", bad, got)
		}
	}
}

func TestGhRefusal(t *testing.T) {
	allowed := [][]string{
		{"issue", "list", "-R", "o/r", "--json", "number,title"},
		{"api", "repos/o/r/issues", "--jq", ".[].title"},
		{"pr", "view", "1", "-R", "o/r"},
		{"pr", "merge", "1", "-R", "o/r", "--squash", "--delete-branch"},
	}
	for _, args := range allowed {
		if problem := GhRefusal(args); problem != "" {
			t.Errorf("%v refused: %s", args, problem)
		}
	}
	refused := [][]string{
		{},
		{"auth", "token"},
		{"config", "set", "pager", "sh"},
		{"extension", "install", "x/y"},
		{"my-alias"},
		{"repo", "clone", "o/r"},
		{"api", "--hostname", "evil.example", "user"},
		{"api", "--hostname=evil.example", "user"},
	}
	for _, args := range refused {
		if GhRefusal(args) == "" {
			t.Errorf("%v allowed", args)
		}
	}
}

func TestGhCommandQuotesArgsAndKeepsTheTokenOutOfCommand(t *testing.T) {
	command := GhCommand([]string{"issue", "list", "--jq", ".[] | .title; rm -rf /"})
	if !strings.Contains(command, `env GH_TOKEN="$GH_TOKEN" GH_CONFIG_DIR="$dir/config"`) {
		t.Errorf("token env not referenced: %s", command)
	}
	if strings.Contains(command, "ghp_secret") {
		t.Errorf("token leaked into command: %s", command)
	}
	if !strings.Contains(command, "GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1") {
		t.Errorf("git config not isolated: %s", command)
	}
	if !strings.Contains(command, `cd /; rm -rf "$dir"; exit $status`) {
		t.Errorf("temp dir not cleaned up: %s", command)
	}
	if !strings.Contains(command, `gh issue list --jq '.[] | .title; rm -rf /'`) {
		t.Errorf("args not quoted: %s", command)
	}
}

// Some models wrap each argument in quotes even though arguments aren't run through a
// shell, which used to make gh refuse "issue".
func TestRunGhCommandDropsQuotesAroundArguments(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: capriHelper(), SandboxProvider: sandbox}
	raw := []any{`"issue"`, `"list"`, `"-R"`, `"o/r"`, `"--json"`, `"number,title"`}
	out, err := RunGhCommand().Run(context.Background(), toolContext, map[string]any{"args": raw})
	if err != nil {
		t.Fatal(err)
	}
	if strings.HasPrefix(out, "Refused:") || strings.HasPrefix(out, "Error:") {
		t.Fatalf("refused: %s", out)
	}
	if len(sandbox.commands) != 1 {
		t.Fatalf("ran %q, want one command", sandbox.commands)
	}
	if !strings.Contains(sandbox.commands[0], "gh issue list -R o/r --json number,title") {
		t.Errorf("arguments still quoted: %s", sandbox.commands[0])
	}
}

type recordingSandbox struct {
	commands       []string
	commandSecrets [][]agent.SecretEnv
}

func (*recordingSandbox) Instructions() string { return "" }
func (*recordingSandbox) Create(string) error  { return nil }
func (*recordingSandbox) Stop(string) error    { return nil }
func (*recordingSandbox) Discard(string) error { return nil }
func (s *recordingSandbox) RunCommand(_ context.Context, _ string, command string, commandSecrets []agent.SecretEnv) agent.CommandResult {
	s.commands = append(s.commands, command)
	s.commandSecrets = append(s.commandSecrets, append([]agent.SecretEnv(nil), commandSecrets...))
	return agent.CommandResult{}
}

func TestRunGhCommandPassesTokenViaCommandSecretsNotCommand(t *testing.T) {
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", GitHelper: capriHelper(), SandboxProvider: sandbox}
	out, err := RunGhCommand().Run(context.Background(), toolContext, map[string]any{"args": []any{"issue", "list", "-R", "o/r"}})
	if err != nil {
		t.Fatal(err)
	}
	if strings.HasPrefix(out, "Refused:") || strings.HasPrefix(out, "Error:") {
		t.Fatalf("refused: %s", out)
	}
	if len(sandbox.commands) != 1 || len(sandbox.commandSecrets) != 1 {
		t.Fatalf("ran %#v secrets %#v", sandbox.commands, sandbox.commandSecrets)
	}
	if strings.Contains(sandbox.commands[0], "token") {
		t.Fatalf("token leaked into command: %s", sandbox.commands[0])
	}
	secrets := sandbox.commandSecrets[0]
	if len(secrets) != 1 || secrets[0].Name != "GH_TOKEN" || secrets[0].Value != "token" {
		t.Fatalf("unexpected secrets: %#v", secrets)
	}
}

func TestAuthenticatedCurlPassesSecretViaCommandSecretsNotCommand(t *testing.T) {
	integration := api_integration.ApiIntegration{Name: "gitlab", Description: "GitLab", BaseURL: "https://gitlab.example.com/api/v4", Secret: "super-secret"}
	bindings := CreateAPITools([]api_integration.ApiIntegration{integration})
	var curl agent.ToolBinding
	for _, b := range bindings {
		if b.Definition.Function.Name == "authenticated_curl" {
			curl = b
		}
	}
	sandbox := &recordingSandbox{}
	toolContext := &agent.AgentContext{TaskID: "task", SandboxProvider: sandbox}
	out, err := curl.Run(context.Background(), toolContext, map[string]any{"name": "gitlab", "path": "/projects", "method": "GET"})
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(out, "super-secret") {
		t.Fatalf("secret leaked into output: %s", out)
	}
	if len(sandbox.commands) != 1 || len(sandbox.commandSecrets) != 1 {
		t.Fatalf("ran %#v secrets %#v", sandbox.commands, sandbox.commandSecrets)
	}
	if strings.Contains(sandbox.commands[0], "super-secret") {
		t.Fatalf("secret leaked into command: %s", sandbox.commands[0])
	}
	if !strings.Contains(sandbox.commands[0], "${CAPRI_API_INTEGRATION_BEARER}") {
		t.Fatalf("command missing env placeholder: %s", sandbox.commands[0])
	}
	secrets := sandbox.commandSecrets[0]
	if len(secrets) != 1 || secrets[0].Name != "CAPRI_API_INTEGRATION_BEARER" || secrets[0].Value != "super-secret" {
		t.Fatalf("unexpected secrets: %#v", secrets)
	}
}

func TestSecretCommandConstructionHasNoRawInterpolation(t *testing.T) {
	// Guard against regressions: gh/API integration secrets must not be interpolated
	// into command strings (they would appear in host process argv). They must be
	// passed via sandbox env/prelude and referenced by env var name.
	for _, tc := range []struct {
		name   string
		path   string
		forbid []string
	}{
		{name: "gh tool", path: "gh.go", forbid: []string{"GH_TOKEN=`", "GH_TOKEN=" + "`", "shellQuote(token)"}},
		{name: "api integration tool", path: "api_integration.go", forbid: []string{"Authorization: Bearer \" + integration.Secret", "shellQuote(integration.Secret)"}},
	} {
		data, err := os.ReadFile(tc.path)
		if err != nil {
			t.Fatalf("%s: %v", tc.name, err)
		}
		src := string(data)
		for _, bad := range tc.forbid {
			if strings.Contains(src, bad) {
				t.Fatalf("%s: found forbidden secret-interpolation pattern %q", tc.name, bad)
			}
		}
	}
}
