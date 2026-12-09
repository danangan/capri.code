package tasks

import (
	"fmt"
	"strconv"
	"strings"
	"time"
)

// CheckCron validates the schedule: a 5-field cron with a minute, * or */N minutes, and
// every month. It returns the normalized schedule.
func CheckCron(cron string) (string, error) {
	fields := strings.Fields(cron)
	if len(fields) != 5 || !checkMinutes(fields[0]) || fields[3] != "*" {
		return "", fmt.Errorf("must be a 5-field cron schedule with a minute, * or */N minutes, and every month")
	}
	if _, err := parseCron(fields); err != nil {
		return "", fmt.Errorf("not a valid cron schedule")
	}
	return strings.Join(fields, " "), nil
}

// A single minute, every minute, or every Nth minute. CronSim alone also accepts steps
// like */61, which would silently run hourly.
func checkMinutes(minutes string) bool {
	if minutes == "*" {
		return true
	}
	if strings.HasPrefix(minutes, "*/") {
		step, err := strconv.Atoi(minutes[2:])
		return err == nil && step >= 1 && step <= 59
	}
	value, err := strconv.Atoi(minutes)
	return err == nil && value >= 0 && value <= 59
}

type cronSchedule struct {
	minutes     [60]bool
	hours       [24]bool
	days        [32]bool
	months      [13]bool
	weekdays    [7]bool
	allDays     bool
	allWeekdays bool
}

func parseCron(fields []string) (*cronSchedule, error) {
	schedule := &cronSchedule{}
	parseField := func(field string, max int, allowZero bool) (map[int]bool, error) {
		values := map[int]bool{}
		for _, part := range strings.Split(field, ",") {
			step := 1
			base := part
			if before, after, ok := strings.Cut(part, "/"); ok {
				base = before
				parsed, err := strconv.Atoi(after)
				if err != nil || parsed <= 0 {
					return nil, fmt.Errorf("invalid step")
				}
				step = parsed
			}
			min := 0
			if !allowZero {
				min = 1
			}
			start, end := min, max
			if base != "*" {
				if low, high, ok := strings.Cut(base, "-"); ok {
					var err error
					start, err = strconv.Atoi(low)
					if err != nil {
						return nil, err
					}
					end, err = strconv.Atoi(high)
					if err != nil {
						return nil, err
					}
				} else {
					parsed, err := strconv.Atoi(base)
					if err != nil {
						return nil, err
					}
					start = parsed
					end = parsed
					// A step with a single value only matches that value
				}
			}
			if start < min || end > max || start > end {
				return nil, fmt.Errorf("out of range")
			}
			for value := start; value <= end; value += step {
				values[value] = true
			}
		}
		if len(values) == 0 {
			return nil, fmt.Errorf("no values")
		}
		return values, nil
	}

	minutes, err := parseField(fields[0], 59, true)
	if err != nil {
		return nil, err
	}
	hours, err := parseField(fields[1], 23, true)
	if err != nil {
		return nil, err
	}
	days, err := parseField(fields[2], 31, false)
	if err != nil {
		return nil, err
	}
	months, err := parseField(fields[3], 12, false)
	if err != nil {
		return nil, err
	}
	// Cron's 0 and 7 both mean Sunday
	weekdays, err := parseField(fields[4], 7, true)
	if err != nil {
		return nil, err
	}
	for value := range minutes {
		schedule.minutes[value] = true
	}
	for value := range hours {
		schedule.hours[value] = true
	}
	for value := range days {
		schedule.days[value] = true
	}
	for value := range months {
		schedule.months[value] = true
	}
	if weekdays[7] {
		weekdays[0] = true
	}
	for value := range weekdays {
		if value < 7 {
			schedule.weekdays[value] = true
		}
	}
	schedule.allDays = strings.HasPrefix(fields[2], "*")
	schedule.allWeekdays = strings.HasPrefix(fields[4], "*")
	return schedule, nil
}

func (s *cronSchedule) matches(day time.Time) bool {
	if !s.months[int(day.Month())] || !s.days[day.Day()] {
		return false
	}
	weekday := int(day.Weekday())
	// Standard cron: when both day-of-month and day-of-week are restricted, either
	// matching is enough.
	if !s.allDays && !s.allWeekdays {
		return s.days[day.Day()] || s.weekdays[weekday]
	}
	return s.weekdays[weekday]
}

// NextRun returns the next time the schedule runs, in the time zone's local time,
// including its DST.
func NextRun(cron, timezone string, after *time.Time) (time.Time, error) {
	fields := strings.Fields(cron)
	if len(fields) != 5 {
		return time.Time{}, fmt.Errorf("not a valid cron schedule")
	}
	schedule, err := parseCron(fields)
	if err != nil {
		return time.Time{}, fmt.Errorf("not a valid cron schedule")
	}
	location, err := time.LoadLocation(timezone)
	if err != nil {
		return time.Time{}, fmt.Errorf("not a known time zone")
	}
	var start time.Time
	if after != nil {
		start = after.In(location)
	} else {
		start = time.Now().UTC().In(location)
	}
	start = start.Truncate(time.Minute).Add(time.Minute)
	// A schedule can be rare, such as February 29th
	limit := start.AddDate(5, 0, 0)
	for day := start; day.Before(limit); day = day.AddDate(0, 0, 1) {
		if !schedule.matches(day) {
			continue
		}
		for hour := 0; hour < 24; hour++ {
			if !schedule.hours[hour] {
				continue
			}
			for minute := 0; minute < 60; minute++ {
				if !schedule.minutes[minute] {
					continue
				}
				candidate := time.Date(day.Year(), day.Month(), day.Day(), hour, minute, 0, 0, location)
				if !candidate.Before(start) {
					return candidate.UTC(), nil
				}
			}
		}
	}
	return time.Time{}, fmt.Errorf("the schedule has no next run")
}

// CheckTimezone returns the time zone if Go knows it.
func CheckTimezone(timezone string) (string, error) {
	if _, err := time.LoadLocation(timezone); err != nil {
		return "", fmt.Errorf("not a known time zone")
	}
	return timezone, nil
}
