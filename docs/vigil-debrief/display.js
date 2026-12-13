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

function listener() {
  const seat = current.seats[Number(byId("seat").value)];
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
                ["Самая долгая остановка", time.observed ? seconds.format(time.longest) + " с" : "—"]);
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
  for (const id of ["listener", "council", "day", "seat", "status", "error"]) byId(id).replaceChildren();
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
    meeting();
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
byId("day").onchange = meeting;
