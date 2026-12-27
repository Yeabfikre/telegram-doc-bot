# Best_File_Converterbot deployment

The initial hosted deployment became live on **2026-12-27** using application
commit `d2cc47bc12ae71f5a54d39f60c496245d48b0bf4`.

- Telegram: https://t.me/Best_File_Converterbot
- Service: https://best-file-converter-bot.onrender.com
- Readiness: https://best-file-converter-bot.onrender.com/healthz
- Hosting: one Render **Free** web service in Frankfurt
- Build: `deploy/render/Dockerfile`, repository branch `main`
- Telegram ingress: authenticated webhook at `/telegram/webhook`

Initial verification confirmed a live Render deploy, HTTP 200 readiness, and the
Telegram webhook registered to the service with zero pending updates and no
reported webhook error. Application and conversion behavior is covered by the
repository's regression, native-engine and resource-constrained container checks.

The PC used to develop the project does not need to remain running. Open the bot,
press Start, then send or forward a supported document and choose an output.

The [free hosting guide](FREE_HOSTING.md) describes the file/page limits, disabled
tools, idle sleep, cold starts and temporary storage. These limits still apply to
the live service. Runtime credentials are stored in Render environment variables;
the local `.env` is ignored by Git and excluded from Docker builds.

For future changes, check the service's Git connection and automatic-deploy setting.
Render services cloned from a public Git URL without a linked Git provider may
need a manual deploy after a push. Do not run a local polling copy alongside the
hosted webhook instance.
