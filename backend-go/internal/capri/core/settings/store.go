package settings

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"log"
	"regexp"
	"strings"

	"github.com/danangrahma/capri-backend-go/internal/capri/core/db"
	"github.com/danangrahma/capri-backend-go/internal/capri/core/security"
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
				log.Printf("Could not decrypt %s.%s, enter it again in Settings", section, field)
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
			log.Printf("Dropped invalid llm settings, enter them again")
		}
	}
	if value, ok := raw["github"]; ok {
		var github GitHubConfig
		if json.Unmarshal(value, &github) == nil && strings.TrimSpace(github.APIToken) != "" {
			github.APIToken = strings.TrimSpace(github.APIToken)
			config.GitHub = &github
		} else {
			log.Printf("Dropped invalid github settings, enter them again")
		}
	}
	if value, ok := raw["sandbox"]; ok {
		var sandbox SandboxConfig
		if json.Unmarshal(value, &sandbox) == nil {
			config.Sandbox = sandbox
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

func (s *UserConfigStore) SaveLLM(llm LLMConfig) error {
	return s.save("llm", llm, "api_key", llm.APIKey)
}

func (s *UserConfigStore) SaveGitHub(github GitHubConfig) error {
	return s.save("github", github, "api_token", github.APIToken)
}

func (s *UserConfigStore) SaveSandbox(sandbox SandboxConfig) error {
	return s.save("sandbox", sandbox, "", "")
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
	time := db.Now()
	// Lock the DB first, so saving one section can't overwrite a change to another
	return s.Transaction(context.Background(), func(conn *sql.Conn) error {
		var text string
		err := conn.QueryRowContext(context.Background(),
			`SELECT config FROM user_config WHERE id = 1`).Scan(&text)
		if err != nil && !errors.Is(err, sql.ErrNoRows) {
			return err
		}
		config := map[string]any{}
		if text != "" {
			_ = json.Unmarshal([]byte(text), &config)
		}
		config[section] = values
		_, err = conn.ExecContext(context.Background(), `
			INSERT INTO user_config (id, config, updated_at)
			VALUES (1, ?, ?)
			ON CONFLICT (id) DO UPDATE SET
				config = excluded.config,
				updated_at = excluded.updated_at`,
			db.MarshalJSON(config), time,
		)
		return err
	})
}

func (s *UserConfigStore) readRaw() map[string]json.RawMessage {
	raw := map[string]json.RawMessage{}
	var text string
	err := s.Engine.DB.QueryRowContext(context.Background(),
		`SELECT config FROM user_config WHERE id = 1`).Scan(&text)
	if err != nil {
		if !errors.Is(err, sql.ErrNoRows) {
			log.Printf("Could not read the settings: %v", err)
		}
		return raw
	}
	var config map[string]json.RawMessage
	if err := json.Unmarshal([]byte(text), &config); err != nil {
		return raw
	}
	return config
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
