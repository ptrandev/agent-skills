// The schedule of a round: one minute, any hours, any days of the week, in local time of the machine. For example "41 0-23 * * *".

const hit = (field, value) => field === "*" || field.split(",").some((part) => {
  const [low, high = low] = part.split("-").map(Number);
  return low <= value && value <= high;
});

/** True for a schedule that t3-timers can read. One wrong row stops all timers. */
export function valid(text) {
  const [minute, hour, day, month, weekday, more] = String(text).trim().split(/\s+/);
  const list = (field, high) => field === "*" || String(field).split(",").every((part) => {
    const [, first, end = first] = /^(\d+)(?:-(\d+))?$/.exec(part) ?? [];
    return first !== undefined && +first <= +end && +end <= high;
  });
  return more === undefined && /^\d+$/.test(minute) && +minute < 60 && list(hour, 23) && day === "*" && month === "*" && list(weekday, 7);
}

/** The newest `count` starts before `now`, the newest first. */
export function starts(text, now, count) {
  const [minute, hour, , , weekday] = text.trim().split(/\s+/);
  const time = new Date(now), found = [];
  time.setMinutes(+minute, 0, 0);
  for (let i = 0; i < 24 * 8 * count && found.length < count; i++, time.setHours(time.getHours() - 1)) {
    if (time <= now && hit(hour, time.getHours()) && (hit(weekday, time.getDay()) || (time.getDay() === 0 && hit(weekday, 7)))) {
      found.push(new Date(time));
    }
  }
  return found;
}
