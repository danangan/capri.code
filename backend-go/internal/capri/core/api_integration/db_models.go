package api_integration

type ApiIntegrationRow struct {
	ID          string `json:"id"`
	Name        string `json:"name"`
	Description string `json:"description"`
	AuthMethod  string `json:"auth_method"`
	BaseURL     string `json:"base_url"`
	Secret      string `json:"secret"`
	CreatedAt   string `json:"created_at"`
	UpdatedAt   string `json:"updated_at"`
}
