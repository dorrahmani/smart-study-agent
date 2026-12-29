[עברית](SIMPLE_GUIDE.he.md)

# The simple guide: what is here and how to run it

There are three parts. You can take just one and add the others later.

| Part | What it does | What you need |
|---|---|---|
| **1. The WhatsApp assistant** | Calendar, reminders, tasks, questions | A server, a Gemini key, a separate number for the bot |
| **2. The study system** | Finds recordings and assignments, summarizes lectures, reminds you of deadlines | Part 1, and your university login |
| **3. The study website** | All summaries and assignments as tidy pages, one per course | Summaries: from part 2, or ones you wrote |

The easiest way: open the folder in [Claude Code](https://claude.com/claude-code), say **"I want to set this up"**, and
it walks you through it.

## 1. WhatsApp: choose how to connect

The bot needs **its own number**; you write to it from your normal one. There are two ways to connect that number, and
the rest of the system is the same with both:

| | Built-in bridge | Green API |
|---|---|---|
| In plain words | Your server connects to WhatsApp, like WhatsApp Web | An outside service connects for you |
| Cost | Free | Paid, with a limited trial tier |
| Groups | Yes, only when you tag it | Yes, only when you tag it |
| Who can read the bot's messages | Only your server | Technically, Green API too |
| Good if | You want it free and fully yours | You don't want to maintain a connection |

Both are unofficial, so WhatsApp may ban the number. Do not use your main one.

**Green API in five steps:**

1. Sign up at [green-api.com](https://green-api.com) and create an instance.
2. Scan the QR code with the **bot's** phone: WhatsApp → Linked devices → Link a device.
3. In the instance settings, turn on incoming messages (`incomingWebhook`) and leave the webhook address **empty**.
4. On the server, put the instance details in `config/wa_greenapi.env`, and write `WA_TRANSPORT=green_api` in `.env`.
5. Start the service and send the bot "היי" ("hi").

The exact commands: [WHATSAPP_SETUP.md §2b](WHATSAPP_SETUP.md#2b-green-api). For the built-in bridge:
[§2a](WHATSAPP_SETUP.md#2a-the-bridge).

## 2. The study system

Every night, by itself:

```text
new recording   →  transcript  →  summary  →  PDF by email and WhatsApp  →  the website updates
new assignment  →  reminders until you submit
```

1. In `.env`, write `SSA_STUDY=1` and your university login.
2. Run `python scripts/setup_check.py --init --student` and fill in your courses in `config/courses.yaml`.
3. Check with `python dry_run.py`, which sends nothing.

It was built for Tel Aviv University. Elsewhere the Moodle and Panopto login needs adapting, but the website works
anywhere. Details: [SETUP.md, part B](../SETUP.md#part-b-the-study-domain-).

## 3. The study website

**See what it looks like, on your own computer.** No key, no server, no password. In the project folder, with
Python 3.12:

```bash
python3.12 -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
python scripts/serve_site.py --demo
```

Open <http://127.0.0.1:8080/learn/>.

**With your own material:**

1. In `.env`: `SSA_STUDY=1`, your course keys in `SSA_ACTIVE_COURSES`, and the first day of your semester in
   `SSA_SEMESTER_START`.
2. Summaries arrive from part 2. You can also add your own, one file per lecture:
   `data/summaries/<course>/lectures/2026-10-20 - Lecture 1.md` (tutorials go in `tutorials`).
3. Build it and open it:

```bash
python scripts/build_course_site.py
python scripts/serve_site.py
```

Without a Gemini key you get the summaries, the guide and the search. With one you also get explanations and questions,
with a cost cap per night.

**From your phone:** the site stays on your server and opens only on your own devices, through
[Tailscale](https://tailscale.com) (free for personal use):

1. Install Tailscale on the server and on the phone, signed in to the same account.
2. On the server, once:

```bash
sudo tailscale serve --bg --set-path /learn /home/ubuntu/smart_study_agent/data/site
```

3. Put the address you get, ending in `/learn/`, in `SSA_COURSE_SITE_URL` in `.env`. From then on, write "אתר" ("site")
   to the bot and it sends you the link.

Use only `serve`, **never `funnel`**: `funnel` opens the site to the whole internet, and it holds course material you may
not publish.

**Does the bot need Tailscale?** No. It works in WhatsApp without it. You need it only to reach the website and the
dashboard from outside the server.
