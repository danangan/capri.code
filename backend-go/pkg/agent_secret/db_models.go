package agent_secret

// AgentSecretRow is what the API returns, so it leaves out the value.
type AgentSecretRow struct {
	ID          string `json:"id" gorm:"primaryKey"`
	Name        string `json:"name"`
	Description string `json:"description"`
	Value       string `json:"-"`
	CreatedAt   string `json:"created_at"`
	UpdatedAt   string `json:"updated_at"`
}

func (AgentSecretRow) TableName() string { return "agent_secrets" }
