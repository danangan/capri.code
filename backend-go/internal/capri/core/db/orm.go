package db

import (
	"crypto/rand"
	"encoding/json"
	"fmt"
	"strings"
	"time"
)

// JSONText is JSON stored as TEXT, which the tables check with json_valid.
type JSONText = string

func MarshalJSON(value any) string {
	data, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return string(data)
}

// ToText is a fixed-width UTC timestamp, so timestamps sort correctly as text.
func ToText(value time.Time) string {
	return value.UTC().Format("2006-01-02T15:04:05.000000+00:00")
}

func Now() string { return ToText(time.Now()) }

func UUID() string {
	var bytes [16]byte
	if _, err := rand.Read(bytes[:]); err != nil {
		panic(err)
	}
	bytes[6] = bytes[6]&0x0f | 0x40
	bytes[8] = bytes[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", bytes[0:4], bytes[4:6], bytes[6:8], bytes[8:10], bytes[10:16])
}

// Contains mirrors orm.contains: whether any of the columns contains search. An empty
// search matches any row.
func Contains(search string, columns ...string) (string, []any) {
	if search == "" {
		return "1 = 1", nil
	}
	parts := make([]string, 0, len(columns))
	args := make([]any, 0, len(columns))
	lower := strings.ToLower(search)
	for _, column := range columns {
		parts = append(parts, fmt.Sprintf("instr(lower(coalesce(%s, '')), ?) > 0", column))
		args = append(args, lower)
	}
	return "(" + strings.Join(parts, " OR ") + ")", args
}
