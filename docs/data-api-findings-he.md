# מיפוי לו״ז, מנויים והרשמה ושכבת החיבור

נבדקה גרסה `70.0.12133` של האפליקציה המותקנת, ב־11 בדצמבר 2026.
נוספה שכבת חיבור ב־`holmes_companion/`, על סמך הקוד שבאפליקציה.
המיפוי נעשה בפענוח סטטי של Dart; אין בו תצפית על בקשות חשבון לאחר כניסה.
לא נדרשו טלפון או SMS, ולא בוצעה הרשמה אמיתית.

## הקריאות שנמצאו

כתובת הבסיס: `https://api.fizikal.co.il/app/v1`.
כל הקריאות בטבלה משויכות בשכבת החיבור ל־session של החשבון הנוכחי.
זו מדיניות הלקוח שלנו; הרשאות השרת טרם נבדקו.

| פעולה | HTTP ונתיב | פרמטרים שנמצאו | סוג פעולה |
| --- | --- | --- | --- |
| לו״ז יומי | `GET /classes/schedule/viewwithreplacements` | query: `date` | קריאה |
| שיעורים קרובים | `GET /classes/upcoming/search` | query: `pageNum`, `pageSize`, `sortDirection=ASC`, `includeGroups`, `onlyTotalCount` | קריאה |
| מועדפים | `GET /classes/favorites/view` | ללא query שנמצא בפונקציה | קריאה |
| אפשרויות סינון | `GET /classes/schedule/filter` | ללא query שנמצא בפונקציה | קריאה |
| פרטי שיעור | `GET /classes/details` | query: `id`, `date` | קריאה |
| מנויים/רכישות | `GET /purchases/search` | ללא query שנמצא בפונקציה | קריאה |
| בחירת מקום | `GET /classes/registration/seatsform` | query: `classId`, `classDate` | קריאה |
| אפשרויות כרטיסייה | `GET /classes/registration/multiticketsform` | query: `classId`, `classDate` | קריאה |
| הרשמה | `GET /classes/registration/add` | query: `contractId`, `purchaseId`, `classId`, `classDate`, ו־`seatId` אופציונלי | שינוי הרשמה |
| ביטול הרשמה | `POST /classes/registration/remove` | map: `id` כמחרוזת של מזהה הרישום | שינוי הרשמה |
| הצטרפות להמתנה | `GET /classes/waitinglist/add` | query: `classId`, `classDate` | שינוי הרשמה |
| הסרה מהמתנה | `POST /classes/waitinglist/remove` | map: `classId` כמחרוזת, `classDate` | שינוי הרשמה |
| הרשמה למספר כניסות | `POST /classes/registration/multiticketadd` | map: `contractId`, `purchaseId`, `classId`, `classDate`, `entriesAmount` | שינוי הרשמה |

ההרשמה וההמתנה הן פעולות שמשנות נתונים למרות שימוש ב־`GET`.
`filterScheduleClasses` בקוד האפליקציה מבצע גם סינון מקומי; שם הפונקציה
לבדו אינו ראיה לקריאת HTTP נוספת.

ה־providers מוסרים maps ל־Dio, וב־interceptor של Dio נמצאה ברירת מחדל
`application/json`. שכבת החיבור מכינה JSON עבור POST. זהו **קידוד מוסק**;
לכידת בקשה אמיתית או תיעוד ספק עדיין נדרשים לאימות סוג התוכן והייצוג ברשת.

## זהויות ושדות חשובים

`ClassModel` מכיל גם `id` וגם `dateRequest`, והפעולות על שיעור שולחות
מזהה ותאריך. לכן `OccurrenceRef` כולל את שניהם. אין שימוש ב־`date`
לתצוגה כתחליף אוטומטי ל־`dateRequest`, ואין המרת timezone או חיתוך תאריך.
פורמט `date` של שאילתת הלו״ז היומי נשאר פרמטר מפורש עד אימות חי.

למנוי יש שני מזהים: `contractId` ו־`purchaseId`. `MembershipRef` שומר
את שניהם, כך ששתי רכישות תחת אותו חוזה נשארות נפרדות. הפניה זו אינה
קביעה שמנוי מסוים זכאי לשיעור; הטופס והשרת הם מקור הזכאות שצריך לאמת.
יש לתחום זהויות ומטמונים לפי חשבון והקשר סניף בשרת העתידי.

ביטול משתמש ב־`registrationId`, ולא ב־`classId`. נבדקה זרימת ערך מהשדה
`registrationId` ב־`ClassModel`, דרך שדה `0xb7`, לקריאת `removeRegistration`
מכפתור פרטי השיעור, ומשם ל־map עם המפתח `id`.

| תשובה/מודל | מבנה שנקרא בקוד האפליקציה | טיפול בשכבת החיבור |
| --- | --- | --- |
| לו״ז | `data.list`, `data.noResultsText` | `Page[ClassOccurrence]` |
| שיעורים קרובים | `data.list`, `totalCount`, `title`, `noResultsText` | עמוד יחיד או count מפורש; אין pagination אוטומטי |
| מנויים | `data.list`, `data.NoResultsText` | `Page[Membership]`; נשמרת האות הגדולה במקור |
| פרטי שיעור | `data.class`, `description`, `duration`, `requiredEquipments`, `participants`, `serverDateTime` | `ClassDetails` |
| מקומות | `data.seatsList`, `imageUrl`, `image`; לכל מקום `id`, `name`, `isAvailable` | `SeatsForm` |
| כרטיסיות | `list`/`List`, `noResultText`/`NoResultText`; `contractId`, `purchaseId`, `entries`, `leftEntries` עם חלופות אות גדולה | `TicketOptions`; אפס נשמר |
| תשובת פעולה | `success`, ולפי הפעולה גם `data.class`/`Class`, `actionStatus`/`ActionStatus`, `registrationId`/`RegistrationId`, הודעה | `MutationResult`; אישור תגובה אינו קביעה שהרישום מאושר |

