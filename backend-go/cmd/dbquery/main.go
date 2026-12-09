// Command dbquery prints a read-only query's rows as JSON. It's for the verify-capri
// skill's `v db`, and isn't part of the app.
//
//	dbquery <database> <sql>
package main

import (
	"encoding/json"
	"fmt"
	"os"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
)

func main() {
	if len(os.Args) != 3 {
		fmt.Fprintln(os.Stderr, "usage: dbquery <database> <sql>")
		os.Exit(2)
	}
	if err := query(os.Args[1], os.Args[2]); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

func query(path, sql string) error {
	if _, err := os.Stat(path); err != nil {
		return err
	}
	engine, err := db.Connect(path, true, "")
	if err != nil {
		return err
	}
	defer engine.Close()
	rows, err := engine.DB.Query(sql)
	if err != nil {
		return err
	}
	defer rows.Close()
	columns, err := rows.Columns()
	if err != nil {
		return err
	}
	results := []map[string]any{}
	for rows.Next() {
		values := make([]any, len(columns))
		pointers := make([]any, len(columns))
		for i := range values {
			pointers[i] = &values[i]
		}
		if err := rows.Scan(pointers...); err != nil {
			return err
		}
		row := map[string]any{}
		for i, column := range columns {
			if text, ok := values[i].([]byte); ok {
				values[i] = string(text)
			}
			row[column] = values[i]
		}
		results = append(results, row)
	}
	if err := rows.Err(); err != nil {
		return err
	}
	encoded, err := json.MarshalIndent(results, "", "  ")
	if err != nil {
		return err
	}
	fmt.Println(string(encoded))
	return nil
}
