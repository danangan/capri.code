package settings

import (
	"context"
	"encoding/json"
	"log/slog"
	"regexp"
	"strings"
	"time"

	"gorm.io/gorm"
	"gorm.io/gorm/clause"

	"github.com/danangan/capri/backend-go/pkg/db"
	"github.com/danangan/capri/backend-go/pkg/security"
)

// Section -> its encrypted fields
var secretFields = map[string][]string{
	"llm":    {"api_key"},
	"github": {"api_token"},
}

var apiURLPattern = regexp.MustCompile(`^https?://\S+$`)

type NotConfiguredError struct{ Message string }

func (e *NotConfiguredError) Error() string { return e.Message }

// UserConfigStore stores the user's settings as JSON in a single row, with secrets
// encrypted.
type UserConfigStore struct {
	*db.BaseStore
	cipher *security.SecretCipher
}

func NewUserConfigStore(path string, cipher *security.SecretCipher) (*UserConfigStore, error) {
	store, err := db.NewBaseStore(path)
	if err != nil {
		return nil, err
	}
	return &UserConfigStore{BaseStore: store, cipher: cipher}, nil
}

// Get leaves out sections whose secret can't be decrypted, or that are no longer valid,
// so they can be re-entered.
func (s *UserConfigStore) Get() UserConfig {
	config := DefaultUserConfig()
	raw := s.readRaw()
	for section, fields := range secretFields {
		value, ok := raw[section]
		if !ok {
			continue
		}
		var object map[string]any
		if err := json.Unmarshal(value, &object); err != nil {
			delete(raw, section)
			continue
		}
		drop := false
		for _, field := range fields {
			token, ok := object[field].(string)
			if !ok || token == "" {
				continue
			}
			decrypted, err := s.cipher.Decrypt(token)
			if err != nil {
				slog.Warn("Could not decrypt a setting, enter it again in Settings", "setting", section+"."+field)
				drop = true
				break
			}
			object[field] = decrypted
		}
		if drop {
			delete(raw, section)
			continue
		}
		if data, err := json.Marshal(object); err == nil {
			raw[section] = data
		} else {
			delete(raw, section)
		}
	}

	if value, ok := raw["llm"]; ok {
		var llm LLMConfig
		if json.Unmarshal(value, &llm) == nil && apiURLPattern.MatchString(llm.APIURL) && llm.APIKey != "" {
			config.LLM = &llm
		} else {
			slog.Warn("Dropped invalid llm settings, enter them again")
		}
	}
	if value, ok := raw["github"]; ok {
		var github GitHubConfig
		if json.Unmarshal(value, &github) == nil && strings.TrimSpace(github.APIToken) != "" {
			github.APIToken = strings.TrimSpace(github.APIToken)
			config.GitHub = &github
		} else {
			slog.Warn("Dropped invalid github settings, enter them again")
		}
	}
	if value, ok := raw["worker"]; ok {
		var worker WorkerConfig
		if json.Unmarshal(value, &worker) == nil && ValidMaxConcurrentRuns(worker.MaxConcurrentRuns) {
			config.Worker = worker
		} else {
			slog.Warn("Dropped invalid worker settings, so the worker does one run at a time")
		}
	}
	if value, ok := raw["sandbox"]; ok {
		var sandbox SandboxConfig
		if json.Unmarshal(value, &sandbox) == nil {
			config.Sandbox = sandbox
		}
	}
	if value, ok := raw["updater"]; ok {
		var updater UpdaterConfig
		if json.Unmarshal(value, &updater) == nil {
			config.Updater = updater
		}
	}
	if value, ok := raw["quit_warning"]; ok {
		var qw QuitWarningConfig
		if json.Unmarshal(value, &qw) == nil {
			config.QuitWarning = qw
		}
	}
	if value, ok := raw["agent"]; ok {
		var agent AgentConfig
		if json.Unmarshal(value, &agent) == nil {
			valid := true
			if agent.ContextWindows == nil {
				agent.ContextWindows = map[string]int{}
			}
			for model, window := range agent.ContextWindows {
				if strings.TrimSpace(model) == "" || window <= 0 {
					valid = false
				}
			}
			if valid {
				config.Agent = agent
			}
		}
	}
	return config
}

func (s *UserConfigStore) GetLLM() (LLMConfig, error) {
	llm := s.Get().LLM
	if llm == nil {
		return LLMConfig{}, &NotConfiguredError{Message: "Set up the LLM server in Settings"}
	}
	return *llm, nil
}

func (s *UserConfigStore) GetGitHub() (GitHubConfig, error) {
	github := s.Get().GitHub
	if github == nil {
		return GitHubConfig{}, &NotConfiguredError{Message: "Set up GitHub in Settings"}
	}
	return *github, nil
}

// SignatureIDs says whether a pull request signature carries the task, run or chat id
// lines. It is on unless the user turned it off, and a GitHub section saved before the
// setting existed reads the same as on.
func (s *UserConfigStore) SignatureIDs() bool {
	github := s.Get().GitHub
	return github == nil || github.SignatureIDs == nil || *github.SignatureIDs
}

