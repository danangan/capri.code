package tools

// Turns a web page into text for the agent.

import (
	"fmt"
	"net/url"
	"regexp"
	"strings"

	"golang.org/x/net/html"
)

const chunkChars = 2000

var blockTags = map[string]bool{
	"address": true, "article": true, "aside": true, "blockquote": true, "dd": true,
	"div": true, "dl": true, "dt": true, "footer": true, "form": true, "h1": true,
	"h2": true, "h3": true, "h4": true, "h5": true, "h6": true, "header": true,
	"li": true, "main": true, "nav": true, "ol": true, "p": true, "pre": true,
	"section": true, "table": true, "tr": true, "ul": true,
}

var skipTags = map[string]bool{
	"script": true, "style": true, "svg": true, "noscript": true, "template": true,
}

var textTypes = map[string]bool{
	"application/json": true, "application/xml": true, "application/javascript": true,
}

var multipleNewlines = regexp.MustCompile(`\n\s*\n`)

type PageError struct{ Message string }

func (e *PageError) Error() string { return e.Message }

func htmlToText(body []byte, pageURL string) (string, error) {
	document, err := html.Parse(strings.NewReader(string(body)))
	if err != nil {
		return "", err
	}
	var builder strings.Builder
	var render func(*html.Node)
	render = func(node *html.Node) {
		switch node.Type {
		case html.TextNode:
			builder.WriteString(node.Data)
			return
		case html.ElementNode:
			if skipTags[node.Data] {
				return
			}
			if node.Data == "a" {
				label := strings.TrimSpace(textContent(node))
				if label != "" {
					isLink := false
					for _, attribute := range node.Attr {
						if attribute.Key == "href" {
							if resolved, err := url.Parse(attribute.Val); err == nil {
								base, _ := url.Parse(pageURL)
								builder.WriteString("[" + label + "](" + base.ResolveReference(resolved).String() + ")")
								isLink = true
							}
							break
						}
					}
					if isLink {
						return
					}
				}
			}
			if node.Data == "br" {
				builder.WriteString("\n")
				return
			}
			if blockTags[node.Data] {
				builder.WriteString("\n")
			}
			for child := node.FirstChild; child != nil; child = child.NextSibling {
				render(child)
			}
			if node.Data == "td" || node.Data == "th" {
				builder.WriteString(" ")
			}
			if blockTags[node.Data] {
				builder.WriteString("\n")
			}
			return
		}
		for child := node.FirstChild; child != nil; child = child.NextSibling {
			render(child)
		}
	}
	render(document)
	return builder.String(), nil
}

func textContent(node *html.Node) string {
	var builder strings.Builder
	var walk func(*html.Node)
	walk = func(current *html.Node) {
		if current.Type == html.TextNode {
			builder.WriteString(current.Data)
		}
		for child := current.FirstChild; child != nil; child = child.NextSibling {
			walk(child)
		}
	}
	walk(node)
	return builder.String()
}

// ToText turns the response body into the page's text.
func ToText(contentType, pageURL string, body []byte) (string, error) {
	var text string
	if contentType == "text/html" || contentType == "application/xhtml+xml" {
		converted, err := htmlToText(body, pageURL)
		if err != nil {
			return "", &PageError{Message: "the page couldn't be read"}
		}
		text = converted
	} else if strings.HasPrefix(contentType, "text/") || textTypes[contentType] ||
		strings.HasSuffix(contentType, "+json") || strings.HasSuffix(contentType, "+xml") {
		text = string(body)
	} else {
		return "", &PageError{Message: fmt.Sprintf("unsupported content type: %s", contentType)}
	}
	text = strings.TrimSpace(multipleNewlines.ReplaceAllString(text, "\n\n"))
	if text == "" {
		return "", &PageError{Message: "the page has no text, it may need JavaScript"}
	}
	return text, nil
}

// SelectText shortens the text to the parts that share the most words with the
// question, or to the start if there's no question.
func SelectText(text, question string, maxChars int) string {
	if len(text) <= maxChars {
		return text
	}
	var chunks []string
	for i := 0; i < len(text); i += chunkChars {
		end := i + chunkChars
		if end > len(text) {
			end = len(text)
		}
		chunks = append(chunks, text[i:end])
	}
	words := map[string]bool{}
	for _, word := range regexp.MustCompile(`\w+`).FindAllString(strings.ToLower(question), -1) {
		if len(word) > 2 {
			words[word] = true
		}
	}
	scores := make([]int, len(chunks))
	for i, chunk := range chunks {
		lower := strings.ToLower(chunk)
		for word := range words {
			if strings.Contains(lower, word) {
				scores[i]++
			}
		}
	}
	keep := maxChars / chunkChars
	if keep < 1 {
		keep = 1
	}
	chosen := make([]int, len(chunks))
	for i := range chosen {
		chosen[i] = i
	}
	// Stable sort by score, descending: ties keep the page's order
	for i := 0; i < len(chosen); i++ {
		for j := i + 1; j < len(chosen); j++ {
			if scores[chosen[j]] > scores[chosen[i]] {
				chosen[i], chosen[j] = chosen[j], chosen[i]
			}
		}
	}
	selected := append([]int(nil), chosen[:min(keep, len(chosen))]...)
	for i := 0; i < len(selected); i++ {
		for j := i + 1; j < len(selected); j++ {
			if selected[j] < selected[i] {
				selected[i], selected[j] = selected[j], selected[i]
			}
		}
	}
	parts := make([]string, 0, len(selected))
	for _, index := range selected {
		parts = append(parts, chunks[index])
	}
	joined := strings.Join(parts, "\n[…]\n")
	if len(joined) > maxChars {
		joined = joined[:maxChars]
	}
	return joined
}

func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}
