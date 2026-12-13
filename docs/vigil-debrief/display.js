"use strict";

const byId = id => document.getElementById(id);
const seconds = new Intl.NumberFormat("ru", {maximumFractionDigits: 3});
const agent = i => "Агент " + (i + 1);
let current;
let request = 0;

function element(tag, text, kind) {
  const node = document.createElement(tag);
  if (kind) node.className = kind;
  if (text != null) node.textContent = text;
  return node;
}

function group(title, items, note, bars = false) {
  const panel = element("div", null, "panel");
  panel.append(element("h3", title));
  const values = element("dl");
  const max = bars ? Math.max(1, ...items.map(row => row[1])) : 1;
  for (const [label, value, type] of items) {
    const line = element("div", null, type);
    const quantity = element("dd");
    if (bars && value != null) {
      const bar = element("meter");
      bar.setAttribute("aria-hidden", "true");
      bar.max = max;
      bar.value = value;
      quantity.append(bar);
    }
    quantity.append(element("span", value ?? "—"));
    line.append(element("dt", label), quantity);
    values.append(line);
  }
  panel.append(values);
  if (note) panel.append(element("p", note, "note"));
  return panel;
}

function meeting() {
  const row = current.meetings.get(Number(byId("day").value));
  const root = byId("council");
  if (!row) {
    root.replaceChildren(element("p", "Сводка не содержит записей схода.", "notice"));
    return;
  }
  const counts = row.agents.map((n, i) => [agent(i), n]);
  if (row.human != null) counts.unshift([current.scripted ? "Сценарный игрок" : "Вы", row.human, "own"]);
  counts.push(["Жители вместе", row.residents, "residents"]);
  const left = group("Доставленные реплики", counts,
    "Копии реплики у слушателей не прибавляются. У фоновых жителей показана общая сумма.", true);
  const f = row.flow;
  const right = element("div", null, "panel");
  if (!row.confirmed) {
    right.append(element("h3", "Неполный подсчёт"), element("p",
      "Записи расходятся или содержат пропуски. Прочерк означает, что число неизвестно. Сравнивать активность по такой записи рискованно."));
  } else if (!f || !f.invitations) {
    right.append(element("h3", "Общие вопросы"), element("p", row.human == null
      ? "Это запись наблюдателя. Отдельного счётчика для человека здесь нет."
      : !f ? "Данные об откликах отсутствуют или наблюдатели не согласны."
        : "Вопросов ко всему сходу, которые распознали агенты, в этой записи нет."));
  } else {
    root.replaceChildren(left, group("После общих вопросов · " + f.invitations, [
      ["Заговорил агент", f.next_within_9s], ["Продолжил игрок", f.continued],
      ["Прошло 9 секунд в тишине", f.quiet], ["Недостаточно данных", f.unknown]
    ], f.next_within_9s
        ? "Учитываем первую реплику за 9 секунд. Фраз с признаками ответа — " + f.reply_phrases +
          " из " + f.next_within_9s + ". Близость по времени ещё не доказывает связь."
        : "В доступных записях никто из агентов не заговорил первым в течение девяти секунд после вопроса."));
    return;
  }
  root.replaceChildren(left, right);
}

function stop(span) {
  return span?.observed ? seconds.format(span.longest) + " с" : null;
}

const topics = {
  talk: {
    title: "Разговор рядом", available: s => s.street,
    headers: ["Слышал", "Вопросы", "Ответы"],
    values: s => [s.street?.heard, s.street?.openings, s.street?.answers],
    note: "Путник мог слышать и реплики игрока, обращённые к другим. К вопросам относятся и приветствия."
  },
  requests: {
    title: "Просьбы", available: s => s.street,
    headers: ["Просьб", "Согласий", "Действий"],
    values: s => [s.street?.requests, s.street?.accepted,
                  s.actions && Object.values(s.actions).reduce((sum, n) => sum + n, 0)],
    note: "Учитываем первое действие после согласия. Путник может прерваться из-за опасности или отмены просьбы."
  },
  runes: {
    title: "Сбор руны", available: () => true,
    headers: ["Видел сбор", "Упомянул игрока"],
    values: s => [s.rune_sights, s.rune_reports],
    note: "Свидетель может назвать замеченного игрока несколько раз. Упоминания считаются отдельно от наблюдений."
  },
  night: {
    title: "Остановки ночью", available: s => s.beast || s.work,
    headers: ["У зверя", "У мастерской"],
    values: s => [stop(s.beast), stop(s.work)],
    note: "Самая долгая остановка, пока путник мог двигаться. В подробностях видно, сколько времени он провёл рядом со зверем или у мастерской."
  }
};

