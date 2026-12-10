package security

// Best-effort removal of secrets from text. Can't find encoded or unlabelled ones.

import (
	"regexp"
	"strings"
)

const Placeholder = "[REDACTED_SECRET]"

var patterns = []*regexp.Regexp{
	// Private keys, including ones cut off by `head`
	regexp.MustCompile(`(?s)-----BEGIN [A-Z0-9 ]{0,30}PRIVATE KEY(?: BLOCK)?-----(?:.{0,1000}?-----END [A-Z0-9 ]{0,30}PRIVATE KEY(?: BLOCK)?-----|(?:\\[nr]|[A-Za-z0-9+/=\s]){40,})`),
	// Well-known token formats
	regexp.MustCompile(`(?m)\b(?:gh[pousr]_[\w.-]{20,}|github_pat_\w{20,}|glpat-[\w-]{20,}|hf_[A-Za-z0-9]{30,}|rpa_[A-Za-z0-9]{30,}|(?:AKIA|ASIA)[A-Z0-9]{16}|AIza[\w-]{35}|xox[a-z]-[\w-]{10,}|[rs]k_live_\w{16,}|npm_[A-Za-z0-9]{36}|pypi-[\w-]{50,})`),
	// OpenAI and Anthropic. Needs a digit, unlike CSS classes such as sk-loading-...
	regexp.MustCompile(`\bsk-(?:[\w-]{0,200}\d)[\w-]{20,}`),
	// JWT
	regexp.MustCompile(`\beyJ[\w-]{10,}\.eyJ[\w-]{10,}\.[\w-]+`),
	// Authorization headers
	regexp.MustCompile(`(?i)\bauthorization\\?["']?\s{0,5}[:=]\s{0,5}\\?["']?(?:basic|bearer|token)\s{1,5}(?P<secret>[\w+/=.~-]{8,})`),
	// A password in a URL, unless it's a variable
	regexp.MustCompile(`://[^\s/:@"']{0,200}:(?P<secret>[^\s/@"']{1,500})@`),
	// As in .env files: not variables or code, such as API_KEY=os.environ["API_KEY"]
	regexp.MustCompile(`(?i)(?:^|[^A-Za-z0-9_$])[A-Z0-9_]{0,60}(?:PASSWORD|PASSWD|PASSPHRASE|SECRET|SECRET_KEY_BASE|TOKEN|API_?KEY|(?:SECRET|ACCESS|PRIVATE|ENCRYPTION)_KEY)=["']?(?P<secret>[^\s"'\\,;]{4,})`),
}

// Also matches harmless code, such as `password: string`
var likelySecretPatterns = []*regexp.Regexp{
	regexp.MustCompile(`(?i)(?:^|[^\w-])[\w-]{0,60}(?:passwo?r?d|passphrase|secret|token|api[_-]?key|(?:secret|access|private|encryption)[_-]?key|credential)[\w-]{0,20}\\?["']?\s{0,5}[:=]\s{0,5}\\?["'](?P<secret>[^"'\n]{1,500})`),
	regexp.MustCompile(`(?i)(?:^|[^\w-])[\w-]{0,60}(?:passwo?r?d|passphrase|secret|token|api[_-]?key|(?:secret|access|private|encryption)[_-]?key|credential)[\w-]{0,20}\\?["']?\s{0,5}[:=]\s{0,5}(?P<secret>[^\s"',;]{8,})`),
}

var secretName = regexp.MustCompile(`(?i)passwo?r?d|passphrase|secret|token|credential|authorization|(?:api|secret|access|private|encryption)[_-]?key`)

// Redact is for text the agent uses, so it only removes what's very likely a secret.
func Redact(text string) string {
	return redactWith(text, patterns)
}

// RedactValues replaces these exact values, such as the secrets the user saved in
// Settings, wherever they appear. Redact only knows well-known formats, so a value it
// doesn't recognize, such as a password, would otherwise reach the model.
func RedactValues(text string, values []string) string {
	for _, value := range values {
		text = strings.ReplaceAll(text, value, Placeholder)
	}
	return text
}

// RedactLog is for text or JSON that's only read by people, so it removes more.
func RedactLog(value any) any {
	switch typed := value.(type) {
	case string:
		return redactWith(Redact(typed), likelySecretPatterns)
	case []any:
		out := make([]any, len(typed))
		for i, item := range typed {
			out[i] = RedactLog(item)
		}
		return out
	case map[string]any:
		out := make(map[string]any, len(typed))
		for key, item := range typed {
			if text, ok := item.(string); ok && text != "" && secretName.MatchString(key) {
				out[key] = Placeholder
			} else {
				out[key] = RedactLog(item)
			}
		}
		return out
	default:
		return value
	}
}

func redactWith(text string, list []*regexp.Regexp) string {
	for _, pattern := range list {
		text = replaceSecret(pattern, text)
	}
	return text
}

// replaceSecret replaces only the `secret` group, or the whole match if there isn't one.
func replaceSecret(pattern *regexp.Regexp, text string) string {
	group := pattern.SubexpIndex("secret")
	matches := pattern.FindAllStringSubmatchIndex(text, -1)
	if len(matches) == 0 {
		return text
	}
	var out strings.Builder
	last := 0
	for _, match := range matches {
		start, end := match[0], match[1]
		if group >= 0 {
			start, end = match[group*2], match[group*2+1]
		}
		if start < 0 || end < 0 {
			continue
		}
		out.WriteString(text[last:start])
		out.WriteString(Placeholder)
		last = end
	}
	out.WriteString(text[last:])
	return out.String()
}
