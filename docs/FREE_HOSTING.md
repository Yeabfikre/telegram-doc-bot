# Best_File_Converterbot: free managed hosting

This profile runs on **one Render Free web service**. It does not need your PC, a
server you manage, a paid background worker, an external database or Gotenberg.
The normal Docker Compose profile remains available with the full tool set.

## What free means

- Render's Free service has 512 MB RAM, 0.1 CPU and 750 free instance
  hours shared across your workspace each month. Other services use the same quota.
- It sleeps after 15 minutes without inbound traffic. A Telegram webhook request
  can start it again; Render documents a wake-up time of about one minute.
  Application cold starts can add further delay on 0.1 CPU. Telegram retries
  failed webhook deliveries, but prompt responses and delivery after long
  outages are not guaranteed. No artificial keep-alive service is used.
- Free filesystems are ephemeral. Sleep, restart or redeployment can lose Redis
  selections and queued jobs. Resend a file if an old button expires or a job is
  interrupted. This profile is for personal/light usage, not a reliable public service.
- Free does **not** mean unlimited. Render applies bandwidth and build quotas, and
  may suspend service when quotas run out. Keep the workspace on Free, do not attach
  a payment method or upgrade for this deployment, and check usage in its dashboard.
- This application does not automatically upgrade resources or create paid services.

Sources: [Render Free limitations](https://render.com/docs/free) and
[Render compute plans](https://render.com/docs/compute-plans). Check these at deployment time.

## Resource choices

| Setting | Free profile |
| --- | --- |
| Input file size | 5 MB |
| PDF pages / resulting PDF | 20 |
| Files per batch or merge | 5 |
| Conversion worker | 1, recycled after every 5 jobs |
| Per-user active jobs | 1 |
| Office rendering | On-demand LibreOffice |
| HTML / Markdown / EPUB PDF rendering | Pandoc → DOCX → LibreOffice |
| OCR and PDF/A | Disabled to reduce memory pressure |
| Telegram transport | Standard Bot API; no 2 GB files |
| Queue / selections | Local Redis, 24 MB, temporary |

Office conversion keeps the original document's layout as well as LibreOffice can.
HTML/markup PDF rendering in this profile preserves document contents and basic
formatting; browser CSS layout is not reproduced. Embedded fonts or large images
can exceed 512 MB even for a small input, and a failed job may restart the service.
These are conservative starting limits, not a promise that every permitted file fits.

The bot process only imports the lightweight queue publisher. Workers defer their
Telegram and conversion imports until a job arrives, keeping startup CPU available
for the webhook. All conversion work stays in the worker. Local Redis
and the webhook live in the same container; only the webhook HTTP port is public.
Redis listens only on a local Unix socket, so the HTTP server is the only TCP
listener and Render's port detection cannot confuse Redis with the web server.
Working files are removed after each job; old marked workspaces are swept before
subsequent jobs, without a separate scheduler process.

## Deploy without running Docker on your PC

1. Create a **free Render account** and select the GitHub repository
   `Yeabfikre/telegram-doc-bot`. This repository is public. Private repositories
   require a Git deployment credential with permission to read them.
2. Choose **New → Blueprint**, select the repository, and review `render.yaml`.
   It must show exactly **one Free web service**, with no paid add-ons.
3. Enter `BOT_TOKEN` as a Render secret. Keep it out of Git and chat. The blueprint
   generates `WEBHOOK_SECRET`; leave it secret. Set `ALLOWED_USER_IDS` to your
   numeric Telegram user ID if you want personal-only access.
4. Deploy. Render builds the Docker image from GitHub and provides HTTPS. Its
   `RENDER_EXTERNAL_URL` supplies the webhook origin automatically. `/healthz`
   reports readiness; it does not expose credentials or documents.
5. Open the bot in Telegram and press Start. Send a small DOCX, JPG or PDF to test.
   Do not also run a polling instance on your PC: a bot uses either webhooks or polling.

On startup, the app registers `/telegram/webhook` with a separate secret header.
It leaves that webhook registered on shutdown so Telegram can retry after sleep.
Menus from before a restart can expire; send the file again if needed.

Source code follows the GitHub repository's visibility and is public for this project.
Credentials stay in Render environment variables and the ignored local `.env` file.
Files are processed on Render, and Telegram retains its own copies. Public health
routes display status only. Nothing in this profile publishes your documents.
