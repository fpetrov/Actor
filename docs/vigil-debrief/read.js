"use strict";

// Only aggregate values leave this decoder. Deliberately ignore extra fields,
// e.g. seed, raw rehearsal windows or future potentially personal metadata.
function readDebrief(raw) {
  function require(ok) {
    if (!ok) throw new Error("Invalid Vigil debrief");
  }
  function count(n) {
    require(Number.isSafeInteger(n) && n >= 0 && n < 1_000_000);
    return n;
  }
  function flag(b) {
    require(typeof b === "boolean");
    return b;
  }
  function counts(row, keys) {
    return Object.fromEntries(keys.map(k => [k, count(row[k])]));
  }
  function still(row) {
    if (row == null) return null;
    const {observed_s: observed, longest_still_s: longest} = row;
    require(Number.isFinite(observed) && Number.isFinite(longest) &&
            0 <= longest && longest <= observed && observed < 100_000);
    return {observed, longest};
  }
  function seat(s) {
    const values = counts(s, ["outside", "rune_sights", "rune_reports"]);
    const street = s.street == null ? null : counts(s.street,
      ["heard", "openings", "answers", "requests", "accepted", "declined", "ready"]);
    const actions = s.after_accepting == null ? null : counts(s.after_accepting,
      ["walked", "at_place", "bandage", "order", "altar", "bell"]);
    if (actions && Object.hasOwn(s.after_accepting, "laid")) actions.laid = count(s.after_accepting.laid);
    if (street) {
      require(street.openings + street.requests <= street.heard && street.answers <= street.openings &&
              street.accepted + street.declined + street.ready <= street.requests);
    }
    if (actions) require(street && Object.values(actions).reduce((n, v) => n + v, 0) <= street.accepted);
    return {...values, street, actions, partial: flag(s.incomplete),
            beast: still(s.near_beast), work: still(s.near_workshop)};
  }
  require(raw?.schema === "vigil.local-debrief.v1" && Array.isArray(raw.agents) &&
          raw.agents.length >= 1 && raw.agents.length <= 8 && Array.isArray(raw.councils));
  const seats = raw.agents.map(seat);
  const meetings = new Map();
  let previous = 0;
  for (const row of raw.councils) {
    const day = count(row.day);
    const confirmed = flag(row.confirmed);
    require(day > previous && Array.isArray(row.agents) && row.agents.length === seats.length);
    const speaker = n => n === null && !confirmed ? null : count(n);
    const human = row.human === null ? null : count(row.human);
    require(human == null || seats.length < 8);
    meetings.set(day, {day, confirmed, human, agents: row.agents.map(speaker),
                       residents: speaker(row.residents), flow: null});
    previous = day;
  }
  // Older debriefs may lack exchanges, street totals or accepted actions.
  // Missing observations are never treated as zero.
  const exchanges = raw.exchanges === undefined ? [] : raw.exchanges;
  require(Array.isArray(exchanges));
  previous = 0;
  for (const row of exchanges) {
    const m = meetings.get(count(row.day));
    require(m && m.day > previous);
    previous = m.day;
    if (!flag(row.confirmed)) continue;
    const f = counts(row, ["invitations", "next_within_9s", "reply_phrases", "continued", "quiet", "unknown"]);
    require(m.confirmed && m.human != null && f.invitations <= m.human &&
            f.next_within_9s + f.continued + f.quiet + f.unknown === f.invitations &&
            f.reply_phrases <= f.next_within_9s && f.next_within_9s <= m.agents.reduce((n, v) => n + v, 0));
    m.flow = f;
  }
  return {seats, meetings, scripted: raw.scripted === true};
}

if (typeof module !== "undefined") module.exports = readDebrief;
