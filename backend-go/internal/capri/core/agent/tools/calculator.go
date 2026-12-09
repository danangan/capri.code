package tools

import (
	"context"
	"fmt"
	"math"
	"strconv"
	"strings"
	"unicode"

	"github.com/danangrahma/capri-backend-go/internal/capri/core"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/agent"
)

const (
	maxExpressionChars = 500
	maxPowerBits       = 10000
)

// Calculator evaluates a math expression.
func Calculator() agent.ToolBinding {
	return agent.ToolBinding{
		Definition: core.Tool{
			Type: "function",
			Function: core.ToolFunction{
				Name:        "calculator",
				Description: "Evaluate a math expression, e.g. `2 * (3 + 4) ^ 2`. Supports + - * / // % ^, pi, e, abs, round, sqrt, exp, ln, log (base 10), log2, sin, cos, tan (radians), floor and ceil.",
				Parameters: map[string]any{
					"type": "object",
					"properties": map[string]any{
						"expression": map[string]any{"type": "string", "description": "The expression to evaluate"},
					},
					"required": []string{"expression"},
				},
			},
		},
		Run: func(ctx context.Context, toolContext *agent.AgentContext, args map[string]any) (string, error) {
			expression := stringArg(args, "expression")
			if len(expression) > maxExpressionChars {
				return fmt.Sprintf("Error: the expression is over %d characters", maxExpressionChars), nil
			}
			value, err := evaluateExpression(expression)
			if err != nil {
				return "Error: " + err.Error(), nil
			}
			return formatNumber(value), nil
		},
	}
}

func formatNumber(value float64) string {
	if value == math.Trunc(value) && math.Abs(value) < 1e15 {
		return strconv.FormatInt(int64(value), 10)
	}
	return strconv.FormatFloat(value, 'g', -1, 64)
}

type expressionParser struct {
	text  string
	index int
}

func evaluateExpression(text string) (float64, error) {
	parser := &expressionParser{text: strings.TrimSpace(text)}
	value, err := parser.parseExpression()
	if err != nil {
		return 0, err
	}
	parser.skipSpace()
	if parser.index != len(parser.text) {
		return 0, fmt.Errorf("unsupported syntax: %s", parser.text[parser.index:])
	}
	return value, nil
}

func (p *expressionParser) skipSpace() {
	for p.index < len(p.text) && unicode.IsSpace(rune(p.text[p.index])) {
		p.index++
	}
}

func (p *expressionParser) peek() byte {
	p.skipSpace()
	if p.index < len(p.text) {
		return p.text[p.index]
	}
	return 0
}

func (p *expressionParser) parseExpression() (float64, error) {
	left, err := p.parseTerm()
	if err != nil {
		return 0, err
	}
	for {
		switch p.peek() {
		case '+':
			p.index++
			right, err := p.parseTerm()
			if err != nil {
				return 0, err
			}
			left += right
		case '-':
			p.index++
			right, err := p.parseTerm()
			if err != nil {
				return 0, err
			}
			left -= right
		default:
			return left, nil
		}
	}
}

func (p *expressionParser) parseTerm() (float64, error) {
	left, err := p.parseUnary()
	if err != nil {
		return 0, err
	}
	for {
		switch {
		case strings.HasPrefix(p.text[p.index:], "//") && p.index+2 <= len(p.text):
			p.index += 2
			right, err := p.parseUnary()
			if err != nil {
				return 0, err
			}
			if right == 0 {
				return 0, fmt.Errorf("division by zero")
			}
			left = math.Floor(left / right)
		case p.peek() == '*':
			p.index++
			right, err := p.parseUnary()
			if err != nil {
				return 0, err
			}
			left *= right
		case p.peek() == '/':
			p.index++
			right, err := p.parseUnary()
			if err != nil {
				return 0, err
			}
			if right == 0 {
				return 0, fmt.Errorf("division by zero")
			}
			left /= right
		case p.peek() == '%':
			p.index++
			right, err := p.parseUnary()
			if err != nil {
				return 0, err
			}
			if right == 0 {
				return 0, fmt.Errorf("modulo by zero")
			}
			left = math.Mod(left, right)
		default:
			return left, nil
		}
	}
}

func (p *expressionParser) parseUnary() (float64, error) {
	switch p.peek() {
	case '+':
		p.index++
		return p.parseUnary()
	case '-':
		p.index++
		value, err := p.parseUnary()
		return -value, err
	default:
		return p.parsePower()
	}
}