נשמרים קודים לא מוכרים של `customerStatusId`, `statusId`, `actionStatus`
ו־`action`. השדות `registrationStart`, `serverDateTime`, יתרות ותוקף מנוי
אינם מתורגמים לכללי פתיחה או מכסה. `None` שונה מאפס; רשימה חסרה אינה
נחשבת לרשימה ריקה. `upcoming` אינו מסנן מאומת של הרשמות מאושרות.

## מה מוכן בקוד

- `client.py`: קריאות החשבון, transport עם אימות TLS רגיל, ללא redirects או retry,
  עצירה אחרי חסימת Cloudflare, ופעולות כתיבה כבויות כברירת מחדל.
- `requests.py`: תכנון בקשות ללא credentials, קידוד query, הפרדת משמעות
  הפעולה ממתודת HTTP, ובניית הרשמה/ביטול/המתנה/ריבוי כניסות.
- `models.py`: המודלים לעיל, תוך שמירת שדות שלא ניתן לפרש עדיין.
- `errors.py`: שגיאות מסוננות. timeout או תגובה לא ודאית אחרי כתיבה מעלים
  `MutationOutcomeUnknown`; על הצרכן לבצע reconciliation לפני ניסיון נוסף.
  בדיקת המצב החי עצמה עדיין אינה ממומשת.

תכנון מקומי בלבד, עם מזהים ותאריך מומצאים לצורך הדוגמה:

```python
from holmes_companion import MembershipRef, OccurrenceRef, registration_plan

plan = registration_plan(
    OccurrenceRef(701, "2030-03-29T08:15:00+03:00"),
    MembershipRef(201, 301),
    seat_id=41,
)
assert plan.endpoint.method == "GET"
assert plan.endpoint.effect.value == "mutation"
# הבנייה אינה שולחת את הבקשה ואינה דורשת טוקן.
```

`execute_mutation(plan)` חסום ב־`WritesDisabled` כברירת מחדל. הדגל
`allow_unverified_writes=True` קיים לפיתוח ובדיקות מוזרקות, וצריך להיות
boolean מפורש. הוא אינו מאמת את החוזה או פותר את גישת השרת. אין במימוש
יצירת DeviceId, השגת App Check, התחברות, רענון session או שמירת credentials.

## בדיקות וראיות

הבדיקות משתמשות ב־[תשובות סינתטיות מסומנות](../tests/fixtures/synthetic_data_api.json)
ששמות השדות בהן מבוססים על המודלים שפוענחו. הן בודקות זהויות חוזרות
בתאריכים שונים, רכישות שונות לאותו חוזה, אפס מול חסר, אותיות גדולות,
query עם offset, חסימת GET שמשנה נתונים, תגובה לא ודאית ועצירת בקשות.
אלו בדיקות יחידה, ולא fixtures שנתפסו משרת או בדיקות אינטגרציה.
כל 42 הבדיקות עברו, כולל הרצה עם רשת חסומה ברמת macOS sandbox.

הפענוח משוחזר באמצעות:

```sh
python3 scripts/inspect_data_api.py --dae /path/to/dae --output research/data-api-contracts.json
python3 -m unittest discover -s tests -v
```

הסורק מריץ DAE עם רשת וכתיבה לקבצים אסורות, מאמת שהקובץ והכלי לא השתנו,
ושומר רק עובדות נבחרות. [הדוח המובנה](../research/data-api-contracts.json)
כולל 13 קריאות, שבעה מודלים, כתובות פונקציות, סוגי פרמטרים ומגבלות.

ראיית REA: `ev_655376c5f001387e370da97e180f7bc604d9323fb87fbd01bb434c85fa927679`.
[אינדקס הראיה](../research/data-api-evidence.json) שומר מזהה, hashes ומגבלות.
הרצת הסורק הסתיימה ב־0 וכל 12,087 בתי הפלט נשמרו; לא דווח קיטוע.
ארבעת הקבצים שנבחרו לתצפית נמצאו ללא שינוי. REA תיעד את **הרצת הסורק**,
ולא קריאות חשבון של האפליקציה. התצפית אינה מעקב מלא אחר syscalls או רשת.
DAE `0.1.17` הוא מפענח משלים; קריאות עקיפות עדיין אינן פתורות.

SHA-256 של קובץ האפליקציה:
`1ae941d0820cca925a8ea10c57def682b921721afe638fc57a2b904ea23e96fe`.
החבילה המלאה נשמרה מקומית ב־`.local/data-api/rea-data-api-evidence.json`,
מחוץ ל־Git. שאלת חוזה ההרשמה ב־REA נשארה בחקירה, revision 2.

## מה נשאר פתוח

| שאלה | מצב |
| --- | --- |
| נתיבים, פרמטרים ושמות שדות באפליקציה | מופו סטטית בהיקף המתואר |
| שכבת חיבור בריפו החדש | מומשה ונבדקה מקומית |
| תגובות חשבון אמיתיות, פורמט זמן וקודי סטטוס | לא אומתו ללא session |
| פתיחת הרשמה, זכאות, מכסות וקידום מהמתנה | לא אומתו; אין כללים מנוחשים |
| קידוד POST, תוצאה/idempotency לאחר timeout | מיפוי חלקי; דורש חוזה או בדיקת ספק |
| חיבור שרת נתמך והרשאותיו | עדיין דורש מסלול ספק כפי שמתואר ב־[מסמך החיבור](supported-server-connection-he.md) |
