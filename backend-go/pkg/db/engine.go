// Package db has the encrypted SQLite engine, its schema and stores.
package db

import (
	"database/sql"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"

	"github.com/glebarez/sqlite"
	_ "github.com/mutecomm/go-sqlcipher/v4"
	"gorm.io/gorm"
	"gorm.io/gorm/logger"

	"github.com/danangrahma/capri-backend-go/pkg/security"
)

// BusyTimeoutSeconds is how long to wait for the other process (API or worker) to
// finish writing.
const BusyTimeoutSeconds = 30

// PlaintextHeader is the start of a database that isn't encrypted.
var PlaintextHeader = []byte("SQLite format 3\x00")

type DatabaseKeyError struct{ Message string }

func (e *DatabaseKeyError) Error() string { return e.Message }

// Engine is the Go equivalent of a SQLAlchemy engine, with one connection. Gorm runs on
// DB, so both see the same transaction.
type Engine struct {
	Path string
	DB   *sql.DB
	Gorm *gorm.DB
}

var (
	engines   = map[string]*Engine{}
	enginesMu sync.Mutex
)

// CreateSQLiteEngine returns the process's engine for path, opening it the first time.
// Transactions begin with BEGIN, or BEGIN IMMEDIATE on Transaction.
func CreateSQLiteEngine(path string) (*Engine, error) {
	absolute, err := filepath.Abs(path)
	if err != nil {
		return nil, err
	}
	enginesMu.Lock()
	defer enginesMu.Unlock()
	if engine, ok := engines[absolute]; ok {
		return engine, nil
	}
	engine, err := connect(path, false, "")
	if err != nil {
		return nil, err
	}
	engines[absolute] = engine
	return engine, nil
}

// Connect opens the DB, encrypted with SQLCipher. key defaults to the one from the key
// file named after path.
func Connect(path string, readOnly bool, key string) (*Engine, error) {
	return connect(path, readOnly, key)
}

func connect(path string, readOnly bool, key string) (*Engine, error) {
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return nil, err
	}
	keyPath := strings.TrimSuffix(path, filepath.Ext(path)) + ".key"
	if key == "" {
		info, err := os.Stat(path)
		hasData := err == nil && info.Size() > 0
		if _, err := os.Stat(keyPath); os.IsNotExist(err) && (readOnly || hasData) {
			return nil, &DatabaseKeyError{fmt.Sprintf("%s can't be decrypted without %s", path, keyPath)}
		}
		if _, err := security.LoadOrCreateKey(keyPath); err != nil {
			return nil, err
		}
		key, err = security.DatabaseKey(path)
		if err != nil {
			return nil, err
		}
	}

	// The driver applies the key to every connection, before anything else reads the
	// file.
	flags := fmt.Sprintf("_pragma_key=%s&_busy_timeout=%d", url.QueryEscape(key), BusyTimeoutSeconds*1000)
	mode := ""
	if readOnly {
		mode = "mode=ro&"
	}
	dsn := fmt.Sprintf("file:%s?%s%s", path, mode, flags)
	handle, err := sql.Open("sqlite3", dsn)
	if err != nil {
		return nil, err
	}
	handle.SetMaxOpenConns(1)
	handle.SetMaxIdleConns(1)
	var count int
	if err := handle.QueryRow("SELECT count(*) FROM sqlite_master").Scan(&count); err != nil {
		handle.Close()
		return nil, &DatabaseKeyError{fmt.Sprintf("%s can't be decrypted: its key file is different, or it's damaged", path)}
	}
	// The SQLCipher driver opens the connection, and glebarez/sqlite only writes SQL for
	// it: gorm.io/driver/sqlite links a second copy of SQLite's C symbols.
	orm, err := gorm.Open(sqlite.Dialector{Conn: handle}, &gorm.Config{
		// A transaction of its own would fail inside Session and Transaction's
		SkipDefaultTransaction: true,
		Logger:                 logger.Discard,
	})
	if err != nil {
		handle.Close()
		return nil, err
	}
	return &Engine{Path: path, DB: handle, Gorm: orm}, nil
}

func (e *Engine) Close() error { return e.DB.Close() }

func IsPlaintext(path string) bool {
	file, err := os.Open(path)
	if err != nil {
		return false
	}
	defer file.Close()
	header := make([]byte, len(PlaintextHeader))
	if _, err := file.Read(header); err != nil {
		return false
	}
	return string(header) == string(PlaintextHeader)
}