func (p *expressionParser) parsePower() (float64, error) {
	left, err := p.parsePrimary()
	if err != nil {
		return 0, err
	}
	if p.peek() == '^' {
		p.index++
		right, err := p.parseUnary()
		if err != nil {
			return 0, err
		}
		if left < 0 && right != math.Trunc(right) {
			return 0, fmt.Errorf("the result isn't a real number")
		}
		if left == math.Trunc(left) && right == math.Trunc(right) &&
			bits(float64(int64(left)))*int(math.Abs(right)) > maxPowerBits {
			return 0, fmt.Errorf("the power is too large")
		}
		return math.Pow(left, right), nil
	}
	return left, nil
}

func bits(value float64) int {
	n := int64(value)
	count := 0
	for n != 0 {
		count++
		n /= 2
	}
	return count
}

func (p *expressionParser) parsePrimary() (float64, error) {
	p.skipSpace()
	if p.index >= len(p.text) {
		return 0, fmt.Errorf("unexpected end of expression")
	}
	if p.text[p.index] == '(' {
		p.index++
		value, err := p.parseExpression()
		if err != nil {
			return 0, err
		}
		if p.peek() != ')' {
			return 0, fmt.Errorf("missing )")
		}
		p.index++
		return value, nil
	}
	start := p.index
	for p.index < len(p.text) && (unicode.IsLetter(rune(p.text[p.index])) || p.text[p.index] == '_' || p.text[p.index] == '.') {
		p.index++
	}
	if start != p.index {
		name := p.text[start:p.index]
		if p.peek() == '(' {
			p.index++
			var args []float64
			if p.peek() != ')' {
				for {
					value, err := p.parseExpression()
					if err != nil {
						return 0, err
					}
					args = append(args, value)
					if p.peek() != ',' {
						break
					}
					p.index++
				}
			}
			if p.peek() != ')' {
				return 0, fmt.Errorf("missing )")
			}
			p.index++
			return callFunction(name, args)
		}
		switch name {
		case "pi":
			return math.Pi, nil
		case "e":
			return math.E, nil
		}
		return 0, fmt.Errorf("unsupported syntax: %s", name)
	}
	start = p.index
	for p.index < len(p.text) && (unicode.IsDigit(rune(p.text[p.index])) || p.text[p.index] == '.') {
		p.index++
	}
	if start == p.index {
		return 0, fmt.Errorf("unsupported syntax: %s", p.text[p.index:])
	}
	value, err := strconv.ParseFloat(p.text[start:p.index], 64)
	if err != nil {
		return 0, err
	}
	return value, nil
}

func callFunction(name string, args []float64) (float64, error) {
	need := func(count int) error {
		if len(args) != count {
			return fmt.Errorf("%s takes %d argument(s)", name, count)
		}
		return nil
	}
	switch name {
	case "abs":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Abs(args[0]), nil
	case "round":
		if len(args) == 1 {
			return math.Round(args[0]), nil
		}
		if len(args) == 2 {
			factor := math.Pow(10, args[1])
			return math.Round(args[0]*factor) / factor, nil
		}
		return 0, fmt.Errorf("round takes 1 or 2 arguments")
	case "sqrt":
		if err := need(1); err != nil || args[0] < 0 {
			return 0, fmt.Errorf("math domain error")
		}
		return math.Sqrt(args[0]), nil
	case "exp":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Exp(args[0]), nil
	case "ln":
		if err := need(1); err != nil || args[0] <= 0 {
			return 0, fmt.Errorf("math domain error")
		}
		return math.Log(args[0]), nil
	case "log":
		if err := need(1); err != nil || args[0] <= 0 {
			return 0, fmt.Errorf("math domain error")
		}
		return math.Log10(args[0]), nil
	case "log2":
		if err := need(1); err != nil || args[0] <= 0 {
			return 0, fmt.Errorf("math domain error")
		}
		return math.Log2(args[0]), nil
	case "sin":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Sin(args[0]), nil
	case "cos":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Cos(args[0]), nil
	case "tan":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Tan(args[0]), nil
	case "floor":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Floor(args[0]), nil
	case "ceil":
		if err := need(1); err != nil {
			return 0, err
		}
		return math.Ceil(args[0]), nil
	default:
		return 0, fmt.Errorf("unsupported function: %s", name)
	}
}
