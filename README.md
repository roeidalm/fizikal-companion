# Fizikal Companion

[בדיקות](https://github.com/roeidalm/fizikal-companion/actions/workflows/check.yml) ·
[גרסאות וקונטיינר](https://github.com/roeidalm/fizikal-companion/releases)

העברה של המערכת המלאה מ־[Arbox Companion](https://github.com/roeidalm/arbox-companion)
לפרויקט עצמאי עבור Fizikal, עם Holmes Place וקאנטרי העלייה.

**השרת, הממשק ואינטגרציית Home Assistant הועברו מהמקור, יחד עם בדיקותיהם.
כרגע ספק האימונים מדומה בלבד. אין התחברות או הרשמה מול חשבון אמיתי.**

## הפעלה

נדרשת Python 3.15, או Docker/Podman להרצה בקונטיינר.

```sh
python3.15 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
.venv/bin/python scripts/run_demo.py
```

פתחו [localhost:8188](http://127.0.0.1:8188) ובחרו ״פתיחת סביבת ההדגמה״.
מפתח הגישה נמסר פעם אחת בהגדרה ונשמר בדפדפן. הנתונים נשמרים ב־
`.local/parity-data`, מחוץ ל־Git. אין צורך בטלפון או בסיסמה.

```sh
docker compose -f deploy/docker-compose.yml up --build -d
```

## היכולות שהועברו

- לו״ז, סינון, כמה מועדונים וכמה מנויים, בחירת מנוי והרשאות נפרדות.
- הרשמה, ביטול עם אישור לתנאי ביטול מאוחר, המתנה ותזמון פתיחת ההרשמה.
- כללים חוזרים, חופשות, דילוגים, בדיקות מקדימות, מכסות, התאמות ושינויים.
- יומן מלא, נוכחות, דירוגי שיעור ומורה, תרגילים, הערות והיסטוריית פעולות.
- מנגנוני Telegram, Discord ו־Home Assistant, תגובות, תזכורות וניטור תקינות.
- ייצוא ICS, הגדרות Google Calendar ותהליך OAuth וסנכרון האירועים מהמקור.
- פאנלים, חיישנים, לוח שנה ושירותי Home Assistant עם הרשאות צפייה ופעולה.
- קונטיינר נעול תלויות, בדיקות רגרסיה, מפת מקור וסריקת קבצי הפרסום.

התראות ולוח Google אינם מחוברים לחשבונות בהרצה המקומית. הבדיקות משתמשות
בשרתים מדומים; לא נשלחו הודעות ולא נכתבו אירועים לשירותים חיצוניים.

בחירת מקומות וכרטיסים מרובים נמצאת בשכבת חוזי Fizikal שנחקרה. הממשק
המלא שומר כרגע על זרימות Arbox; תוספות Fizikal אלו אינן חיבור חי מאומת.
מדיניות ההדגמה מומצאת ואינה תנאי המועדונים.

## בדיקות ומיפוי

```sh
.venv/bin/python -m pytest -q
npm test
.venv/bin/python scripts/check_port.py
.venv/bin/python scripts/sync_ha_frontend.py --check
.venv/bin/python scripts/audit_publication.py --no-history
```

[מפת השוויון והגבולות](docs/feature-parity-he.md) ·
[הפעלה ו־Home Assistant](docs/running-he.md) ·
[גיבוי מוצפן ומעבר מחשב או קונטיינר](docs/state-transfer-he.md) ·
[בדיקות הממשק](docs/ui-validation-he.md) ·
[פרטיות ופרסום](docs/publication-review-he.md) ·
[מקור ורישיונות](THIRD_PARTY_NOTICES.md)

## החיבור האמיתי

האפליקציה המותקנת משתמשת ב־Fizikal. הכתובת שנמצאה ב־Dart snapshot היא
`https://api.fizikal.co.il/app/v1`. שכבת החוזים והראיות נמצאת ב־
`holmes_companion/` וב־`research/`. לקוח שרת עצמאי נחסם ב־Cloudflare;
טרם אומתו תהליך הזדהות נתמך, תשובות חשבון, הרשמה או ביטול.
מצב `FIZIKAL_MODE=live` מסרב לפעול עד השלמת הדרישות.

[ממצאי המחקר](docs/investigation-he.md) ·
[אימות, reCAPTCHA וגישה נתמכת](docs/supported-server-connection-he.md) ·
[מיפוי קריאות המידע](docs/data-api-findings-he.md) ·
[נוסח בירור לספק](docs/vendor-integration-request-he.md)

הפרסום נעשה מעותק נקי של הקבצים הנבדקים בלבד, עם היסטוריה חדשה
ללא פרטי המחבר המקומיים וללא נתוני הריצה.
[הרצת קונטיינר ותהליך שחרור גרסאות](deploy/README.md).
