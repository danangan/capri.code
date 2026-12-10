package db_test

import (
	"path/filepath"
	"reflect"
	"sort"
	"testing"

	"gorm.io/gorm"

	"github.com/danangan/capri/backend-go/pkg/agent_secret"
	"github.com/danangan/capri/backend-go/pkg/api_integration"
	"github.com/danangan/capri/backend-go/pkg/chats"
	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/settings"
	"github.com/danangan/capri/backend-go/pkg/skills"
	"github.com/danangan/capri/backend-go/pkg/tasks"
)

// The schema comes from the migrations, not from the models, so this checks they agree:
// every table has a model with the same columns, and only nullable columns are pointers.
// SQLite reports primary keys as nullable.
func TestModelsMatchSchema(t *testing.T) {
	store, err := db.NewBaseStore(filepath.Join(t.TempDir(), "models.db"))
	if err != nil {
		t.Fatal(err)
	}
	models := []any{
		&db.SystemData{}, &db.CacheRow{}, &settings.UserConfigRow{}, &skills.SkillRow{}, &skills.SkillFolderRow{},
		&tasks.Task{}, &tasks.Run{}, &tasks.Log{}, &chats.Chat{}, &chats.ChatMessage{},
		&api_integration.ApiIntegrationRow{}, &agent_secret.AgentSecretRow{},
	}

	var tables []string
	if err := store.DB.Raw(`SELECT name FROM sqlite_master WHERE type = 'table'
		AND name NOT LIKE 'sqlite_%' ORDER BY name`).Scan(&tables).Error; err != nil {
		t.Fatal(err)
	}
	var modelTables []string
	for _, model := range models {
		statement := &gorm.Statement{DB: store.DB}
		if err := statement.Parse(model); err != nil {
			t.Fatal(err)
		}
		table := statement.Schema.Table
		modelTables = append(modelTables, table)

		var columns []struct {
			Name    string
			NotNull bool `gorm:"column:notnull"`
		}
		if err := store.DB.Raw("SELECT name, \"notnull\" FROM pragma_table_info(?)", table).
			Scan(&columns).Error; err != nil {
			t.Fatal(err)
		}
		schemaColumns := map[string]bool{}
		for _, column := range columns {
			schemaColumns[column.Name] = column.NotNull
		}
		for _, field := range statement.Schema.Fields {
			if field.DBName == "" {
				continue
			}
			notNull, ok := schemaColumns[field.DBName]
			if !ok {
				t.Errorf("%s has no column %s", table, field.DBName)
				continue
			}
			delete(schemaColumns, field.DBName)
			pointer := field.FieldType.Kind() == reflect.Pointer
			if field.Serializer == nil && !field.PrimaryKey && pointer == notNull {
				t.Errorf("%s.%s: NOT NULL is %v, but the field is %s", table, field.DBName, notNull, field.FieldType)
			}
		}
		for column := range schemaColumns {
			t.Errorf("%s.%s has no field", table, column)
		}
	}
	sort.Strings(modelTables)
	if !reflect.DeepEqual(tables, modelTables) {
		t.Errorf("tables %v, models %v", tables, modelTables)
	}
}
