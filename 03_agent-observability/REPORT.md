# דוח: ניטור סוכן השירות

שם: רבקה רוטנברג

## 1. מה ראיתי ב־Langfuse (שלב 2)

קישורים ציבוריים לשני traces. בתוך ה־trace: התפריט ⋯ ← Make Public ← Copy share link.

- קישור ל־trace עם קריאה לכלי: https://cloud.langfuse.com/project/cmx4hxgjs02h5ad0eotnus1iz/traces/37a9da2e477f314c5115fcd1b59eb125
- קישור ל־trace עם שגיאה בכלי: https://cloud.langfuse.com/project/cmx4hxgjs02h5ad0eotnus1iz/traces/7a2589c78f8e29fe22f03449e8b50d81

צילום מסך של session אחד עם יותר מתור אחד: ראי screenshots/session.png

| שאלה | תשובה |
|---|---|
| כמה observations יש ב־trace של שאלה על מחיר? מאילו סוגים? | 4 observations: agent (הגג), 2 × generation (קריאות למודל), ו־1 × tool (get_price) |
| מה היה הצעד הארוך ביותר ב־trace הזה, וכמה זמן לקח? | הקריאה השנייה למודל (generation), ~200ms — ה-LLM מעבד את תוצאת הכלי ומנסח תשובה |
| מצאי trace עם שגיאה בכלי. מה המודל עשה אחריה? | בtrace 86a5d0a1: open_ticket נכשל עם "503 Service Unavailable". המודל ניסה שוב — קרא ל-open_ticket פעם נוספת (הטעות הקלאסית של הסוכן המדומה) וכפי שרואים ב-steps, בפעם השנייה הצליח ופתח פנייה. |

## 2. השיחות במסד (שלב 3)

שאילתת SQL אחת שכתבת, והתוצאה שלה:

```sql
select s.name as tool, count(*) as calls, round(avg(s.duration_ms),1) as avg_ms
from steps s
where s.kind = 'tool'
group by s.name
order by calls desc;
```

תוצאה (מה-DB שנוצר ב-simulate --n 10):

| tool | calls | avg_ms |
|------|-------|--------|
| search_docs | 11 | 25.6 |
| get_price | 4 | 10.0 |
| open_ticket | 3 | 64.2 |

`open_ticket` לוקח הכי הרבה זמן בממוצע (כולל timeout של 2.5s כשנכשל), ו-`search_docs` הוא הנפוץ ביותר.

## 3. תמונת מצב (שלב 4)

מתוך `runs/demo.html` (471 שיחות, 14 ימים):

| מדד | ערך |
|---|---|
| שיחות / תורות | 471 / 753 |
| זמן תגובה p50 / p95 | ~2.1s / ~5.9s |
| עלות ממוצעת לשיחה | $0.0119 |
| שיעור שגיאות בכלים | 8.5% |
| תורות עם לולאה | 0.8% |
| אגודל למעלה | 87.0% |

- **מה קרה ביום שבו p95 קפץ?** לפני 4 ימים היה outage של מערכת ה-CRM: `open_ticket` החזיר 503 שוב ושוב. p95 הזמן קפץ כי המודל ניסה שוב ושוב, וכל קריאה כללה timeout של 2.5s. זיהיתי את זה לפי שיעור שגיאות הכלים שזינק (>60% בימים ההם) ולפי top_errors שהראה `open_ticket: 503 Service Unavailable (CRM)` כשגיאה הנפוצה ביותר.

- **מה השתנה בין v1.2 ל-v1.3?** ב-v1.3 `SEARCH_FULL_DOCS` עלה מ-False ל-True ו-`SEARCH_TOP_K` עלה מ-3 ל-5. כתוצאה: `search_docs` מחזיר מסמכים שלמים (ולא רק קטעים), מה שמייקר כל קריאה למודל שמגיעה אחרי חיפוש. בנתונים: עלות ממוצעת לתור ב-v1.3 היא $0.0088, +32% לעומת v1.2 ($0.0067). האיכות (אגודל למעלה) השתפרה מעט.

## 4. השלב האיטי והשלב היקר (שלב 5)

| | לפני | אחרי |
|---|---|---|
| השינוי | SEARCH_FULL_DOCS=True, PARALLEL_SLOT_LOOKUP=False | SEARCH_FULL_DOCS=False, PARALLEL_SLOT_LOOKUP=True |
| עלות ממוצעת לשיחה | $0.0119 | $0.0105 |
| check_service_slots p95 | 475ms | 280ms |
| search_docs avg input tokens | 2,876 | 1,774 |
| אגודל למעלה / תשובות עם מקור | 76.2% / 84.1% | 76.2% / 84.1% |
| תורות עם לולאה | 0.0% | 0.0% |

- **השלב האיטי ביותר: `check_service_slots`** — בגלל `PARALLEL_SLOT_LOOKUP=False`, הסוכן שואל את שלושת הסניפים ברצף; הזמן הכולל הוא סכום שלושת ה-latencies (כל אחד עד 1.5s, ולפעמים עד 4.5s). עם `PARALLEL_SLOT_LOOKUP=True` ממתינים רק לאיטי שבסניפים — ה-p95 ירד מ-475ms ל-280ms.

- **השלב היקר ביותר: קריאת המודל שאחרי `search_docs`** — העלות כולה נמצאת בקריאות למודל (הכלי עצמו לא עולה כסף), אבל `search_docs` עם `SEARCH_FULL_DOCS=True` ממלא את ה-context בעמודים שלמים. הקריאה למודל שאחריה מקבלת בממוצע 2,876 טוקני קלט — יותר מפי 2 מהקריאה הראשונה (1,172 טוקנים). עם `SEARCH_FULL_DOCS=False` מחזירים רק את הקטעים הרלוונטיים: הממוצע ירד ל-1,774 טוקנים, וה-עלות הכוללת ירדה ב-12%.

- **כיצד בדקתי שהאיכות לא נפגעה:** אגודל למעלה נשאר 76.2% ו-"תשובות עם מקור" נשאר 84.1% — זהה בדיוק לפני ואחרי. ה-seed זהה (--seed 1), אז אלו אותם לקוחות ואותן שאלות. ירידה באיכות הייתה מתבטאת בירידה באגודל למעלה.
