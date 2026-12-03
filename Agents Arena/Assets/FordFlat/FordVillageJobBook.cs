using UnityEngine;

namespace Actor.Presentation
{
    public sealed partial class FordVillage
    {
        private enum JobPlace : byte
        {
            OilYard, WestOil, SouthOil, Bakehouse, EastBakehouse, HerbClearing, HerbHouse,
            Watermill, Belfry, Carpentry, WestCarpentry, Granary, Shrine, Ferry, NorthBridge, Ford, Well
        }

        private enum JobWork : byte { Gather, Deliver, Inspect, Supply, Light, Fresh }

        private readonly struct JobStop
        {
            public readonly JobPlace place;
            public readonly JobWork work;
            public readonly string note;
            public readonly FordItem item;

            public JobStop(JobPlace place, JobWork work, string note, FordItem item = FordItem.None)
            {
                this.place = place;
                this.work = work;
                this.note = note;
                this.item = item;
            }
        }

        private sealed class VillageOrder
        {
            public readonly string title;
            public readonly int wage;
            public readonly FordItem reward;
            public readonly JobStop[] stops;

            public VillageOrder(string title, int wage, FordItem reward, params JobStop[] stops)
            {
                this.title = title;
                this.wage = wage;
                this.reward = reward;
                this.stops = stops;
            }
        }

        private static JobStop CollectJobItem(JobPlace place, string note) => new(place, JobWork.Gather, note);
        private static JobStop DeliverJobItem(JobPlace place, string note) => new(place, JobWork.Deliver, note);
        private static JobStop RushJobItem(JobPlace place, string note) => new(place, JobWork.Fresh, note);
        private static JobStop InspectJobSite(JobPlace place, string note) => new(place, JobWork.Inspect, note);
        private static JobStop SupplyJobItem(JobPlace place, FordItem item, string note) => new(place, JobWork.Supply, note, item);
        private static JobStop LightJobTorch(JobPlace place, string note) => new(place, JobWork.Light, note);

        private static readonly (string text, Vector2 approach)[] VillageJobSites =
        {
            ("Масляный двор", new(659, 631)), ("Западный масляный двор", new(343, 1103)),
            ("Южный масляный двор", new(726, 923)), ("Пекарня у площади", new(820, 722)),
            ("Восточная пекарня", new(1485, 691)), ("Лесной дом травницы", new(352, 431)),
            ("Южный дом травницы", new(1002, 880)), ("Водяная мельница", new(1215, 733)),
            ("Звонница", new(964, 751)), ("Плотницкий двор", new(850, 949)),
            ("Западная мастерская", new(477, 565)), ("Восточный амбар", new(1727, 487)),
            ("Лесная часовня", new(846, 221)), ("Переправа", new(1352, 1054)),
            ("Северный мост", new(1234, 305)), ("Каменный брод", new(1283, 1130)),
            ("Колодец у площади", new(886, 799))
        };

