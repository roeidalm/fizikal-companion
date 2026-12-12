# הרצת המערכת המלאה

מהשורש, Python 3.15:

```sh
python3.15 -m venv .venv
.venv/bin/python -m pip install --require-hashes -r requirements-dev.lock
.venv/bin/python scripts/run_demo.py
```

הכתובת היא http://127.0.0.1:8188. בהרצה הראשונה בוחרים ״פתיחת סביבת ההדגמה״.
המפתח מוצג דרך תשובת ההגדרה ונשמר בדפדפן; הוא אינו נחשף ב־health.
בדפדפן נוסף מזינים את המפתח המקומי ממסך ההגדרות או מקובץ ההגדרות הפרטי.
אין לשלוח את הקובץ או המפתח לצ׳אט או להוסיף אותם ל־Git.

`PORT` משנה את הפורט. `DATA_DIR` משנה את תיקיית המידע; ברירת המחדל של
סקריפט ההרצה היא `.local/parity-data`. תיקייה זו מכילה מסד נתונים, מפתח
API והגדרות פרטיות ואינה מיועדת לפרסום. אין להשתמש בנתוני הריצה של Arbox.

```sh
docker compose -f deploy/docker-compose.yml up --build -d
```

הקונטיינר פועל כמשתמש ללא הרשאות מנהל, עם מערכת קבצים לקריאה בלבד ונפח
כתיבה ל־`/data`. הבנייה מתבצעת משורש הפרויקט עם `fizikal-server/Dockerfile`.

## Home Assistant

מעתיקים את `custom_components/fizikal_companion` לתיקיית `custom_components`
של HA, מפעילים מחדש ומוסיפים Fizikal Companion דרך האינטגרציות.
מזינים את כתובת השרת הנגישה מ־HA ואת מפתח ה־API המקומי. בתוך רשת Compose
ברירת המחדל היא `http://fizikal-server:8000`; בשרת HA אחר משתמשים בכתובת
המחשב וברשת מתאימה. כתובת localhost מתוך HA אינה כתובת המחשב החיצוני.

אפשרויות האינטגרציה קובעות משתמשי צפייה ופעולה. המפתח נשמר בצד HA;
הפאנל משתמש ב־WebSocket מאומת ובנתיבים מוגדרים. דוגמאות relay והתראות
נמצאות ב־`dashboard/`. אין צורך להגדיר אותן כדי לבדוק את הממשק.

## אימות

```sh
.venv/bin/python -m pytest -q
npm test
.venv/bin/python scripts/check_port.py
.venv/bin/python scripts/sync_ha_frontend.py --check
.venv/bin/python scripts/audit_publication.py --no-history
```

בדיקות HA המלאות רצות במכולת HA הנעולה ב־CI. יש להריץ אותן עם ממשק רשת
מקומי תקין; רשת פנימית ללא גישה החוצה מתאימה. `--network none` אינו מספק
ממשק multicast שנדרש ל־HA בעת יצירת לקוח ה־HTTP שלו.

מצב `FIZIKAL_MODE=live` נכשל במפורש: ההזדהות וחוזה התשובות טרם אומתו.
אל תחברו ערוצי הודעות או חשבון Google במהלך הדגמה בלי כוונה לשלוח אליהם.

למעבר לקונטיינר או מחשב אחר, ראו [גיבוי ושחזור מוצפנים](state-transfer-he.md).
השרת מחזיק נעילה בלעדית על DATA_DIR; יש לעצור אותו לפני ייצוא.
