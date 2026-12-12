package db

import (
	"context"
	"database/sql"
	"errors"
	"os"
	"strings"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"
)

// Page is a page of items and the total number of matching items.
type Page[T any] struct {
	Items []T `json:"items"`
	Total int `json:"total"`
}

var ErrNotFound = errors.New("not found")

// BaseStore opens the DB at path, and creates its tables if it's new. Use Session to
// read, or to write when its first statement writes. Anything that reads and then writes
// uses Transaction: SQLite can't wait for another process to finish writing once a
// deferred transaction has read, and fails at once.
type BaseStore struct {
	Path   string
	Engine *Engine
	DB     *gorm.DB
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
	return &BaseStore{Path: path, Engine: engine, DB: engine.Gorm}, nil
}

// Session commits at the end, or rolls back if fn returns an error.
func (s *BaseStore) Session(ctx context.Context, fn func(tx *gorm.DB) error) error {
	return s.withTx(ctx, "BEGIN", fn)
}

// Transaction locks the DB first, so what it reads can't change before it writes.
func (s *BaseStore) Transaction(ctx context.Context, fn func(tx *gorm.DB) error) error {
	return s.withTx(ctx, "BEGIN IMMEDIATE", fn)
}

func (s *BaseStore) withTx(ctx context.Context, begin string, fn func(tx *gorm.DB) error) error {
	// Gorm's own transactions can't begin IMMEDIATE, so this pins a connection and
	// begins on it.
	return s.DB.WithContext(ctx).Connection(func(conn *gorm.DB) error {
		// Each statement starts from tx, so one's error doesn't skip the next
		tx := conn.Session(&gorm.Session{})
		rollback := func() { tx.WithContext(context.Background()).Exec("ROLLBACK") }
		if err := tx.Exec(begin).Error; err != nil {
			return err
		}
		if err := fn(tx); err != nil {
			rollback()
			return err
		}
		if err := tx.Exec("COMMIT").Error; err != nil {
			rollback()
			return err
		}
		return nil
	})
}

// GetPage returns a page of what query finds, and the total number it matches.
func GetPage[T any](query *gorm.DB, order string, limit, offset int) (Page[T], error) {
	page := Page[T]{Items: []T{}}
	var total int64
	if err := query.Session(&gorm.Session{NewDB: true}).
		Table("(?) AS matching", query).Count(&total).Error; err != nil {
		return page, err
	}
	page.Total = int(total)
	err := query.Order(order).Limit(limit).Offset(offset).Find(&page.Items).Error
	return page, err
}

// JSON is a value for a JSON column in Updates, which doesn't apply serializers.
func JSON(value any) clause.Expr {
	return gorm.Expr("?", MarshalJSON(value))
}

// Found treats a missing record as nil instead of an error.
func Found[T any](record *T, err error) (*T, error) {
	if errors.Is(err, gorm.ErrRecordNotFound) {
		return nil, nil
	}
	if err != nil {
		return nil, err
	}
	return record, nil
}

// IsUniqueConstraint reports a unique-name/index violation.
func IsUniqueConstraint(err error) bool {
	return err != nil && strings.Contains(err.Error(), "UNIQUE constraint failed")
}

// NotFoundIfNone returns ErrNotFound when a write affected no rows.
func NotFoundIfNone(result *gorm.DB) error {
	if result.Error != nil {
		return result.Error
	}
	if result.RowsAffected == 0 {
		return ErrNotFound
	}
	return nil
}

// WithTx runs fn in a transaction on a single connection, for the schema's raw SQL.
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
