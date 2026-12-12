package tasks

import (
	"fmt"
	"strconv"
	"strings"
	"time"
)

// CheckCron validates the schedule: a 5-field cron with a minute, * or */N minutes, every
// day of the month and every month, and weekdays without a step. It returns the
// normalized schedule. Hour steps (0 */3 * * *) are accepted for intervals of several
// hours. So the API only accepts what the task form offers: every N minutes or hours,
// daily, or weekly on chosen days.
//
// NextRun still runs schedules saved before this, on a day of the month or every N weeks
// (0 9 * * 1/2).
func CheckCron(cron string) (string, error) {
	fields := strings.Fields(cron)
	if len(fields) != 5 || !checkMinutes(fields[0]) || fields[2] != "*" || fields[3] != "*" ||
		strings.Contains(fields[4], "/") {
		return "", fmt.Errorf("must be a 5-field cron schedule with a minute, * or */N minutes, every day of the month, every month, and weekdays without a step")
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
	// weekdayStep is the N in a weekday field like 1/2: every N weeks on that
	// weekday. 1 means no weekday step.
	weekdayStep int
	weekdayBase int
}

func parseCron(fields []string) (*cronSchedule, error) {
	schedule := &cronSchedule{weekdayStep: 1}
	parseField := func(field string, max int, allowZero bool, singleBaseStepToMax bool) (map[int]bool, error) {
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
					// A step with a single base means "start at base, every N" (e.g. 1/2 in
					// the hour field => 1,3,5,...). Weekday steps use a separate week-cycle
					// meaning handled below, so they keep end==start here.
					if step > 1 && singleBaseStepToMax {
						end = max
					}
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

	minutes, err := parseField(fields[0], 59, true, true)
	if err != nil {
		return nil, err
	}
	hours, err := parseField(fields[1], 23, true, true)
	if err != nil {
		return nil, err
	}
	days, err := parseField(fields[2], 31, false, true)
	if err != nil {
		return nil, err
	}
	months, err := parseField(fields[3], 12, false, true)
	if err != nil {
		return nil, err
	}
	// Cron's 0 and 7 both mean Sunday
	weekdays, err := parseField(fields[4], 7, true, false)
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
	// A weekday like 1/2 runs every 2 weeks on that weekday. The single-value rule
	// above already turns it into just that weekday; keep the step for NextRun.
	if parts := strings.Split(fields[4], ","); len(parts) == 1 {
		if base, step, ok := strings.Cut(parts[0], "/"); ok {
			weekday, err := strconv.Atoi(base)
			if err == nil && weekday >= 0 && weekday <= 7 {
				if parsed, err := strconv.Atoi(step); err == nil && parsed > 1 {
					schedule.weekdayStep = parsed
					schedule.weekdayBase = weekday
				}
			}
		}
	}
	return schedule, nil
}

func (s *cronSchedule) matches(day time.Time) bool {
	if !s.months[int(day.Month())] {
		return false
	}
	weekday := int(day.Weekday())
	domMatch := s.days[day.Day()]
	dowMatch := s.weekdays[weekday]

	// Standard cron: when both day-of-month and day-of-week are restricted, either
	// matching is enough.
	var dayMatch bool
	if !s.allDays && !s.allWeekdays {
		dayMatch = domMatch || dowMatch
	} else if !s.allDays {
		dayMatch = domMatch
	} else {
		dayMatch = dowMatch
	}
	if !dayMatch {
		return false
	}
	return s.weekdayStep <= 1 || s.weekdayInStep(day)
}

// weekdayInStep reports whether day is an occurrence the weekday step selects. The first
// such weekday after the Unix epoch starts the cycle, so the choice is stable across
// restarts.
func (s *cronSchedule) weekdayInStep(day time.Time) bool {
	base := s.weekdayBase % 7
	anchor := time.Date(1970, 1, 1, 0, 0, 0, 0, time.UTC)
	for int(anchor.Weekday()) != base {
		anchor = anchor.AddDate(0, 0, 1)
	}
	days := daysSinceEpoch(day) - daysSinceEpoch(anchor)
	weeks := days / 7
	return weeks%s.weekdayStep == 0
}

// daysSinceEpoch counts calendar days since 1970-01-01, ignoring time of day and time
// zone, so DST changes never shift the count.
func daysSinceEpoch(t time.Time) int {
	year, month, day := t.Date()
	return int(time.Date(year, month, day, 0, 0, 0, 0, time.UTC).Unix() / 86400)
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
			var repeatedFallback time.Time
			hasRepeatedFallback := false
			for minute := 0; minute < 60; minute++ {
				if !schedule.minutes[minute] {
					continue
				}
				candidate := time.Date(day.Year(), day.Month(), day.Day(), hour, minute, 0, 0, location)
				// A DST spring-forward gap makes a wall-clock time nonexistent; Go
				// normalizes it to a different local time. Skip it so we don't run
				// an hour early (or at any other wrong time).
				local := candidate.In(location)
				if local.Hour() != hour || local.Minute() != minute || local.Day() != day.Day() || local.Month() != day.Month() || local.Year() != day.Year() {
					continue
				}
				if !candidate.Before(start) {
					return candidate.UTC(), nil
				}

				// DST fall-back repeats a local wall-clock time. Go resolves an
				// ambiguous local time to the first (DST) occurrence; if that is
				// already past, the repeated (standard-time) occurrence may still be
				// in the future. Only consider it after all first-occurrence minutes
				// in this hour, so a later first-occurrence minute is not skipped.
				_, off1 := candidate.Zone()
				for _, probe := range []time.Duration{15 * time.Minute, 30 * time.Minute, 45 * time.Minute, 60 * time.Minute, 90 * time.Minute, 120 * time.Minute} {
					_, off2 := candidate.Add(probe).Zone()
					if off2 == off1 {
						continue
					}
					delta := time.Duration(off1-off2) * time.Second
					cand2 := candidate.Add(delta)
					local2 := cand2.In(location)
					if local2.Hour() == hour && local2.Minute() == minute && local2.Day() == day.Day() && local2.Month() == day.Month() && local2.Year() == day.Year() && cand2.After(candidate) && !cand2.Before(start) {
						if !hasRepeatedFallback || cand2.Before(repeatedFallback) {
							repeatedFallback = cand2
							hasRepeatedFallback = true
						}
					}
					break
				}
			}
			if hasRepeatedFallback {
				return repeatedFallback.UTC(), nil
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

// NormalizeTimezone is the zone to store for a schedule: the given one, or UTC when it
// is missing or empty, the same as a missing one. A whitespace-only zone is returned as
// it is, so CheckTimezone still rejects it.
func NormalizeTimezone(timezone *string) string {
	if timezone == nil || *timezone == "" {
		return "UTC"
	}
	return *timezone
}
