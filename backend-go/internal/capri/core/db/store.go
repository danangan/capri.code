package db

import (
	"context"
	"database/sql"
	"errors"
	"os"
)

// Row is a row as column name -> value.
type Row = map[string]any

// Page is a page of items and the total number of matching items.
type Page[T any] struct {
	Items []T `json:"items"`
	Total int `json:"total"`
}

// BaseStore mirrors db.store.BaseStore: it opens the DB at path, and creates its tables
// if it's new. Use Session to read, or to write when its first statement writes.
// Anything that reads and then writes uses Transaction: SQLite can't wait for another
// process to finish writing once a deferred transaction has read, and fails at once.
type BaseStore struct {
	Path   string
	Engine *Engine
}

func NewBaseStore(path string) (*BaseStore, error) {
	engine, err := CreateSQLiteEngine(path)
	if err != nil {
		return nil, err
	}
	if err := OpenSchema(engine, path); err != nil {
		return nil, err
	}
	// user_config has secrets. SQLite gives its journal the same permissions.
	_ = os.Chmod(path, 0o600)
	return &BaseStore{Path: path, Engine: engine}, nil
}

// Session commits at the end, or rolls back if fn returns an error.
func (s *BaseStore) Session(ctx context.Context, fn func(*sql.Conn) error) error {
	return s.Engine.WithTx(ctx, false, fn)
}

// Transaction locks the DB first, so what it reads can't change before it writes.
func (s *BaseStore) Transaction(ctx context.Context, fn func(*sql.Conn) error) error {
	return s.Engine.WithTx(ctx, true, fn)
}

// GetPage returns a page of rows, and the total number of rows matching query.
func (s *BaseStore) GetPage(
	ctx context.Context,
	query string,
	args []any,
	order string,
	limit int,
	offset int,
) (Page[Row], error) {
	page := Page[Row]{Items: []Row{}}
	countQuery := "SELECT count(*) FROM (" + query + ") AS matching"
	if err := s.Engine.DB.QueryRowContext(ctx, countQuery, args...).Scan(&page.Total); err != nil {
		return page, err
	}
	sqlQuery := query
	if order != "" {
		sqlQuery += " ORDER BY " + order
	}
	sqlQuery += " LIMIT ? OFFSET ?"
	rows, err := s.Engine.DB.QueryContext(ctx, sqlQuery, append(args, limit, offset)...)
	if err != nil {
		return page, err
	}
	defer rows.Close()
	items, err := ScanRows(rows)
	if err != nil {
		return page, err
	}
	page.Items = items
	return page, nil
}

// RowsChanged runs an UPDATE or DELETE and returns how many rows it changed.
func RowsChanged(result sql.Result) int {
	changed, err := result.RowsAffected()
	if err != nil {
		return 0
	}
	return int(changed)
}

// ScanRows reads every row as a map of column name -> value.
func ScanRows(rows *sql.Rows) ([]Row, error) {
	columns, err := rows.Columns()
	if err != nil {
		return nil, err
	}
	var items []Row
	for rows.Next() {
		values := make([]any, len(columns))
		pointers := make([]any, len(columns))
		for i := range values {
			pointers[i] = &values[i]
		}
		if err := rows.Scan(pointers...); err != nil {
			return nil, err
		}
		row := make(Row, len(columns))
		for i, column := range columns {
			value := values[i]
			switch typed := value.(type) {
			case []byte:
				row[column] = string(typed)
			default:
				row[column] = value
			}
		}
		items = append(items, row)
	}
	if err := rows.Err(); err != nil {
		return nil, err
	}
	if items == nil {
		items = []Row{}
	}
	return items, nil
}

func (s *BaseStore) QueryRows(ctx context.Context, query string, args ...any) ([]Row, error) {
	rows, err := s.Engine.DB.QueryContext(ctx, query, args...)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	return ScanRows(rows)
}

var ErrNotFound = errors.New("not found")

// String reads a TEXT column, treating NULL as an empty string.
func String(row Row, key string) string {
	switch typed := row[key].(type) {
	case string:
		return typed
	case []byte:
		return string(typed)
	default:
		return ""
	}
}

// Int reads an INTEGER column.
func Int(row Row, key string) int {
	switch typed := row[key].(type) {
	case int64:
		return int(typed)
	case int:
		return typed
	case float64:
		return int(typed)
	default:
		return 0
	}
}

// Bool reads a column SQLite stores as 0 or 1.
func Bool(row Row, key string) bool {
	return Int(row, key) != 0
}

// WithTx runs fn in a transaction that commits at the end or rolls back on error.
func (e *Engine) WithTx(ctx context.Context, immediate bool, fn func(*sql.Conn) error) error {
	conn, err := e.DB.Conn(ctx)
	if err != nil {
		return err
	}
	defer conn.Close()
	begin := "BEGIN"
	if immediate {
		begin = "BEGIN IMMEDIATE"
	}
	if _, err := conn.ExecContext(ctx, begin); err != nil {
		return err
	}
	if err := fn(conn); err != nil {
		_, _ = conn.ExecContext(context.Background(), "ROLLBACK")
		return err
	}
	if _, err := conn.ExecContext(ctx, "COMMIT"); err != nil {
		_, _ = conn.ExecContext(context.Background(), "ROLLBACK")
		return err
	}
	return nil
}
