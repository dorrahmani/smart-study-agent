// docs/demo/scenes.js: every word that appears in the English-caption demo video (scenes.he.js = the Hebrew one). Invented data only (no real people, courses,
// places or numbers). render.py scans this file with scripts/release_scan.py before it records anything.
// Times are seconds from the start of the scene. `me` = the user (right side), `bot` = the assistant (left side).
window.DEMO = {
  title: ['Your personal assistant, ', 'in WhatsApp'],
  brand: 'personal assistant',
  brandPoster: 'open source',
  subtitle: 'Calendar, reminders that chase you, tasks and studies. Self-hosted. Nothing goes out without your ✅.',
  badge: 'Demo · invented data',
  outro: {
    title: 'Self-hosted · Gemini-only · ✅ before anything goes out',
    lines: ['Runs on your own server, on your own number', 'Instant answers from your data cost $0',
            '600+ safety tests gate every deploy'],
    url: 'smart-study-agent · open source on GitHub',
  },
  scenes: [
    {
      tag: 'Ask in plain Hebrew',
      caption: '"What are my deadlines?" is answered straight from your data: no model call, under a second, $0.',
      msgs: [
        { at: 0.4, who: 'me', text: 'מה ההגשות שלי?' },
        { at: 1.6, who: 'bot', typing: 0.7, text: '📝 *ההגשות הקרובות:*\n1. מבוא לתכנות — תרגיל 3 · יום ה׳ 23:59\n2. סטטיסטיקה — בוחן 2 · יום א׳ 10:00\n3. כלכלה — עבודה מסכמת · 12/12\n\n✅ תרגיל 2 בתכנות כבר הוגש.' },
      ],
    },
    {
      tag: 'Deadlines come to you',
      caption: 'A new assignment in Moodle or email lands in your calendar, and the reminders escalate until you submit.',
      msgs: [
        { at: 0.3, who: 'bot', text: '📌 *מטלה חדשה במודל:* סטטיסטיקה — תרגיל 4\nהגשה: 10/12 23:59\n📅 הוספתי ליומן.' },
        { at: 2.3, who: 'bot', stamp: 'בעוד 3 ימים', text: '🗓️ תרגיל 4 בסטטיסטיקה — הגשה ביום ד׳. עוד לא הוגש.' },
        { at: 3.9, who: 'bot', stamp: 'מחר', text: '⏰ מחר 23:59 — תרגיל 4 בסטטיסטיקה.' },
        { at: 5.5, who: 'bot', stamp: 'בעוד 6 שעות', text: '🚨 *היום ב-23:59:* תרגיל 4 — עוד לא הוגש.', buttons: ['✅ הגשתי', '⏰ עוד שעה'] },
      ],
    },
    {
      tag: 'Understands "that"',
      caption: '"Add that to my tasks" is resolved from the conversation. It never asks you to rephrase.',
      msgs: [
        { at: 0.3, who: 'me', text: 'מחר ב-14:00 יש לי פגישה עם המנחה, צריך להכין שקפים' },
        { at: 1.6, who: 'bot', typing: 0.6, text: '📅 פגישה עם המנחה — מחר 14:00\nלהוסיף ליומן?', buttons: ['✅ הוסף', '❌ לא'], tap: 0, tapAt: 3.0 },
        { at: 3.6, who: 'bot', text: '✅ נוסף ליומן.' },
        { at: 4.6, who: 'me', text: 'ותוסיף את זה למשימות' },
        { at: 5.7, who: 'bot', typing: 0.6, text: '✅ נוסף למשימות: *להכין שקפים לפגישה עם המנחה* — עד מחר 14:00' },
      ],
    },
    {
      tag: 'Plans around your trips',
      caption: 'A trip in your calendar? One plan: what to finish before you go, what you will miss, and quiet while away.',
      msgs: [
        { at: 0.3, who: 'me', text: 'אני טס לחופשה ב-15/12 לשבוע' },
        { at: 1.5, who: 'bot', typing: 0.8, text: '🧳 *תוכנית לפני הטיסה:*\n• עד 14/12 — להגיש תרגיל 4 בסטטיסטיקה\n• 16/12 — שיעור בכלכלה: אבקש לך את ההקלטה\n• 18/12 — בוחן 3 נפתח: יחכה לך עד שתחזור\n\n🌴 בזמן החופשה אני שקט על לימודים.' },
      ],
    },
    {
      tag: '✅ before anything goes out',
      caption: 'Messages to people, calendar changes, sign-ups: you see the exact text first. Only the button approves.',
      msgs: [
        { at: 0.3, who: 'me', text: 'תכתוב לנועה שאני מאחר ב-10 דקות' },
        { at: 1.5, who: 'bot', typing: 0.6, text: 'זה מה שיישלח לנועה:\n"היי נועה, אני מאחר בכ-10 דקות 🙏"', buttons: ['✅ שלח', '✏️ ערוך', '❌ לא'], tap: 0, tapAt: 3.6 },
        { at: 4.2, who: 'bot', text: '📤 נשלח.' },
      ],
    },
    {
      tag: 'Finds what you saw, with the source',
      caption: 'One local search over your chats, files, notes and lectures: cited, free, and nothing leaves your server.',
      msgs: [
        { at: 0.3, who: 'me', text: 'איפה ראיתי את מספר ההזמנה של הצימר?' },
        { at: 1.4, who: 'bot', typing: 0.5, text: '🔎 *מצאתי אצלי:*\nמספר הזמנה *EX-4821*\nצימר לדוגמה, מ-26/12 עד 28/12\n\nמקור: הקובץ ששלחת ב-10/11' },
      ],
    },
  ],
};
