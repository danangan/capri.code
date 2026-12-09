const GREETINGS = {
  morning: ['Good morning', 'Morning! What are we building?', 'Rise and ship', 'Fresh start. What’s first?'],
  afternoon: ['Good afternoon', 'Afternoon! What’s on the list?', 'Ready for the afternoon push?', 'Hey there, what’s next?'],
  evening: ['Good evening', 'Evening! One more thing?', 'Winding down, or just getting started?', 'What are we wrapping up?'],
  night: ['Good night, night owl', 'Burning the midnight oil?', 'Late one, huh?', 'Still up? Let’s make it count'],
}

function partOfDay(hour: number): keyof typeof GREETINGS {
  if (hour >= 5 && hour < 12) return 'morning'
  if (hour >= 12 && hour < 17) return 'afternoon'
  if (hour >= 17 && hour < 22) return 'evening'
  return 'night'
}

/** A random greeting for the time of day. */
export function greeting(now = new Date(), random = Math.random): string {
  const options = GREETINGS[partOfDay(now.getHours())]
  return options[Math.floor(random() * options.length)]
}