func (s *UserConfigStore) SaveLLM(llm LLMConfig) error {
	return s.save("llm", llm, "api_key", llm.APIKey)
}

func (s *UserConfigStore) SaveGitHub(github GitHubConfig) error {
	return s.save("github", github, "api_token", github.APIToken)
}

func (s *UserConfigStore) SaveSandbox(sandbox SandboxConfig) error {
	return s.save("sandbox", sandbox, "", "")
}

func (s *UserConfigStore) SaveWorker(worker WorkerConfig) error {
	return s.save("worker", worker, "", "")
}

func (s *UserConfigStore) SaveUpdater(updater UpdaterConfig) error {
	return s.save("updater", updater, "", "")
}

func (s *UserConfigStore) SaveQuitWarning(qw QuitWarningConfig) error {
	return s.save("quit_warning", qw, "", "")
}

// ClaimUpdaterCheck makes one caller responsible for the next check, even if it fails.
// The 24-hour interval is based on when the check starts, not on a release's age.
func (s *UserConfigStore) ClaimUpdaterCheck(now time.Time) (bool, error) {
	claimed := false
	err := s.Transaction(context.Background(), func(tx *gorm.DB) error {
		row := UserConfigRow{ID: 1}
		if err := tx.Limit(1).Find(&row, "id = 1").Error; err != nil {
			return err
		}
		// A database from before the setting existed opts in by default; a saved
		// updater section, including enabled=false, is left alone.
		updater := DefaultUserConfig().Updater
		if row.Config != nil {
			if value, ok := row.Config["updater"]; ok {
				if err := json.Unmarshal(value, &updater); err != nil {
					return err
				}
			}
		}
		if !updater.Enabled || (updater.LastCheckedAt != nil && now.Sub(*updater.LastCheckedAt) < 24*time.Hour) {
			return nil
		}
		updater.Enabled = true
		checkedAt := now.UTC()
		updater.LastCheckedAt = &checkedAt
		value, err := json.Marshal(updater)
		if err != nil {
			return err
		}
		if row.Config == nil {
			row.Config = map[string]json.RawMessage{}
		}
		row.Config["updater"] = value
		row.UpdatedAt = db.Now()
		if err := tx.Clauses(clause.OnConflict{
			Columns:   []clause.Column{{Name: "id"}},
			DoUpdates: clause.AssignmentColumns([]string{"config", "updated_at"}),
		}).Create(&row).Error; err != nil {
			return err
		}
		claimed = true
		return nil
	})
	return claimed, err
}

func (s *UserConfigStore) SaveAgent(agent AgentConfig) error {
	if agent.ContextWindows == nil {
		agent.ContextWindows = map[string]int{}
	}
	return s.save("agent", agent, "", "")
}

func (s *UserConfigStore) save(section string, config any, secretField, secretValue string) error {
	data, err := json.Marshal(config)
	if err != nil {
		return err
	}
	var values map[string]any
	if err := json.Unmarshal(data, &values); err != nil {
		return err
	}
	if secretField != "" {
		encrypted, err := s.cipher.Encrypt(secretValue)
		if err != nil {
			return err
		}
		values[secretField] = encrypted
	}
	sectionValue, err := json.Marshal(values)
	if err != nil {
		return err
	}
	// Lock the DB first, so saving one section can't overwrite a change to another
	return s.Transaction(context.Background(), func(tx *gorm.DB) error {
		row := UserConfigRow{ID: 1}
		if err := tx.Limit(1).Find(&row, "id = 1").Error; err != nil {
			return err
		}
		if row.Config == nil {
			row.Config = map[string]json.RawMessage{}
		}
		row.Config[section] = sectionValue
		row.UpdatedAt = db.Now()
		return tx.Clauses(clause.OnConflict{
			Columns:   []clause.Column{{Name: "id"}},
			DoUpdates: clause.AssignmentColumns([]string{"config", "updated_at"}),
		}).Create(&row).Error
	})
}

func (s *UserConfigStore) readRaw() map[string]json.RawMessage {
	var row UserConfigRow
	if err := s.DB.Limit(1).Find(&row, "id = 1").Error; err != nil {
		slog.Error("Could not read the settings", "err", err)
	}
	if row.Config == nil {
		return map[string]json.RawMessage{}
	}
	return row.Config
}

// OpenCipher creates the salt and the key file, next to the DB, the first time it runs.
func OpenCipher(databasePath string) (*security.SecretCipher, error) {
	systemData, err := db.NewSystemDataStore(databasePath)
	if err != nil {
		return nil, err
	}
	salt, err := systemData.GetOrCreateSalt()
	if err != nil {
		return nil, err
	}
	keyPath := strings.TrimSuffix(databasePath, ".db") + ".key"
	key, err := security.LoadOrCreateKey(keyPath)
	if err != nil {
		return nil, err
	}
	return security.NewSecretCipher(key, salt), nil
}

func OpenUserConfigStore(databasePath string) (*UserConfigStore, error) {
	cipher, err := OpenCipher(databasePath)
	if err != nil {
		return nil, err
	}
	return NewUserConfigStore(databasePath, cipher)
}
