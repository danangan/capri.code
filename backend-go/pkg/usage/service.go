package usage

import (
	"encoding/json"
	"strconv"
	"time"

	"github.com/danangan/capri/backend-go/pkg/db"
)

// cacheTTL is how long a range's totals stay valid. The Usage page shows the range on a
// 30-second poll, so recomputing the aggregate queries only hourly is plenty fresh.
const cacheTTL = time.Hour

// UsageService adds the days that have nothing in them and the total to a range's
// tokens, and caches the computed result for cacheTTL.
type UsageService struct {
	Store *Store
	// Cache stores a range's result; nil skips the cache. Tests replace both.
	Cache *db.CacheStore
	// Now is the clock, which tests replace.
	Now func() time.Time
}

func NewUsageService(store *Store) *UsageService {
	return &UsageService{Store: store, Now: time.Now}
}

// Get returns the last days, today included and the oldest first, and every token used
// so far. The result is cached per range for cacheTTL, so a run that finished in that
// window may not be counted yet.
func (s *UsageService) Get(days int) (Usage, error) {
	if s.Cache != nil {
		if cached, err := s.cached(days); err != nil {
			return Usage{}, err
		} else if cached != nil {
			return *cached, nil
		}
	}

	result, err := s.compute(days)
	if err != nil {
		return Usage{}, err
	}

	if s.Cache != nil {
		if err := s.saveCache(days, result); err != nil {
			return Usage{}, err
		}
	}
	return result, nil
}

// compute runs the aggregate queries and fills in the empty days.
func (s *UsageService) compute(days int) (Usage, error) {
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

// cacheVersion changes with Usage's fields, so an update doesn't serve a cached result
// that lacks them, such as one saved before the days were split into tasks and chats.
const cacheVersion = "v3"

// key is the cache key for a range, so 7, 14 and 30 days each have their own entry.
func (s *UsageService) key(days int) string {
	return "usage:" + cacheVersion + ":days:" + strconv.Itoa(days)
}

func (s *UsageService) cached(days int) (*Usage, error) {
	value, err := s.Cache.Get(s.key(days))
	if err != nil || value == nil {
		return nil, err
	}
	var result Usage
	if err := json.Unmarshal([]byte(*value), &result); err != nil {
		// A damaged entry is just a miss, so recompute over it.
		return nil, nil
	}
	return &result, nil
}

func (s *UsageService) saveCache(days int, result Usage) error {
	data, err := json.Marshal(result)
	if err != nil {
		return err
	}
	return s.Cache.Set(s.key(days), string(data), db.ToText(s.Now().Add(cacheTTL)))
}
