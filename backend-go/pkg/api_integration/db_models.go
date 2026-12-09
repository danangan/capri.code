package api_integration

// ApiIntegrationRow is what the API returns, so it leaves out the secret.
type ApiIntegrationRow struct {
	ID          string `json:"id" gorm:"primaryKey"`
	Name        string `json:"name"`
	Description string `json:"description"`
	AuthMethod  string `json:"auth_method"`
	BaseURL     string `json:"base_url"`
	Secret      string `json:"-"`
	CreatedAt   string `json:"created_at"`
	UpdatedAt   string `json:"updated_at"`
}

func (ApiIntegrationRow) TableName() string { return "api_integrations" }