        private static readonly VillageOrder[][] VillageJobBook =
        {
            new VillageOrder[] // Фонарщик
            {
                new("Огни над водой", 5, FordItem.Oil,
                    CollectJobItem(JobPlace.OilYard, "Возьми смоляной фитиль"),
                    LightJobTorch(JobPlace.Ferry, "Зажги огонь для паромщика"),
                    DeliverJobItem(JobPlace.Belfry, "Оставь отметку о переправе")),
                new("Свет на дальнем амбаре", 5, FordItem.Resin,
                    CollectJobItem(JobPlace.SouthOil, "Возьми кожаный колпак"),
                    InspectJobSite(JobPlace.Granary, "Вычисти копоть из фонаря"),
                    LightJobTorch(JobPlace.Granary, "Запали вычищенный фонарь")),
                new("Лампа для часовни", 6, FordItem.SilverDust,
                    CollectJobItem(JobPlace.WestOil, "Забери восковую обмотку"),
                    InspectJobSite(JobPlace.Shrine, "Подгони обмотку под чашу"),
                    LightJobTorch(JobPlace.Shrine, "Зажги огонь на тропе")),
                new("Смоляная мерка", 4, FordItem.Resin,
                    CollectJobItem(JobPlace.WestCarpentry, "Собери сосновую смолу"),
                    InspectJobSite(JobPlace.OilYard, "Сверь густоту смеси"),
                    DeliverJobItem(JobPlace.Bakehouse, "Отдай пекарю смолу для печи")),
                new("Фонарь у брода", 6, FordItem.Glass,
                    CollectJobItem(JobPlace.HerbHouse, "Возьми сухой дягиль для дыма"),
                    LightJobTorch(JobPlace.Ford, "Подай огонь на камнях"),
                    DeliverJobItem(JobPlace.Ferry, "Предупреди о мелководье")),
                new("Масло и мука", 4, FordItem.Bread,
                    SupplyJobItem(JobPlace.Watermill, FordItem.Oil, "Смажь ось одной склянкой масла"),
                    InspectJobSite(JobPlace.Watermill, "Послушай холостой ход"),
                    RushJobItem(JobPlace.EastBakehouse, "Доставь пробу тёплого масла")),
                new("Два сторожевых огня", 7, FordItem.Glass,
                    CollectJobItem(JobPlace.OilYard, "Возьми сухую лучину"),
                    LightJobTorch(JobPlace.NorthBridge, "Освети северный настил"),
                    LightJobTorch(JobPlace.Granary, "Освети амбарную тропу"),
                    DeliverJobItem(JobPlace.Shrine, "Оставь лучину путникам")),
                new("Стекло перед дождём", 5, FordItem.Copper,
                    CollectJobItem(JobPlace.EastBakehouse, "Забери отогретое стекло"),
                    InspectJobSite(JobPlace.Ferry, "Проверь стекло по раме"),
                    DeliverJobItem(JobPlace.SouthOil, "Верни старую вставку фонарщику"))
            },
            new VillageOrder[] // Пекарь
            {
                new("Хлеб с восточного поля", 5, FordItem.Bread,
                    CollectJobItem(JobPlace.Granary, "Возьми мешок с печатью"),
                    InspectJobSite(JobPlace.Watermill, "Проверь тонкость помола"),
                    DeliverJobItem(JobPlace.Bakehouse, "Выгрузи муку у печи")),
                new("Каравай сторожу", 5, FordItem.Cloth,
                    SupplyJobItem(JobPlace.Bakehouse, FordItem.Bread, "Заверни один каравай"),
                    DeliverJobItem(JobPlace.NorthBridge, "Оставь свёрток сторожу"),
                    DeliverJobItem(JobPlace.Belfry, "Занеси дощечку в учёт")),
                new("Пряная корка", 5, FordItem.Bandage,
                    CollectJobItem(JobPlace.HerbClearing, "Собери сушёный дягиль"),
                    InspectJobSite(JobPlace.EastBakehouse, "Отмерь пряности у печи"),
                    RushJobItem(JobPlace.Ferry, "Доставь тёплый пряный хлеб")),
                new("Пирог для плотников", 5, FordItem.Resin,
                    CollectJobItem(JobPlace.SouthOil, "Возьми горшочек постного масла"),
                    DeliverJobItem(JobPlace.EastBakehouse, "Смажь форму и забери пирог"),
                    RushJobItem(JobPlace.Carpentry, "Доставь горячий пирог")),
                new("Чистая закваска", 4, FordItem.Flour,
                    CollectJobItem(JobPlace.Well, "Набери свежую воду"),
                    InspectJobSite(JobPlace.Bakehouse, "Сверь густоту закваски"),
                    DeliverJobItem(JobPlace.EastBakehouse, "Поделись закваской")),
                new("Амбарная печать", 6, FordItem.Copper,
                    CollectJobItem(JobPlace.Belfry, "Возьми учётную дощечку"),
                    InspectJobSite(JobPlace.Granary, "Сверь печати мешков"),
                    DeliverJobItem(JobPlace.EastBakehouse, "Сдай оттиски пекарю")),
                new("Хлеб на тропе", 7, FordItem.SilverDust,
                    SupplyJobItem(JobPlace.EastBakehouse, FordItem.Bread, "Заверни дорожный каравай"),
                    DeliverJobItem(JobPlace.Shrine, "Оставь хлеб под навесом"),
                    InspectJobSite(JobPlace.Shrine, "Закрой ящик от сырости"),
                    DeliverJobItem(JobPlace.HerbClearing, "Сообщи о запасе травнице")),
                new("Жаровня паромщика", 4, FordItem.Oil,
                    CollectJobItem(JobPlace.Ferry, "Возьми остывшую жаровню"),
                    InspectJobSite(JobPlace.Bakehouse, "Проверь тягу жаровни"),
                    DeliverJobItem(JobPlace.Ford, "Оставь жаровню у брода"))
            },
            new VillageOrder[] // Травница
            {
                new("Чистая вода для настоя", 4, FordItem.Bandage,
                    CollectJobItem(JobPlace.Well, "Набери воды для отвара"),
                    InspectJobSite(JobPlace.HerbHouse, "Проверь настой на осадок"),
                    RushJobItem(JobPlace.Bakehouse, "Отнеси тёплый настой пекарю")),
                new("Перевязь у брода", 5, FordItem.Cloth,
                    SupplyJobItem(JobPlace.HerbHouse, FordItem.Bandage, "Подготовь одну перевязь"),
                    DeliverJobItem(JobPlace.Ford, "Оставь перевязь на сухом камне"),
                    DeliverJobItem(JobPlace.Ferry, "Сообщи о запасе паромщику")),
                new("Рябина под звон", 5, FordItem.WispSalt,
                    CollectJobItem(JobPlace.Shrine, "Сними рябину у часовни"),
                    InspectJobSite(JobPlace.HerbClearing, "Отбери целые ягоды"),
                    DeliverJobItem(JobPlace.Belfry, "Разложи рябину у звонницы")),
                new("Полынь от мучных жуков", 6, FordItem.Flour,
                    CollectJobItem(JobPlace.HerbClearing, "Возьми горькую полынь"),
                    InspectJobSite(JobPlace.Granary, "Осмотри сырые мешки"),
                    DeliverJobItem(JobPlace.Watermill, "Отдай сбор мельнику")),
                new("Соль для переправы", 7, FordItem.WispSalt,
                    SupplyJobItem(JobPlace.HerbHouse, FordItem.WispSalt, "Запечатай щепоть светосоли"),
                    InspectJobSite(JobPlace.Ford, "Сверь глубину по камням"),
                    DeliverJobItem(JobPlace.Ferry, "Оставь щепоть паромщику")),
                new("Дым для сырого двора", 5, FordItem.Resin,
                    CollectJobItem(JobPlace.SouthOil, "Забери смоляную лепёшку"),
                    InspectJobSite(JobPlace.HerbHouse, "Сверь состав благовония"),
                    LightJobTorch(JobPlace.HerbClearing, "Зажги огонь рядом с навесом")),
                new("Сад у плотника", 5, FordItem.Copper,
                    CollectJobItem(JobPlace.WestCarpentry, "Подбери сухой рассадный короб"),
                    InspectJobSite(JobPlace.HerbClearing, "Отбери корни для посадки"),
                    DeliverJobItem(JobPlace.HerbHouse, "Поставь короб у грядки")),
                new("Три сухих пакета", 7, FordItem.Glass,
                    CollectJobItem(JobPlace.HerbClearing, "Раздели аптечный запас"),
                    DeliverJobItem(JobPlace.Bakehouse, "Оставь пакет у печи"),
                    DeliverJobItem(JobPlace.Ferry, "Оставь пакет у лодки"),
                    DeliverJobItem(JobPlace.Granary, "Убери последний пакет на полку"))
            },
            new VillageOrder[] // Мельник
            {
                new("Сухое зерно", 5, FordItem.Flour,
                    InspectJobSite(JobPlace.Granary, "Проверь зерно на сырость"),
                    RushJobItem(JobPlace.Watermill, "Доставь пробу до отсыревания"),
                    DeliverJobItem(JobPlace.EastBakehouse, "Отнеси пробу муки пекарю")),
                new("Стук оси", 5, FordItem.Copper,
                    CollectJobItem(JobPlace.Carpentry, "Забери новый деревянный клин"),
                    InspectJobSite(JobPlace.Watermill, "Послушай ось после подгонки"),
                    DeliverJobItem(JobPlace.WestCarpentry, "Сдай мерку старой посадки")),
                new("Вода по зарубку", 6, FordItem.Oil,
                    CollectJobItem(JobPlace.Watermill, "Возьми мерную рейку"),
                    InspectJobSite(JobPlace.NorthBridge, "Сними верхнюю отметку воды"),
                    InspectJobSite(JobPlace.Ford, "Сними нижнюю отметку воды"),
                    DeliverJobItem(JobPlace.Ferry, "Передай обе отметки паромщику")),
                new("Мука из запаса", 4, FordItem.Bread,
                    SupplyJobItem(JobPlace.Watermill, FordItem.Flour, "Отложи один мешок муки"),
                    DeliverJobItem(JobPlace.Bakehouse, "Отнеси отложенную муку"),
                    DeliverJobItem(JobPlace.Belfry, "Передай дощечку с расходом")),
                new("Масло на подшипник", 4, FordItem.Resin,
                    CollectJobItem(JobPlace.OilYard, "Забери горшочек машинного масла"),
                    InspectJobSite(JobPlace.Watermill, "Сверь шум смазанной оси"),
                    RushJobItem(JobPlace.Ferry, "Доставь остаток масла до загустения")),
                new("Лодка за мешками", 6, FordItem.Cloth,
                    CollectJobItem(JobPlace.Ferry, "Забери запасную стропу"),
                    InspectJobSite(JobPlace.Granary, "Подгони стропу под мешок"),
                    DeliverJobItem(JobPlace.EastBakehouse, "Доставь груз у восточной печи")),
                new("Тихий жернов", 5, FordItem.SilverDust,
                    CollectJobItem(JobPlace.Shrine, "Забери каменный пробник"),
                    InspectJobSite(JobPlace.Watermill, "Сверь звук жернова с пробником"),
                    DeliverJobItem(JobPlace.HerbHouse, "Передай каменную пыль травнице")),
                new("Счёт двух печей", 7, FordItem.Flour,
                    CollectJobItem(JobPlace.Bakehouse, "Сними западный заказ"),
                    CollectJobItem(JobPlace.EastBakehouse, "Сними восточный заказ"),
                    InspectJobSite(JobPlace.Granary, "Сверь запас для обеих печей"),
                    DeliverJobItem(JobPlace.Watermill, "Повесь на стену общий счёт"))
            },
            new VillageOrder[] // Звонарь
            {
                new("Испытание эха", 5, FordItem.Copper,
                    CollectJobItem(JobPlace.Belfry, "Возьми дощечку для нот"),
                    InspectJobSite(JobPlace.Shrine, "Выслушай лесное эхо"),
                    RushJobItem(JobPlace.HerbClearing, "Передай время сигнала без задержки")),
                new("Звон при паводке", 6, FordItem.Oil,
                    CollectJobItem(JobPlace.Ferry, "Забери отметку паводка"),
                    InspectJobSite(JobPlace.Ford, "Проверь, ушла ли вода"),
                    DeliverJobItem(JobPlace.Belfry, "Занеси уровень в книгу")),
                new("Тревога на севере", 6, FordItem.WispSalt,
                    CollectJobItem(JobPlace.Belfry, "Возьми северный сигнальный клин"),
                    LightJobTorch(JobPlace.NorthBridge, "Зажги сигнальную чашу"),
                    DeliverJobItem(JobPlace.Granary, "Объясни амбарный условный огонь")),
                new("Ремень колокола", 5, FordItem.Cloth,
                    CollectJobItem(JobPlace.WestCarpentry, "Забери крепёж для языка"),
                    InspectJobSite(JobPlace.Belfry, "Проверь натяжение крепежа"),
                    DeliverJobItem(JobPlace.SouthOil, "Сдай старый крепёж во двор")),
                new("Мягкий вечерний звон", 4, FordItem.Bread,
                    CollectJobItem(JobPlace.HerbHouse, "Возьми мягкую набивку"),
                    InspectJobSite(JobPlace.Belfry, "Проверь слабый звон"),
                    DeliverJobItem(JobPlace.Bakehouse, "Предупреди печь о тихом сигнале")),
                new("Ответ часовни", 6, FordItem.SilverDust,
                    SupplyJobItem(JobPlace.Belfry, FordItem.Oil, "Заправь сигнальную лампу"),
                    LightJobTorch(JobPlace.Shrine, "Повтори огонь у часовни"),
                    DeliverJobItem(JobPlace.NorthBridge, "Осмотри огонь с северного поста")),
                new("Перекличка дворов", 7, FordItem.Glass,
                    CollectJobItem(JobPlace.OilYard, "Возьми метку масляного двора"),
                    CollectJobItem(JobPlace.EastBakehouse, "Возьми метку восточной печи"),
                    CollectJobItem(JobPlace.Carpentry, "Возьми метку плотников"),
                    DeliverJobItem(JobPlace.Belfry, "Перенеси три метки в книгу")),
                new("След на меди", 5, FordItem.Copper,
                    CollectJobItem(JobPlace.Watermill, "Возьми точильный порошок"),
                    InspectJobSite(JobPlace.Belfry, "Осмотри трещину под ободком"),
                    DeliverJobItem(JobPlace.WestCarpentry, "Передай оттиск для оправы"))
            },
            new VillageOrder[] // Плотник
            {
                new("Тихий настил", 6, FordItem.Resin,
                    CollectJobItem(JobPlace.Carpentry, "Забери два сухих клина"),
                    InspectJobSite(JobPlace.NorthBridge, "Найди скрип у подхода"),
                    DeliverJobItem(JobPlace.Belfry, "Назови дозору безопасный подход")),
                new("Ворот колодца", 4, FordItem.Copper,
                    CollectJobItem(JobPlace.WestCarpentry, "Возьми берёзовую втулку"),
                    InspectJobSite(JobPlace.Well, "Проверь люфт ворота"),
                    DeliverJobItem(JobPlace.OilYard, "Отдай старую втулку на смазку")),
                new("Лодочный шпангоут", 6, FordItem.Cloth,
                    CollectJobItem(JobPlace.WestCarpentry, "Возьми рейку для лодки"),
                    InspectJobSite(JobPlace.Ferry, "Подгони изгиб рейки"),
                    DeliverJobItem(JobPlace.Ford, "Отметь место посадки")),
                new("Стойка для мешков", 5, FordItem.Flour,
                    CollectJobItem(JobPlace.Granary, "Сними размер амбарной стойки"),
                    InspectJobSite(JobPlace.Carpentry, "Сверь стойку по шаблону"),
                    RushJobItem(JobPlace.Watermill, "Отнеси распорку до высыхания клея")),
                new("Подставка для печи", 5, FordItem.Bread,
                    CollectJobItem(JobPlace.WestOil, "Забери смоляную прокладку"),
                    InspectJobSite(JobPlace.EastBakehouse, "Сверь ножки подставки"),
                    DeliverJobItem(JobPlace.Bakehouse, "Оставь второй комплект у печи")),
                new("Фонарь с новым крюком", 5, FordItem.Glass,
                    CollectJobItem(JobPlace.Carpentry, "Возьми выструганный крюк"),
                    SupplyJobItem(JobPlace.OilYard, FordItem.Oil, "Добавь склянку в комплект"),
                    LightJobTorch(JobPlace.Ferry, "Испытай подвес над водой")),
                new("Навес над травами", 6, FordItem.Bandage,
                    CollectJobItem(JobPlace.HerbClearing, "Сними размеры навеса"),
                    InspectJobSite(JobPlace.WestCarpentry, "Подгони рейки по мерке"),
                    DeliverJobItem(JobPlace.HerbHouse, "Отнеси комплект к грядке")),
                new("Шаблон двух берегов", 7, FordItem.SilverDust,
                    CollectJobItem(JobPlace.NorthBridge, "Сними северную мерку"),
                    InspectJobSite(JobPlace.Ford, "Сними мерку каменного брода"),
                    InspectJobSite(JobPlace.Ferry, "Сверь глубину у причала"),
                    DeliverJobItem(JobPlace.Carpentry, "Перенеси три мерки на шаблон"))
            }
        };
    }
}