function compare() {
  const root = byId("comparison");
  if (root.hidden) return;
  const topic = topics[byId("topic").value];
  const table = element("table");
  table.setAttribute("aria-label", topic.title);
  const heading = table.createTHead().insertRow();
  for (const title of ["Путник", ...topic.headers]) {
    const head = element("th", title);
    head.scope = "col";
    heading.append(head);
  }
  const body = table.createTBody();
  current.seats.forEach((seat, index) => {
    const row = body.insertRow();
    const head = element("th");
    head.scope = "row";
    const choose = element("button", agent(index) + (seat.partial ? " *" : ""));
    choose.setAttribute("aria-controls", "listener");
    choose.setAttribute("aria-pressed", String(index === byId("seat").selectedIndex));
    choose.onclick = () => {
      byId("seat").selectedIndex = index;
      listener();
      byId("seat").focus({preventScroll: true});
      byId("detail").scrollIntoView({block: "start"});
    };
    head.append(choose);
    row.append(head);
    for (const value of topic.values(seat)) {
      row.append(element("td", value ?? "—", value == null ? "missing" : ""));
    }
  });
  const partial = current.seats.some(s => s.partial);
  root.replaceChildren(table, element("p", topic.note + " Прочерк означает отсутствие данных." +
    (partial ? " Звёздочкой отмечены неполные записи." : ""), "note"));
}

function listener() {
  const index = byId("seat").selectedIndex;
  const seat = current.seats[index];
  byId("comparison").querySelectorAll("button").forEach((button, i) =>
    button.setAttribute("aria-pressed", String(i === index)));
  const root = byId("listener");
  const {street: s, actions: a} = seat;
  const parts = [];
  if (seat.partial) parts.push(element("p", "В личной записи путника есть пропуски. Часть событий могла не попасть в сводку.", "notice"));
  if (s) {
    parts.push(group("Разговор с игроком", [
      ["Услышал реплик", s.heard], ["Приветствий и вопросов", s.openings],
      ["Ответил на них", s.answers], ["Распознал просьб", s.requests],
      ["Согласился", s.accepted], ["Отказался", s.declined], ["Бинт уже был при нём", s.ready]
    ], "Ждём ответ в том же канале до шести секунд. На просьбу поделиться бинтом даём три секунды и учитываем ответ потише."));
    if (a) parts.push(group("После согласия", [
      ["Прошёл вместе с игроком", a.walked], ["Добрался до места встречи", a.at_place],
      ["Купил бинт", a.bandage],
      ...(a.laid === undefined ? [] : [["Положил бинт рядом", a.laid]]),
      ["Выполнил заказ", a.order], ["Оказался у алтаря", a.altar],
      ["Созвал сход", a.bell]
    ], "Не больше одного наблюдаемого действия на согласие. Ноль может означать, что наблюдения прервались."));
  }
  parts.push(group("Свидетельства", [
    ["Реплик вне схода", seat.outside], ["Видел сбор руны", seat.rune_sights],
    ["Сообщил о замеченном игроке", seat.rune_reports]
  ], "Один свидетель может говорить о том же человеке несколько раз. Устное сообщение не гарантирует, что его услышали."));
  const motion = [];
  for (const [label, time] of [["Рядом со зверем", seat.beast], ["У своей мастерской", seat.work]]) {
    if (!time) continue;
    motion.push([label, time.observed ? seconds.format(time.observed) + " с" : "—"],
                ["Самая долгая остановка", stop(time)]);
  }
  if (motion.length) parts.push(group("Движение ночью", motion,
    "Измерены интервалы, когда путник мог двигаться. Прочерк означает отсутствие замера. Причину остановки по этим числам определить нельзя."));
  root.replaceChildren(...parts);
}

function reset() {
  current = null;
  byId("file").value = "";
  byId("guide").hidden = byId("cover").hidden = false;
  byId("report").hidden = byId("clear").hidden = true;
  for (const id of ["listener", "council", "day", "seat", "topic", "comparison", "status", "error"]) {
    byId(id).replaceChildren();
  }
}

async function openFile(file) {
  const id = ++request;
  reset();
  try {
    if (!file || file.size > 256 * 1024) throw new Error("Expected a small report");
    const data = readDebrief(JSON.parse(await file.text()));
    if (id !== request) return;
    current = data;
    const days = [...data.meetings.keys()];
    byId("days").hidden = !days.length;
    byId("day").replaceChildren(...days.map(day => new Option("День " + day, day)));
    byId("seat").replaceChildren(...data.seats.map((_, i) => new Option(agent(i), i)));
    byId("seat").disabled = data.seats.length === 1;
    const choices = Object.entries(topics).filter(([, topic]) => data.seats.some(topic.available));
    byId("topic").replaceChildren(...choices.map(([id, topic]) => new Option(topic.title, id)));
    byId("comparison").hidden = data.seats.length === 1;
    byId("topics").hidden = data.seats.length === 1 || choices.length === 1;
    meeting();
    compare();
    listener();
    byId("cover").hidden = byId("guide").hidden = true;
    byId("report").hidden = byId("clear").hidden = false;
    byId("status").textContent = data.scripted ? "Проверка со сценарным игроком" : "Сводка открыта";
  } catch {
    if (id !== request) return;
    reset();
    byId("error").textContent = "Не удалось прочитать сводку. Выберите исходный debrief.json из папки дозора размером до 256 КБ.";
  }
}

byId("open").onclick = () => byId("file").click();
byId("file").onchange = e => openFile(e.target.files[0]);
byId("clear").onclick = () => {
  ++request;
  reset();
  byId("open").focus();
};
byId("seat").onchange = listener;
byId("topic").onchange = compare;
byId("day").onchange = meeting;
