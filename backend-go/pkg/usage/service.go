package usage

import "time"

// UsageService adds the days that have nothing in them and the total to a range's
// tokens.
type UsageService struct {
	Store *Store
	// Now is the clock, which tests replace.
	Now func() time.Time
}

func NewUsageService(store *Store) *UsageService {
	return &UsageService{Store: store, Now: time.Now}
}

// Get returns the last days, today included and the oldest first, and every token used
// so far.
func (s *UsageService) Get(days int) (Usage, error) {
	last := s.Now().UTC()
	totals, err := s.Store.DayTotals(last, days)
	if err != nil {
		return Usage{}, err
	}
	total, err := s.Store.TotalTokens()
	if err != nil {
		return Usage{}, err
	}
	// A day with no use is zero, so the chart has no gaps
	result := Usage{Days: make([]DayUsage, 0, days), TotalTokens: total}
	first := last.AddDate(0, 0, -(days - 1))
	for offset := 0; offset < days; offset++ {
		date := dayText(first.AddDate(0, 0, offset))
		day, ok := totals[date]
		if !ok {
			day = DayUsage{Date: date}
		}
		result.Days = append(result.Days, day)
	}
	return result, nil
}
