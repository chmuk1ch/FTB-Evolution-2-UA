# Сайт Evolution 2 UA

[Публічна сторінка](https://chmuk1ch.github.io/FTB-Evolution-2-UA/) · [Форма для гравців](https://github.com/chmuk1ch/FTB-Evolution-2-UA/issues/new?template=bug_report.yml) · [Запуски збірки](https://github.com/chmuk1ch/FTB-Evolution-2-UA/actions/workflows/pages.yml)

## Локальна перевірка

Запускай з кореня репозиторію. Потрібен Python 3.11 або новіший. Залежності збірки входять до стандартної бібліотеки.

```sh
python -m unittest discover -s site -v
python site/build.py --verify-download
python -m http.server --bind 127.0.0.1 --directory site/_site 8000
```

Відкрий <http://127.0.0.1:8000/>. Перевірки на тестових даних працюють без мережі. Для збірки потрібен доступ до GitHub. Прапорець `--verify-download` додатково перевіряє розмір і SHA-256 файла за публічним посиланням. JAR відвідувач отримує безпосередньо з GitHub Releases.

## Як сайт вибирає версію

Сайт читає GitHub Releases під час збірки. Джерелами даних є тег `vX.Y.Z`, назва випуску, перший абзац або розділ «Сумісність», SHA-256 в описі та метадані завантаженого файла. Вказуй у вступі точні версії Evolution 2 UA, FTB Evolution 2, Minecraft Java Edition і NeoForge. Посилання на інші версії розміщуй нижче, окремим абзацом. Для коротких новин підходить розділ «Що змінилося» з маркованим списком. Сайт екранує текст і показує до трьох пунктів.

Пріоритет має стабільний випуск Latest з одним готовим `evolution2-ua-X.Y.Z.jar`. Якщо дані суперечливі або файл ще завантажується, сайт бере попередній придатний випуск разом з його сумісністю. Позначки `[!WARNING]` і `[!CAUTION]` в описі вимикають пряме завантаження цієї версії. Якщо перевірити жоден випуск не вдалося або файл не пройшов перевірку, публікація зупиняється. Попередня сторінка залишається доступною.

## Публікація

[Workflow Pages](../.github/workflows/pages.yml) збирає сторінку з `main` після змін сайту й публікації або редагування випуску. Подія з тега запитує окремий запуск з `main`, як вимагає оточення `github-pages`. Звичайна публікація власником через GitHub чи CLI запускає оновлення автоматично.

Якщо новий процес колись створюватиме випуски через `GITHUB_TOKEN`, GitHub може [не запустити інший workflow від події release](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow). Наприкінці такого процесу можна викликати `gh workflow run pages.yml --ref main --repo chmuk1ch/FTB-Evolution-2-UA` з правом `actions: write`. Резервна перевірка кожні чотири години підхопить зміни, зокрема пізніше доданий JAR. За незмінного вмісту вона пропустить розгортання. Ручний запуск доступний у вкладці Actions.

Для [підтвердження Google Search Console](https://support.google.com/webmasters/answer/9008080?hl=uk) додай ресурс із префіксом URL сайту. Обери HTML-тег. У Settings → Secrets and variables → Actions → Variables додай змінну репозиторію `GOOGLE_SITE_VERIFICATION` зі значенням атрибута `content`. Запусти Pages з `main` і натисни «Підтвердити». Залиш змінну для наступних перевірок. Додай [sitemap.xml](https://chmuk1ch.github.io/FTB-Evolution-2-UA/sitemap.xml). Правила robots.txt діють у [корені домену](https://developers.google.com/search/docs/crawling-indexing/robots/create-robots-txt). Проєкт Pages займає лише підкаталог.

## Ресурси

Банер і зображення для соцмереж походять із [docs/assets](../docs/assets/). Якщо зміниш банер, онови також його мобільну копію `assets/banner-720.webp` розміром 720 × 405. Галерея показує шість знімків гри від автора проєкту. Початковий масштаб зосереджує увагу на перекладі. Кнопка в переглядачі відкриває весь кадр.

Шрифт [Rubik](https://github.com/googlefonts/rubik) збережений локально за [SIL OFL](assets/fonts/OFL.txt). Піктограми [Octicons](https://github.com/primer/octicons) поширюються за [MIT](assets/octicons-license.txt).
