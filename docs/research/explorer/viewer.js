/* Operational names are kept in the archives. The page presents only published comparisons. */
(() => {
  "use strict";
  const studies = window.VIGIL_STUDIES;
  const get = id => document.getElementById(id);
  const studyPicker = get("study");
  const metricPicker = get("metric");
  const series = {
    "families-live": ["Выбор модели и порядок ответов", "Базовый советчик всегда берёт первый пункт перемешанного списка. Модели получают подробную или краткую инструкцию. Срок ответа во всех случаях равен 0,9 с.", "smol_brief", "nonfirst"],
    standby: ["Подстраховка у звонницы", "Доброволец обещает созвать сход. Услышавшие договор могут подготовить повязку. Инициатор с запасной повязкой может подойти ближе к звоннице.", "standby", "near_at_ring"],
    sharing: ["Передача повязок", "Мирные могут попросить у соседа запасную повязку. В половине партий разрешён разговор с глазу на глаз. Начало встречи и исход обмена зависят от самих участников.", "personal_share", "successful_rescues"],
    channels: ["Каналы общения и память", "В базовом варианте доступны разговоры рядом, на сходе и с глазу на глаз. Агенты помнят источники сведений.", "both", "belief_brier"],
    agents: ["Советы моделей и обучение", "Стратегии выбирают намерения из доступных вариантов. Ответы моделей получены заранее. Все четверо играют с одним типом стратегии.", "hybrid", "correct_ballots_per_civilian"],
    live: ["Локальная модель во время игры", "Одна локальная Qwen обслуживает четыре отдельных контекста. База использует подготовленную таблицу ответов.", "live", "speech_changes"],
    coordination: ["Осведомлённость и поручения", "Меняются представления о слушателях и распределение работы между партнёрами. Каждому доступно только его наблюдение.", "combined", "confirmed_per_minute"],
    routes: ["Возврат к прерванному пути", "После прерывания разрешено заново оценить цель движения. Варианты различаются стороной, которая получила эту возможность.", "both", "civilian_survival"],
    inquiry: ["Расследование с зеркалом", "Мирные пытаются получить зеркало через лавку или инженера. Важен результат, который успел получить сам голосующий.", "express", "mirror_before_vote"],
    reword: ["Уточнение просьб", "Встречный может не узнать просьбу. Варьируются формулировки, распознавание и возможность попросить собеседника повторить.", "pause", "recovered"],
    care: ["Помощь раненым", "Участники ориентируются на видимые предметы и услышанные обещания. Два агента могут одновременно идти к одному раненому.", "pledges", "successful_rescues"],
    response: ["Ожидание перевязки", "Мирные могут заново проверить состояние раненого во время перевязки или ещё по дороге. Число спасений помогает понять, почему изменилась длительность ожидания.", "monitor", "aid_unconfirmed_s"],
    timing: ["Память и время блефа", "Меняются память о заявлениях и момент, с которого монстр может выдвинуть ложное обвинение. Все каналы открыты.", "rush", "correct_ballots_per_civilian"],
    transfer: ["Где помогает обучение Q", "Агенты используют выученные оценки при выборе реплики, при голосовании или в обоих случаях. Обучение прошло на предыдущей версии игры.", "both", "correct_ballots_per_civilian"],
    morning: ["Первое поручение", "Когда у мирного есть три варианта первого хода одного приоритета, меняется порядок дел. Утренние показатели охватывают первые 45 секунд игрового времени. Победы учитывают всю партию.", "adaptive", "morning_ready_s"],
    verdict: ["Как обвинения влияют на сход", "Участники высказывают подозрение своими словами или называют подозреваемого через кнопку схода. Обычные жители учитывают в голосовании только формальные обвинения и собственные улики.", "plain_village", "resident_correct"]
  };
  const names = {
    first: "Первый пункт", smol: "SmolLM2", smol_brief: "SmolLM2 · кратко",
    equipped: "Взять повязку", standby: "Ещё и подойти",
    monitor: "Проверить при перевязке", attentive: "Проверить также по пути",
    open: "Без личной речи", open_share: "Без личной речи и с обменом", personal_share: "Все каналы и обмен",
    personal: "Все каналы", meeting: "Только сход", local: "Только рядом", both: "Рядом и на сходе",
    evidence: "Учёт источников", early: "Ранний блеф", rush: "Ранний блеф и четыре обвинения",
    silent: "Молчание", direct: "Личные улики", recent: "Четыре обвинения", mixture: "Смесь гипотез", repeat: "Повтор базы",
    rules: "Правила", random: "Случайный выбор", ensemble: "Четыре учителя", q: "Обучение Q", hybrid: "Гибрид",
    terra_low: "Terra · low", terra_high: "Terra · high", terra_brief: "Terra · кратко", sol_low: "Sol · low",
    sol_high: "Sol · high", astra_low: "Astra · low", astra_high: "Astra · high", qwen: "Qwen",
    qwen_brief: "Qwen · кратко", qwen_rotate: "Qwen · сдвиг", qwen_cycle: "Qwen · цикл",
    cached: "Таблица", live: "В игре", cycle: "В игре · цикл", standard: "Обычная игра",
    audience: "Слушатели", partners: "Партнёры", combined: "Вместе", fixed: "Без возврата", village: "Только мирные",
    monster: "Только монстр", purchase: "Готовое зеркало", frugal: "Меньше монет", express: "Меньше визитов",
    original: "Знакомые фразы", literal: "Точные совпадения", expanded: "Больше вариантов", passing: "На ходу",
    pause: "С паузой", signal: "Предмет в руке", greedy: "Ближайшие пары", total: "Сумма расстояний", pledges: "С учётом обещаний",
    speech: "Q для реплик", ballot: "Q для голосования",
    order: "Сначала заказ", provision: "Сначала повязка", search: "Сначала тайник", adaptive: "По профессии",
    formal: "Формальное обвинение", plain_village: "Мирные своими словами",
    plain_monster: "Монстр своими словами", plain_both: "Все своими словами"
  };
  const metrics = {
    nonfirst: ["Выбран не первый пункт", "Применённые советы, где модель предпочла другой пункт перемешанного списка. Включает осознанный выбор промолчать."],
    local_lines: ["Реплики вне схода", "Подтверждённые разговоры рядом, шёпот, крики и обращения с глазу на глаз."],
    model_requested: ["Запросы совета", "Сколько раз участники запросили совет во время матча."],
    model_accepted: ["Применённые советы", "Ответы, которые пришли вовремя и всё ещё подходили к ситуации."],
    model_expired: ["Время ответа истекло", "Запросы, срок ожидания которых истёк до применения совета."],
    worker_computed: ["Вычисленные ответы", "Завершённые вычисления модели, в том числе невостребованные."],
    worker_cached_input_tokens: ["Повторно использованные токены", "Сколько токенов общей части инструкции удалось не вычислять заново."],
    startup_s: ["Подготовка модели, с", "При смене модели загрузка и пробный запрос отнесены к первой следующей партии."],
    night_ready: ["С повязкой в руке", "Мирные с выбранной повязкой в первом наблюдении ночи."],
    near_at_ring: ["Рядом со звонницей", "Мирные не дальше 64 пикселей от двери в момент звона в первый день."],
    early_aid: ["Ранние спасения", "Подтверждённые спасения мирными в первые 20 игровых секунд ночи после первого схода."],
    night_seen: ["Дождались ночи", "Мирные с наблюдением первой ночи. Игра могла закончиться на сходе."],
    ring_seen: ["Наблюдали звон", "Мирные с наблюдением самой фазы звона в первый день."],
    ring_unlocated: ["Расстояние неизвестно", "Наблюдения звона без координат двери или самого игрока."],
    caller_near: ["Звонарь рядом", "Личное подтверждение звонаря в первый день совпало с его близостью к звоннице."],
    standby_arrived: ["Подошли на подстраховку", "Успешное завершение пути инициатора договора в первый день."],
    backup_selected: ["Подготовили повязку", "Подтверждённый выбор повязки во время ожидания добровольца в первый день."],
    sponsors: ["Инициаторы", "Сколько мирных ждали добровольца, которого сами попросили созвать сход."],
    sponsor_near: ["Инициаторы рядом", "Сколько таких инициаторов было рядом со звонницей при первом звоне."],
    wait_delegate: ["Ожидание звонаря, с", "Сумма времени, которое игроки провели в ожидании добровольца."],
    convened: ["Сходы с подтверждением", "Число сходов за матч с единственным подтверждённым звонарём."],
    bell_assigned_calls: ["Звонки по поручению", "Успешные вызовы, связанные с личной задачей добровольца."],
    bell_backup_calls: ["Резервные звонки", "Звонки после окончания срока ожидания добровольца."],
    extra_call_attempts: ["Лишние попытки", "Сумма попыток позвонить сверх первой за каждые игровые сутки."],
    stock_pairs: ["Пары с разными запасами", "У одного мирного есть лишняя повязка, другому она нужна. Каждый подходящий дуэт учитывается один раз за игровые сутки."],
    talk_pairs: ["В пределах разговора", "Пары, в которых оба могли обратиться друг к другу обычным голосом в один момент."],
    close_pairs: ["В пределах передачи", "Взаимный контакт на расстоянии до 38 пикселей без соседней стопки предметов."],
    spare_calls: ["Просьбы дать повязку"], lay_replies: ["Обещания поделиться"],
    matched_exchanges: ["Полученные повязки", "Даритель потратил одну повязку, адресат подобрал одну. Оба видели договорённость. Игра не нумерует предметы."],
    subsequent_help: ["После обмена помогли", "Сколько передач сопровождалось последующей помощью от получателя в те же игровые сутки. Какая именно повязка пригодилась, неизвестно."],
    exchange_private: ["Личные реплики об обмене", "Полученные адресатом просьбы и обещания с глазу на глаз."],
    exchange_overheard: ["Услышано прохожими", "Сумма просьб и обещаний об обмене, услышанных третьими лицами. Одну фразу могут услышать несколько путников."],
    marked_overheard: ["Услышано монстром", "Сколько чужих реплик об обмене услышал монстр в качестве прохожего."],
    exchange_wait_s: ["Ожидание при обмене", "Сумма по участникам за партию.", "с"],
    village_win: ["Победы деревни", "Доля партий с победой мирных по решению сервера.", "%"],
    belief_brier: ["Ошибка прогноза роли", "Средняя оценка Брайера у мирных в конце партии. Меньшее значение означает более точное распределение подозрений.", "Brier"],
    civilian_survival: ["Выживание мирных", "Доля выживших среди трёх управляемых мирных участников.", "%"],
    correct_ballots_per_civilian: ["Верные голоса мирных", "Число мирных, чей последний подтверждённый голос был против монстра, делённое на число мирных. В знаменатель входят и те, кто не голосовал.", "%"],
    initiated: ["Начатые разговоры", "Первые реплики без ссылки на предыдущую, включая предложения помощи, вопросы, предупреждения и показания. В одной беседе может быть несколько таких обращений."],
    mistaken_ballots_per_civilian: ["Ошибочные голоса", "Подтверждённые голоса за невиновных, делённые на число мирных. Воздержания исключены из числителя.", "%"],
    abstentions_per_civilian: ["Воздержания", "Подтверждённые воздержания, делённые на число мирных. Пропущенные голосования учитываются отдельно.", "%"],
    marked_switches: ["Смены подозрения после обмана", "Сколько раз после слов монстра мирный начал подозревать невиновного. Первое появление подозрения тоже считается."],
    lines: ["Принятые реплики", "Реплики агентов за партию. Каждая отправка учитывается один раз независимо от числа слушателей."],
    overheard_used: ["Ответы на подслушанное", "Сколько раз сторонний слушатель отреагировал на чужое обращение репликой или действием."],
    agreements: ["Взаимные союзы", "Пары участников, которые к концу партии считают друг друга союзниками. Исполнение поручений проверяется отдельно."],
    orders: ["Выполненные заказы", "Полевые заказы, завершённые управляемыми мирными за партию."],
    rescues: ["Спасения", "Подтверждённые спасения за партию. При частых ранениях может быть больше возможностей помочь."],
    work_share: ["Доля времени в действиях", "Время выполнения задач, делённое на суммарное время участников. Ожидание во время схода может быть оправданным.", "%"],
    alternatives: ["Изменённые решения", "Сколько предложений стратегии отличались от выбора по правилам."],
    adjusted_ballots: ["Изменённые решения о голосе", "Выбор советника отличался от предложения правил. Фактический голос проверяют отдельно."],
    speech_changes: ["Изменения в речи", "Предложения изменить выбор речевого действия за партию."],
    live_tokens: ["Токены во время игры", "Завершённые вычисления локальной модели за партию, включая ответы, пришедшие слишком поздно. Подготовка таблиц сюда не входит."],
    confirmed_per_minute: ["Действия в минуту", "Подтверждённые операции на минуту участия. Операции могут иметь разную ценность."],
    retired_share: ["Ожидание после отмены", "Все доступные цели временно исключены для текущего состояния.", "%"],
    no_goal_share: ["Время без предложенной цели", "Может включать ожидание на обязательной церемонии.", "%"],
    mean_longest_rest: ["Самая длинная пауза", "Среднее по участникам от их самой длинной паузы между заданиями.", "с"],
    audience_forecasts: ["Прогнозы для собеседников"], avoided: ["Избегание встреч"], covert_claims: ["Скрытые заявления"],
    interruptions: ["Прерывания заданий"], successful_attacks: ["Успешные действия монстра"],
    civilian_retried: ["Повторы пути мирных"], marked_retried: ["Повторы пути монстра"],
    civilian_recovery_s: ["Восстановление мирного", "Среднее на управляемого мирного за партию.", "с"],
    civilian_waiting_s: ["Ожидание мирного", "Среднее на управляемого мирного за партию.", "с"],
    mirror_before_vote: ["Проверки до голосования", "Личные результаты с установленным участником до подтверждённого голоса владельца зеркала в тот же день."],
    mirrors: ["Полученные зеркала"], mirror_checks: ["Проверки зеркалом"], mirror_coins: ["Монеты на расследование"],
    mirror_marks: ["Найденные метки"], mirror_clear: ["Проверки без метки"],
    mirror_unconfirmed: ["Изменения без квитанции"], mirror_unchanged: ["Попытки без изменения запасов"],
    first_questions: ["Первые вопросы"], not_understood: ["Непонятые вопросы"], repeats: ["Просьбы повторить"],
    recovered: ["Уточнённые вопросы"], answered_questions: ["Вопросы с ответом"], pledges: ["Принятые поручения"],
    listening_s: ["Время на уточнение", "Сумма по участникам за партию.", "с"],
    successful_rescues: ["Спасения мирными"], patient_visits: ["Попытки подойти к раненому"],
    overlap_visits: ["Возможные дубли помощи"], resident_rescues: ["Спасения жителей"], player_rescues: ["Спасения путников"],
    unsuccessful_aid: ["Помощь без подтверждения"], offers_spoken: ["Предложения помочь"],
    backup_wait_s: ["Ожидание подстраховки", "Сумма по участникам за партию.", "с"],
    aid_unconfirmed_s: ["Время без подтверждения", "Время всех попыток перевязки без подтверждённого результата. Включает прерванные попытки и ошибки.", "с"],
    aid_confirmed_s: ["Время успешных перевязок", "Сумма по мирным за партию.", "с"],
    aid_timeouts: ["Истёк срок ожидания", "Не пришло нужное обновление до конца отведённого времени."],
    aid_unseen: ["Пропал из виду", "Ранний выход из-за потери видимости. Проверка доступна в двух новых режимах."],
    aid_recovered: ["Уже встал", "Ранний выход при видимом выздоровлении без расхода повязки. Проверка доступна в двух новых режимах."],
    aid_unconfirmed_spend: ["Расход без подтверждения", "Количество потраченных повязок, для которых не подтверждён результат."],
    approach_changed: ["Смена раненого или состояния", "В конце подхода первоначальное ранение уже не было ближайшим видимым."],
    approach_changed_s: ["Время подходов со сменой цели", "Полная длительность таких подходов. Момент смены цели неизвестен.", "с"],
    approach_s: ["Всё время в пути к раненым", "Сумма по мирным за партию.", "с"],
    opening_choices: ["Выбор первого дела", "Сколько из трёх мирных действительно смогли выбрать первое дело. Обещание партнёру и срочная помощь имеют приоритет."],
    morning_ready_s: ["Готовность мирных", "Сколько секунд у мирного была повязка и одновременно деревня выполнила минимум две работы, включая полевую. Среднее по всем трём мирным.", "с"],
    morning_work_s: ["Готовность деревни", "Сколько секунд мирные видели, что выполнены минимум две работы, включая полевую. Среднее по всем трём мирным.", "с"],
    morning_kit_s: ["Запас повязок", "Сколько секунд у мирного была хотя бы одна повязка. Среднее по всем трём мирным.", "с"],
    resident_correct: ["Голоса жителей за монстра", "Число голосов обычных жителей против монстра в первый день за партию. Голоса четырёх агентов вычтены из общего итога."],
    resident_mistakes: ["Ошибки жителей", "Сколько голосов обычных жителей было против невиновного в первый день."],
    resident_abstain: ["Воздержания жителей", "Сколько обычных жителей воздержалось при голосовании в первый день."],
    correct_exile: ["Изгнали монстра", "Доля партий, в которых монстра изгнали на первом сходе в день старта.", "%"],
    innocent_exile: ["Изгнали невиновного", "Доля партий с изгнанием невиновного в первый день.", "%"],
    one_switch: ["Хватило бы одного голоса", "Доля партий, где для гарантированного изгнания монстра в первый день достаточно изменить ровно один голос мирного агента. Прочие голоса сохраняются.", "%"],
    outvoted: ["Даже трёх голосов мало", "Доля партий, где при неизменных голосах жителей и монстра трое мирных агентов не могли добиться изгнания монстра даже по жребию.", "%"],
    ready_at_loss: ["Работы готовы, деревня проиграла", "Доля всех партий, в которых заказы выполнены, но к рассвету кто-то погиб.", "%"]
  };

  if (!studies || !Object.keys(studies).length) return;
  const elem = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const select = (box, keys, labels, active) => {
    box.replaceChildren(...keys.map(id => new Option(labels[id][0], id)));
    box.value = keys.includes(active) ? active : keys[0];
  };
  const mean = xs => xs.reduce((a, b) => a + b, 0) / xs.length;
  const equal = (a, b) => Math.abs(a - b) < 1e-7;
  const rounded = (v, digits) => {
    const x = Math.abs(v) < 0.5 * 10 ** -digits ? 0 : v;
    return x.toLocaleString("ru-RU", {maximumFractionDigits: digits}).replace("-", "−");
  };
  let current, activeMetric, chosen, asMean, asDelta;
  const label = key => {
    if (key === "both" && current === "routes") return "Обе стороны";
    if (key === "both" && current === "transfer") return "Q для обоих решений";
    return names[key] || key;
  };
  function focusVariant(key) {
    const {reference, seeds, metrics: all} = studies[current];
    const rows = all[activeMetric];
    chosen = key !== reference && Object.hasOwn(rows, key) ? key :
      Object.keys(rows).find(x => x !== reference);
    for (const button of get("forest").querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.value === chosen));
    }
    get("detailTitle").textContent = label(reference) + " → " + label(chosen);
    let higher = 0, lower = 0;
    const pairs = seeds.map((s, i) => {
      const a = rows[reference].points[i], b = rows[chosen].points[i];
      const sign = equal(a, b) ? 0 : b > a ? 1 : -1;
      higher += Number(sign > 0);
      lower += Number(sign < 0);
      const tile = elem("div", null, "pair " + (sign ? sign > 0 ? "more" : "less" : "same"));
      const nums = elem("b");
      nums.append(asMean(a), elem("strong", sign ? sign > 0 ? "↗" : "↘" : "="), asMean(b));
      tile.append(elem("span", "Старт " + s), nums);
      return tile;
    });
    get("seeds").replaceChildren(...pairs);
    get("summary").replaceChildren(...["Выше · " + higher, "Ниже · " + lower,
      "Совпало · " + (seeds.length - higher - lower)].map(t => elem("span", t)));
    const hash = [current, activeMetric, chosen].join("/");
    if (location.hash !== "#" + hash) {
      try { history.replaceState(null, "", "#" + hash); } catch { /* Read-only file previews. */ }
    }
  }

  function render(key) {
    const data = studies[current];
    activeMetric = metricPicker.value;
    const [title, description, unit] = metrics[activeMetric];
    const rows = data.metrics[activeMetric], ref = data.reference;
    const digits = unit === "%" ? 1 : unit === "Brier" ? 4 : 2;
    const num = x => rounded(unit === "%" ? x * 100 : x, digits);
    asMean = x => num(x) + (unit === "%" ? "%" : unit === "с" ? " с" : "");
    asDelta = x => (x > 0 && num(x) !== "0" ? "+" : "") + num(x);
    const suffix = unit === "%" ? ", п. п." : unit === "с" ? ", с" : "";
    get("measure").textContent = title;
    get("definition").textContent = description || "Среднее число за одну партию.";
    get("comparison").textContent = "Разница с базой" + suffix;
    const ids = [ref, ...data.arms.filter(k => k !== ref)];
    const extent = Math.max(0, ...ids.flatMap(k => [...(rows[k].ci || []), rows[k].delta || 0].map(Math.abs)));
    const domain = extent > 0 ? extent * 1.1 : 1;
    const axis = x => 50 + 50 * (x / domain);
    get("ticks").replaceChildren(...[-domain, 0, domain].map(x => elem("span", extent || x === 0 ? asDelta(x) : "")));
    get("forest").replaceChildren(...ids.map(id => {
      const reference = id === ref;
      const {points, ci, delta} = rows[id];
      const row = elem(reference ? "div" : "button", null, "row" + (reference ? " base" : ""));
      const mark = elem("span", null, "mark");
      mark.setAttribute("aria-hidden", "true");
      const change = elem("span", reference ? "База" : asDelta(delta), "delta");
      if (!reference) {
        row.type = "button";
        row.value = id;
        const bar = elem("span", null, "range");
        bar.style.left = axis(ci[0]) + "%";
        bar.style.width = (axis(ci[1]) - axis(ci[0])) + "%";
        mark.append(bar);
        change.append(elem("small", " [" + asDelta(ci[0]) + " … " + asDelta(ci[1]) + "]"));
        row.addEventListener("click", () => focusVariant(id));
        row.setAttribute("aria-label", label(id) + ". Среднее " + asMean(mean(points)) +
          ". Разница " + asDelta(delta) + suffix + ". Интервал от " + asDelta(ci[0]) + " до " + asDelta(ci[1]));
      }
      const point = elem("span", null, "point");
      point.style.left = axis(reference ? 0 : delta) + "%";
      mark.append(point);
      row.append(elem("span", label(id), "label"), elem("span", asMean(mean(points))), mark, change);
      return row;
    }));
    const repeat = rows.repeat;
    const count = repeat ? repeat.points.filter((v, i) => !equal(v, rows[ref].points[i])).length : 0;
    get("repeat").textContent = repeat ? "Два запуска базы дали разные значения в " + count + " из " +
      data.seeds.length + " пар. Выберите строку, чтобы проверить каждый старт." :
      "Выберите строку, чтобы посмотреть обе партии каждого старта.";
    focusVariant(key);
  }

  function changeStudy(key, metric) {
    current = studyPicker.value;
    const panel = studies[current];
    const [, context, defaultArm, defaultMetric] = series[current];
    const n = panel.seeds.length, m = panel.arms.length;
    get("count").textContent = n + " × " + m + " = " + n * m + " партий";
    get("context").textContent = context;
    get("source").href = "../results/" + panel.archive + "/report.json";
    get("protocol").href = "../../../experiments/vigil-social/" + current + ".json";
    get("config").textContent = panel.config;
    get("assembly").textContent = panel.assembly;
    select(metricPicker, Object.keys(panel.metrics), metrics,
      Object.hasOwn(panel.metrics, metric) ? metric : defaultMetric);
    render(key !== panel.reference && panel.arms.includes(key) ? key : defaultArm);
  }
  studyPicker.addEventListener("change", () => changeStudy());
  metricPicker.addEventListener("change", () => render(chosen));
  function restore() {
    const [page, metric, arm] = location.hash.slice(1).split("/");
    select(studyPicker, Object.keys(studies), series, page);
    changeStudy(arm, metric);
  }
  window.addEventListener("hashchange", restore);
  restore();
  get("notice").hidden = true;
  get("content").hidden = false;
})();
